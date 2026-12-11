// What the Browse tab shows, for its action bar: a video, a playlist, a video of a playlist,
// or nothing to download. Plain TypeScript, tested in tests/page.test.ts.

export type PageKind = 'blank' | 'other' | 'video' | 'playlist' | 'videoInPlaylist';

export interface PageInfo {
  kind: PageKind;
  /** the page title without "(3) " and " - YouTube" */
  title: string;
  url: string;
  /** canonical watch URL of the video (no list, index or time), '' if none */
  videoUrl: string;
  /** URL yt-dlp reads the playlist from: the page itself, since a Mix needs its video */
  playlistUrl: string;
}

const YOUTUBE = new Set(['youtube.com', 'music.youtube.com', 'youtube-nocookie.com']);
const VIDEO_ID = /^[\w-]{11}$/;

function parse(url: string): URL | null {
  try {
    const u = new URL(url.trim());
    return u.protocol === 'http:' || u.protocol === 'https:' ? u : null;
  } catch {
    return null;
  }
}

function hostOf(u: URL): string {
  return u.hostname.toLowerCase().replace(/^(www|m)\./, '');
}

export function isYoutubeUrl(url: string): boolean {
  const u = parse(url);
  return !!u && (YOUTUBE.has(hostOf(u)) || hostOf(u) === 'youtu.be');
}

/** The 11 character id of a YouTube video link (watch, youtu.be, shorts, embed, live), or ''. */
export function videoId(url: string): string {
  const u = parse(url);
  if (!u) return '';
  const host = hostOf(u);
  let id = '';
  if (YOUTUBE.has(host)) {
    if (u.pathname === '/watch') id = u.searchParams.get('v') ?? '';
    else {
      const parts = u.pathname.split('/').filter(Boolean);
      if (parts.length >= 2 && ['shorts', 'embed', 'live', 'v'].includes(parts[0])) id = parts[1];
    }
  } else if (host === 'youtu.be') id = u.pathname.split('/').filter(Boolean)[0] ?? '';
  return VIDEO_ID.test(id) ? id : '';
}

/** "(3) Some video - YouTube" -> "Some video" */
export function cleanTitle(title: string): string {
  return title.trim().replace(/^\(\d+\+?\)\s*/, '').replace(/\s*-\s*YouTube( Music)?$/, '').trim();
}

export function classifyPage(url: string, title = ''): PageInfo {
  url = url.trim();
  const clean = cleanTitle(title);
  const none = (kind: PageKind): PageInfo => ({ kind, title: clean, url, videoUrl: '', playlistUrl: '' });
  if (!url || url === 'about:blank') return { ...none('blank'), title: '' };
  if (!isYoutubeUrl(url)) return none('other');
  const id = videoId(url);
  const list = parse(url)?.searchParams.get('list')?.trim() ?? '';
  const videoUrl = id ? `https://www.youtube.com/watch?v=${id}` : '';
  const playlistUrl = list ? url : '';
  const kind: PageKind = id && list ? 'videoInPlaylist' : id ? 'video' : list ? 'playlist' : 'other';
  return { kind, title: clean, url, videoUrl, playlistUrl };
}

/** What the address box means: a web address, a bare domain, or else a YouTube search. */
export function addressOf(text: string): string {
  const t = text.trim();
  if (!t) return '';
  if (/^https?:\/\//i.test(t)) return t;
  if (!/\s/.test(t) && /^[\w-]+(\.[\w-]+)+(:\d+)?(\/.*)?$/.test(t)) return `https://${t}`;
  return `https://www.youtube.com/results?search_query=${encodeURIComponent(t)}`;
}
