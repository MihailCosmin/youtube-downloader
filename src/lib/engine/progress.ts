import { M } from './args';
import type { Job } from './types';

export type JobPatch = Partial<Pick<Job,
  'percent' | 'stage' | 'speed' | 'eta' | 'downloaded' | 'total' | 'filepath' | 'title' | 'videoId' | 'duration' | 'status' | 'error'>>;

const num = (s: string | undefined): number | null => {
  if (s === undefined || s === '' || s === 'NA' || s === 'None') return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
};

const PP_STAGE: Record<string, string> = {
  Merger: 'Merging', ExtractAudio: 'Converting audio', VideoConvertor: 'Converting video',
  VideoRemuxer: 'Remuxing', EmbedThumbnail: 'Embedding cover', FFmpegMetadata: 'Writing metadata',
  EmbedSubtitle: 'Embedding subtitles', FFmpegEmbedSubtitle: 'Embedding subtitles',
  ModifyChapters: 'Editing chapters', SponsorBlock: 'SponsorBlock', MoveFiles: 'Moving file',
  FFmpegSplitChapters: 'Splitting chapters', FFmpegThumbnailsConvertor: 'Converting cover',
  FFmpegSubtitlesConvertor: 'Converting subtitles', Exec: 'Running command'
};

interface Stream { downloaded: number; total: number | null; done: boolean }

/** Turns the lines yt-dlp prints for one job into patches of the job state. */
export class ProgressParser {
  private plan: string[] = [];
  private streams = new Map<string, Stream>();
  private lastPercent = 0;
  lastError = '';
  skipped = false;

  /** Feed one line of stdout or stderr. Returns a patch (or null when the line is only log text). */
  feed(line: string): JobPatch | null {
    if (line.startsWith(M.prog)) return this.progress(line.slice(M.prog.length).split('|'));
    if (line.startsWith(M.plan)) {
      try {
        const v = JSON.parse(line.slice(M.plan.length));
        this.plan = Array.isArray(v) ? v.map(f => String(f.format_id)) : [];
        // the sizes are known before the first byte: the percent and the total cover every stream
        for (const f of Array.isArray(v) ? v : []) {
          const total = Number(f.filesize ?? f.filesize_approx) || null;
          if (total) this.streams.set(String(f.format_id), { downloaded: 0, total, done: false });
        }
      } catch { this.plan = []; }
      return null;
    }
    if (line.startsWith(M.info)) {
      const rest = line.slice(M.info.length);
      const a = rest.indexOf('|'), b = rest.indexOf('|', a + 1);
      if (a < 0 || b < 0) return null;
      const patch: JobPatch = { videoId: rest.slice(0, a), duration: num(rest.slice(a + 1, b)) };
      const title = rest.slice(b + 1);
      if (title && title !== 'NA') patch.title = title;
      return patch;
    }
    if (line.startsWith(M.pp)) {
      const [status, pp] = line.slice(M.pp.length).split('|');
      if (status === 'started') return { status: 'processing', stage: PP_STAGE[pp] ?? pp, speed: null, eta: null };
      return null;
    }
    if (line.startsWith(M.file)) return { filepath: line.slice(M.file.length), percent: 100 };
    if (/has already been recorded in the archive/.test(line)) this.skipped = true;
    if (/^ERROR:/.test(line)) this.lastError = line.replace(/^ERROR:\s*/, '');
    return null;
  }

  private progress(f: string[]): JobPatch | null {
    const [status, dl, tot, est, speed, eta, fi, fc, fmt] = f;
    const id = fmt || '0';
    const s = this.streams.get(id) ?? { downloaded: 0, total: null, done: false };
    s.downloaded = num(dl) ?? s.downloaded;
    s.total = num(tot) ?? num(est) ?? s.total;
    if (s.total === null) {
      const idx = num(fi), cnt = num(fc);
      if (idx !== null && cnt) { s.total = cnt; s.downloaded = idx; }
    }
    if (status === 'finished') { s.done = true; if (s.total !== null) s.downloaded = s.total; }
    this.streams.set(id, s);

    const ids = this.plan.length ? this.plan : [...this.streams.keys()];
    const known = ids.map(i => this.streams.get(i)?.total).filter((t): t is number => t != null && t > 1000);
    const avg = known.length ? known.reduce((x, y) => x + y, 0) / known.length : 0;
    let sum = 0, got = 0;
    for (const i of ids) {
      const st = this.streams.get(i);
      const w = st?.total && st.total > 1000 ? st.total : (avg || 1);
      sum += w;
      if (st) got += st.done ? w : st.total ? Math.min(w, (st.downloaded / st.total) * w) : 0;
    }
    let percent = sum ? (got / sum) * 99 : 0;   // the last percent is for post processing
    percent = Math.max(this.lastPercent, Math.min(99, percent));
    this.lastPercent = percent;

    const order = ids.indexOf(id);
    const stage = ids.length > 1 ? `Downloading ${Math.max(order, 0) + 1}/${ids.length}` : 'Downloading';
    let downloadedAll = 0, totalAll = 0, complete = true;
    for (const i of ids) {
      const st = this.streams.get(i);
      downloadedAll += st?.downloaded ?? 0;
      if (st?.total != null && st.total > 1000) totalAll += st.total;
      else complete = false;   // a sum without one stream would contradict the percent
    }
    return {
      status: 'downloading', stage, percent,
      speed: num(speed), eta: num(eta),
      downloaded: downloadedAll, total: complete && totalAll ? totalAll : null
    };
  }
}

export function formatBytes(n: number | null | undefined): string {
  if (n == null) return '';
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0, v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(i === 0 ? 0 : v >= 100 ? 0 : 1)} ${u[i]}`;
}
export const formatSpeed = (n: number | null) => (n == null ? '' : formatBytes(n) + '/s');
export function formatEta(s: number | null): string {
  if (s == null) return '';
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.floor(s % 60);
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}` : `${m}:${String(sec).padStart(2, '0')}`;
}
export function formatDuration(s: number | null | undefined): string {
  if (s == null) return '';
  return formatEta(s);
}
