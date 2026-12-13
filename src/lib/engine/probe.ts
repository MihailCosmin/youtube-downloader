import { t } from '../i18n';
import { backend } from './backend';
import type { ProbeEntry, ProbeFormat, ProbeResult, Settings } from './types';

const str = (v: unknown): string => (typeof v === 'string' ? v : '');
const numOrNull = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);

function bestThumb(j: any): string {
  if (typeof j.thumbnail === 'string') return j.thumbnail;
  const t = Array.isArray(j.thumbnails) ? j.thumbnails : [];
  const withUrl = t.filter((x: any) => x?.url);
  if (!withUrl.length) return '';
  // small is enough for the list; prefer one that is at least 160 px wide
  const ok = withUrl.filter((x: any) => (x.width ?? 0) >= 160).sort((a: any, b: any) => a.width - b.width)[0];
  return (ok ?? withUrl[withUrl.length - 1]).url;
}

function toFormat(f: any): ProbeFormat {
  return {
    format_id: str(f.format_id), ext: str(f.ext), resolution: str(f.resolution),
    height: numOrNull(f.height), fps: numOrNull(f.fps),
    vcodec: str(f.vcodec), acodec: str(f.acodec),
    abr: numOrNull(f.abr), vbr: numOrNull(f.vbr), tbr: numOrNull(f.tbr),
    filesize: numOrNull(f.filesize) ?? numOrNull(f.filesize_approx),
    note: str(f.format_note) || str(f.format), dynamic_range: str(f.dynamic_range)
  };
}

export function parseProbe(json: any, url: string): ProbeResult {
  if (json._type === 'playlist' || Array.isArray(json.entries)) {
    const raw: any[] = (json.entries ?? []).filter(Boolean);
    const entries: ProbeEntry[] = raw.map((e, i) => ({
      // feed items (RSS, podcasts) have no id: the link stands for it, or all look "already seen"
      id: str(e.id) || str(e.url) || str(e.webpage_url), url: str(e.url) || str(e.webpage_url), title: str(e.title) || str(e.id),
      duration: numOrNull(e.duration), thumbnail: bestThumb(e),
      uploader: str(e.uploader) || str(e.channel), index: i + 1,
      // YouTube lists them without a title (or as "[Private video]") and without a duration
      unavailable: e.ie_key === 'Youtube' && e.duration == null && /^(\[(Private|Deleted) video\])?$/.test(str(e.title))
    }));
    return {
      kind: 'playlist', url, id: str(json.id), title: str(json.title) || 'Playlist',
      uploader: str(json.uploader) || str(json.channel), thumbnail: bestThumb(json) || entries[0]?.thumbnail || '',
      duration: null, formats: [], entries, entryCount: numOrNull(json.playlist_count) ?? entries.length
    };
  }
  return {
    kind: 'video', url: str(json.webpage_url) || url, id: str(json.id), title: str(json.title) || url,
    uploader: str(json.uploader) || str(json.channel), thumbnail: bestThumb(json),
    duration: numOrNull(json.duration),
    formats: (json.formats ?? []).map(toFormat), entries: [], entryCount: 1
  };
}

/** Arguments that every probe uses: cookies, proxy, JS solver, no config file. */
export function probeBaseArgs(s: Settings): string[] {
  const a = ['--ignore-config', '--encoding', 'utf-8', '--no-warnings', '--color', 'no_color'];
  if (s.cookiesFile) a.push('--cookies', s.cookiesFile);
  else if (s.cookiesBrowser) a.push('--cookies-from-browser', s.cookiesBrowser);
  if (s.proxy) a.push('--proxy', s.proxy);
  if (s.jsSolver) {
    a.push('--remote-components', 'ejs:github');
    if (s.denoPath) a.push('--js-runtimes', `deno:${s.denoPath}`);
  }
  return a;
}

/** Ask yt-dlp what a URL is: one video (with its formats) or a playlist (flat list, fast). */
export async function probe(url: string, s: Settings): Promise<ProbeResult> {
  const r = await backend().run('yt-dlp', [...probeBaseArgs(s), '-J', '--flat-playlist', '--', url]);
  if (r.code !== 0 || !r.stdout.trim()) {
    const msg = r.stderr.split('\n').filter(l => /ERROR/.test(l)).pop() ?? r.stderr.trim().split('\n').pop() ?? t('err.unknown');
    throw new Error(msg.replace(/^ERROR:\s*/, ''));
  }
  return parseProbe(JSON.parse(r.stdout), url);
}

/** URLs found in free text: one per line, or separated by spaces. */
export function extractUrls(text: string): string[] {
  const found = text.match(/https?:\/\/[^\s<>"']+/g) ?? [];
  return [...new Set(found)];
}
