import { errorText, t } from '../i18n';
import { backend } from './backend';
import { buildJobArgs } from './args';
import { ProgressParser } from './progress';
import type { Job, JobPlaylist, Preset, Settings } from './types';

export interface NewJob {
  url: string;
  title?: string;
  thumbnail?: string;
  duration?: number | null;
  videoId?: string;
  preset: Preset;
  folder?: string;
  template?: string;
  playlist?: JobPlaylist | null;
  subscriptionId?: string;
}

/** how a running job was asked to stop ('queued' = it runs again later) */
interface Control { stopAs: 'paused' | 'canceled' | 'queued' | null }

const LOG_LINES = 500;
let seq = 0;
const newId = () => `${Date.now().toString(36)}-${(seq++).toString(36)}`;
const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v));
const active = (j: Job) => j.status === 'downloading' || j.status === 'processing';

/** The download queue: runs up to `settings.concurrency` yt-dlp processes. */
export class QueueManager {
  jobs: Job[] = [];
  paused = false;
  logs = new Map<string, string[]>();
  onChange: () => void = () => {};
  onDone: (job: Job) => void = () => {};

  private running = new Map<string, Control>();
  private closing = false;
  private settings: () => Settings;

  constructor(settings: () => Settings) { this.settings = settings; }

  /** Restore saved jobs; what was running when the app closed is queued again. */
  load(json: string | null) {
    if (!json) return;
    try {
      const data = JSON.parse(json);
      this.jobs = (data.jobs ?? []).map((j: Job) => (active(j) ? { ...j, status: 'queued', speed: null, eta: null } : j));
      this.paused = !!data.paused;
    } catch { /* broken file: start empty */ }
    this.onChange();
  }

  serialize(): string { return JSON.stringify({ version: 1, paused: this.paused, jobs: this.jobs }); }

  get(id: string) { return this.jobs.find(j => j.id === id); }

  add(items: NewJob[], first = false): Job[] {
    const added: Job[] = [];
    for (const n of items) {
      const dup = this.jobs.some(j => j.url === n.url && j.preset.id === n.preset.id && j.status !== 'done' && j.status !== 'canceled');
      if (dup) {
        // adding a failed download again retries it
        const failed = this.jobs.find(j => j.url === n.url && j.preset.id === n.preset.id && j.status === 'failed');
        if (failed) { this.resumeJob(failed.id); added.push(failed); }
        continue;
      }
      added.push({
        id: newId(), url: n.url, title: n.title || n.url, thumbnail: n.thumbnail ?? '',
        duration: n.duration ?? null, videoId: n.videoId ?? '', status: 'queued', percent: 0, stage: '',
        speed: null, eta: null, downloaded: 0, total: null, filepath: '', error: '',
        presetName: n.preset.name, preset: clone(n.preset), folder: n.folder ?? '', template: n.template ?? '',
        playlist: n.playlist ?? null, subscriptionId: n.subscriptionId ?? '',
        added: Date.now(), finished: 0, attempts: 0
      });
    }
    const fresh = added.filter(j => !this.jobs.includes(j));
    if (first) this.jobs.unshift(...fresh); else this.jobs.push(...fresh);
    this.onChange();
    this.pump();
    return added;
  }

  /** Start as many queued jobs as the concurrency allows. */
  pump() {
    if (this.paused || this.closing) return;
    const limit = Math.max(1, this.settings().concurrency);
    for (const j of this.jobs) {
      if (this.running.size >= limit) break;
      if (j.status === 'queued' && !this.running.has(j.id)) void this.runJob(j);
    }
  }

