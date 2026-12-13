// The application core: settings, presets, queue, history and subscriptions, with persistence.
import { t } from '../i18n';
import { backend } from './backend';
import { parseHelp, type OptionSchema } from './helpParser';
import { BUILTIN_PRESETS, defaultSettings, newPreset } from './presets';
import { probe } from './probe';
import { QueueManager, type NewJob } from './queue';
import type { Job, Preset, ProbeEntry, ProbeResult, Settings, Subscription } from './types';

export interface HistoryItem {
  title: string; url: string; videoId: string; filepath: string; presetName: string; finished: number;
}
const HISTORY_MAX = 5000;

export class App {
  settings: Settings = defaultSettings();
  userPresets: Preset[] = [];
  history: HistoryItem[] = [];
  subscriptions: Subscription[] = [];
  queue = new QueueManager(() => this.effectiveSettings());
  tools: Record<string, string> = {};
  onChange: () => void = () => {};

  private timers = new Map<string, ReturnType<typeof setTimeout>>();
  private schemaPromise: Promise<OptionSchema> | null = null;
  private checking = new Set<string>();

  async init() {
    const b = backend();
    // without a folder the app must still start: the user picks one in Settings
    const folder = await b.defaultFolder().catch(() => '');
    const read = async <T>(name: string, fallback: T): Promise<T> => {
      try { const t = await b.readState(name); return t ? JSON.parse(t) : fallback; } catch { return fallback; }
    };
    this.settings = { ...defaultSettings(folder), ...(await read<Partial<Settings>>('settings.json', {})) };
    if (!this.settings.folder) this.settings.folder = folder;
    this.userPresets = (await read<Preset[]>('presets.json', [])).map(p => newPreset(p));
    this.history = await read<HistoryItem[]>('history.json', []);
    this.subscriptions = await read<Subscription[]>('subscriptions.json', []);
    try { this.tools = await b.toolInfo(); } catch { this.tools = {}; }
    this.queue.onChange = () => { this.save('queue.json', () => this.queue.serialize(), 1000); this.onChange(); };
    this.queue.onDone = job => this.addHistory(job);
    this.queue.load(await b.readState('queue.json').catch(() => null));
    this.queue.pump();
  }

  /** Settings with the bundled ffmpeg and deno filled in when the user set no path. */
  effectiveSettings(): Settings {
    return {
      ...this.settings,
      ffmpegPath: this.settings.ffmpegPath || this.tools['ffmpeg'] || '',
      denoPath: this.settings.denoPath || this.tools['deno'] || ''
    };
  }

  private save(name: string, content: () => string, delay = 200) {
    if (this.timers.has(name)) return;
    this.timers.set(name, setTimeout(() => {
      this.timers.delete(name);
      void backend().writeState(name, content());
    }, delay));
  }

  /** Write everything now (before quitting). */
  async flush() {
    for (const t of this.timers.values()) clearTimeout(t);
    this.timers.clear();
    const b = backend();
    await Promise.all([
      b.writeState('settings.json', JSON.stringify(this.settings, null, 2)),
      b.writeState('presets.json', JSON.stringify(this.userPresets, null, 2)),
      b.writeState('history.json', JSON.stringify(this.history)),
      b.writeState('subscriptions.json', JSON.stringify(this.subscriptions, null, 2)),
      b.writeState('queue.json', this.queue.serialize())
    ]);
  }

  saveSettings(patch: Partial<Settings>) {
    this.settings = { ...this.settings, ...patch };
    this.save('settings.json', () => JSON.stringify(this.settings, null, 2));
    this.onChange();
    this.queue.pump();
  }

  // ---- presets ----
  get presets(): Preset[] { return [...BUILTIN_PRESETS, ...this.userPresets]; }
  preset(id: string): Preset { return this.presets.find(p => p.id === id) ?? BUILTIN_PRESETS[0]; }

  /** Save a preset under its name; a built-in one is copied. Returns the saved preset. */
  savePreset(p: Preset, name = p.name): Preset {
    const existing = this.userPresets.find(x => x.name === name);
    const saved: Preset = {
      ...JSON.parse(JSON.stringify(p)), name, builtin: false,
      id: existing?.id ?? `user-${Date.now().toString(36)}`
    };
    this.userPresets = existing ? this.userPresets.map(x => (x.id === existing.id ? saved : x)) : [...this.userPresets, saved];
    this.save('presets.json', () => JSON.stringify(this.userPresets, null, 2));
    this.onChange();
    return saved;
  }

  deletePreset(id: string) {
    this.userPresets = this.userPresets.filter(p => p.id !== id);
    if (this.settings.defaultPreset === id) this.saveSettings({ defaultPreset: 'video-best' });
    this.save('presets.json', () => JSON.stringify(this.userPresets, null, 2));
    this.onChange();
  }

  // ---- history ----
  private addHistory(job: Job) {
    if (!job.filepath) return;
    this.history = [{
      title: job.title, url: job.url, videoId: job.videoId, filepath: job.filepath,
      presetName: job.presetName, finished: job.finished
    }, ...this.history].slice(0, HISTORY_MAX);
    this.save('history.json', () => JSON.stringify(this.history), 1000);
  }
  clearHistory() {
    this.history = [];
    this.save('history.json', () => '[]');
    this.onChange();
  }
  downloadedIds(): Set<string> { return new Set(this.history.map(h => h.videoId).filter(Boolean)); }

  // ---- adding downloads ----
  probe(url: string): Promise<ProbeResult> { return probe(url, this.effectiveSettings()); }

  addVideo(r: ProbeResult, preset: Preset, first = false) {
    return this.queue.add([{
      url: r.url, title: r.title, thumbnail: r.thumbnail, duration: r.duration, videoId: r.id, preset
    }], first);
  }

  /** Add URLs that were not probed (clipboard, hotkey, command line, several lines). */
  addUrls(urls: string[], preset: Preset = this.preset(this.settings.defaultPreset), first = false) {
    return this.queue.add(urls.map(url => ({ url, preset })), first);
  }

  private entryJob(e: ProbeEntry, list: ProbeResult, preset: Preset, extra: Partial<NewJob> = {}): NewJob {
    return {
      url: e.url, title: e.title, thumbnail: e.thumbnail, duration: e.duration, videoId: e.id, preset,
      playlist: { title: list.title, index: e.index, count: list.entryCount }, ...extra
    };
  }

  addPlaylist(list: ProbeResult, indexes: Set<number>, preset: Preset) {
    return this.queue.add(list.entries.filter(e => indexes.has(e.index)).map(e => this.entryJob(e, list, preset)));
  }

  // ---- subscriptions ----
  /** Follow a playlist or channel; with `skipExisting` only items added later are downloaded. */
  subscribe(list: ProbeResult, presetId: string, intervalHours = 12, skipExisting = true): Subscription {
    const old = this.subscriptions.find(s => s.url === list.url);
    if (old) return old;
    const sub: Subscription = {
      id: `sub-${Date.now().toString(36)}`, url: list.url, title: list.title, presetId, folder: '',
      intervalHours, enabled: true, lastCheck: skipExisting ? Date.now() : 0,
      seen: skipExisting ? list.entries.map(e => e.id) : [], lastError: ''
    };
    this.subscriptions = [...this.subscriptions, sub];
    this.saveSubs();
    return sub;
  }

  updateSubscription(id: string, patch: Partial<Subscription>) {
    this.subscriptions = this.subscriptions.map(s => (s.id === id ? { ...s, ...patch } : s));
    this.saveSubs();
  }

  removeSubscription(id: string) {
    this.subscriptions = this.subscriptions.filter(s => s.id !== id);
    this.saveSubs();
  }

  private saveSubs() {
    this.save('subscriptions.json', () => JSON.stringify(this.subscriptions, null, 2));
    this.onChange();
  }

  async checkSubscription(id: string): Promise<number> {
    const sub = this.subscriptions.find(s => s.id === id);
    if (!sub || this.checking.has(id)) return 0;
    this.checking.add(id);
    try {
      const list = await this.probe(sub.url);
      const seen = new Set(sub.seen);
      const fresh = list.entries.filter(e => !seen.has(e.id));
      this.queue.add(fresh.map(e => this.entryJob(e, list, this.preset(sub.presetId), {
        subscriptionId: sub.id, folder: sub.folder
      })));
      fresh.forEach(e => seen.add(e.id));
      this.updateSubscription(id, { lastCheck: Date.now(), seen: [...seen], lastError: '', title: list.title });
      return fresh.length;
    } catch (e) {
      this.updateSubscription(id, { lastCheck: Date.now(), lastError: e instanceof Error ? e.message : String(e) });
      return 0;
    } finally { this.checking.delete(id); }
  }

  async checkDueSubscriptions(now = Date.now()) {
    for (const s of this.subscriptions) {
      if (s.enabled && now - s.lastCheck >= s.intervalHours * 3600_000) await this.checkSubscription(s.id);
    }
  }

  // ---- expert mode ----
  /** The option list of the installed yt-dlp (read once per run, again after an update). */
  schema(): Promise<OptionSchema> {
    this.schemaPromise ??= this.readSchema();
    this.schemaPromise.catch(() => { this.schemaPromise = null; });
    return this.schemaPromise;
  }

  /** Running yt-dlp takes seconds (it unpacks itself first), so its answer is kept until the program changes. */
  private async readSchema(): Promise<OptionSchema> {
    const b = backend();
    const stamp = await b.toolStamp('yt-dlp').catch(() => '');
    if (stamp) {
      try {
        const kept = JSON.parse((await b.readState('schema.json')) ?? 'null');
        if (kept?.stamp === stamp) return parseHelp(kept.help, kept.version);
      } catch { /* damaged: read it again */ }
    }
    const [help, version] = await Promise.all([
      b.run('yt-dlp', ['--ignore-config', '--help']),
      b.run('yt-dlp', ['--version'])
    ]);
    if (help.code !== 0) throw new Error(help.stderr || t('err.help'));
    const kept = { stamp, help: help.stdout, version: version.stdout.trim() };
    if (stamp) await b.writeState('schema.json', JSON.stringify(kept)).catch(() => {});
    return parseHelp(kept.help, kept.version);
  }

  async updateYtdlp(): Promise<string> {
    const r = await backend().run('yt-dlp', ['--update-to', this.settings.channel]);
    this.schemaPromise = null;
    void this.schema().catch(() => {});
    return (r.stdout + r.stderr).trim();
  }
}