  private async runJob(job: Job) {
    const ctl: Control = { stopAs: null };
    this.running.set(job.id, ctl);
    const s = this.settings();
    const parser = new ProgressParser();
    const log: string[] = [];
    this.logs.set(job.id, log);
    Object.assign(job, { status: 'downloading', stage: 'Starting', error: '', speed: null, eta: null });
    job.attempts++;
    this.onChange();
    let code: number | null = null;
    try {
      const scope = job.subscriptionId || (s.useArchive ? 'global' : '');
      const archive = scope ? await backend().archivePath(scope) : '';
      const args = buildJobArgs(job, s, archive);
      if (ctl.stopAs) return;
      log.push('$ yt-dlp ' + args.join(' '));
      code = await backend().spawn(job.id, 'yt-dlp', args, (_stream, line) => {
        const patch = parser.feed(line);
        if (!line.startsWith('YTDP|')) {
          log.push(line);
          if (log.length > LOG_LINES) log.splice(1, log.length - LOG_LINES);
        }
        if (patch && !ctl.stopAs) { Object.assign(job, patch); this.onChange(); }
      });
    } catch (e) {
      parser.lastError = String(e instanceof Error ? e.message : e);
    } finally {
      this.running.delete(job.id);
      const stopAs = ctl.stopAs as Control['stopAs'];
      job.speed = null; job.eta = null;
      if (stopAs) { job.status = stopAs; job.stage = ''; }
      else {
        if (code === 0) {
          job.status = 'done';
          job.stage = parser.skipped && !job.filepath ? 'Already downloaded' : '';
          job.percent = 100;
          job.finished = Date.now();
          this.onDone(job);
        } else {
          job.status = 'failed';
          job.stage = '';
          job.error = errorText(parser.lastError) || t('err.exitCode', { code: String(code) });
          job.finished = Date.now();
        }
      }
      this.onChange();
      this.pump();
    }
  }

  private async stop(id: string, as: 'paused' | 'canceled') {
    const job = this.get(id);
    if (!job) return;
    const ctl = this.running.get(id);
    if (ctl) { ctl.stopAs = as; await backend().kill(id); }
    else if (job.status !== 'done') { job.status = as; this.onChange(); }
  }

  pauseJob(id: string) { return this.stop(id, 'paused'); }
  cancelJob(id: string) { return this.stop(id, 'canceled'); }

  /** Queue a paused, failed or canceled job again (yt-dlp continues the .part file). */
  resumeJob(id: string) {
    const j = this.get(id);
    if (!j || active(j) || this.running.has(id)) return;
    Object.assign(j, { status: 'queued', error: '', stage: '' });
    if (j.finished) { j.finished = 0; j.percent = 0; }
    this.onChange();
    this.pump();
  }

  retryFailed() { this.jobs.filter(j => j.status === 'failed').forEach(j => this.resumeJob(j.id)); }

  private async requeueRunning() {
    await Promise.all([...this.running].map(async ([id, ctl]) => {
      ctl.stopAs = 'queued';
      await backend().kill(id);
    }));
  }

  /** Stop everything that runs and start nothing new; jobs paused one by one stay paused. */
  async pauseAll() {
    this.paused = true;
    await this.requeueRunning();
    this.onChange();
  }

  /** Before quitting: stop the processes; their jobs continue at the next start. */
  async shutdown() {
    this.closing = true;
    await this.requeueRunning();
  }

  /** Undo `shutdown` when the app stays open after all. */
  reopen() {
    this.closing = false;
    this.pump();
  }

  startAll() {
    this.paused = false;
    this.onChange();
    this.pump();
  }

  async remove(id: string) {
    await this.stop(id, 'canceled');
    this.jobs = this.jobs.filter(j => j.id !== id);
    this.logs.delete(id);
    this.onChange();
    this.pump();
  }

  /** Move a job up (-1) or down (+1); -Infinity moves it to the top. */
  move(id: string, delta: number) {
    const i = this.jobs.findIndex(j => j.id === id);
    if (i < 0) return;
    const to = Math.max(0, Math.min(this.jobs.length - 1, i + delta));
    const [j] = this.jobs.splice(i, 1);
    this.jobs.splice(to, 0, j);
    this.onChange();
  }

  clearFinished() {
    this.jobs = this.jobs.filter(j => j.status !== 'done' && j.status !== 'canceled');
    this.onChange();
  }

  get activeCount() { return this.running.size; }
}
