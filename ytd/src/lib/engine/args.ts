import { escapeTemplate, sanitizeName, shellSplit } from './shell';
import type { ExpertOpts, Job, Preset, Settings } from './types';

/** Markers of the machine readable lines the app asks yt-dlp to print. */
export const M = { plan: 'YTDPLAN|', prog: 'YTDP|', pp: 'YTDPP|', file: 'YTDF|', info: 'YTDI|' } as const;

const RECODE_ENCODER: Record<string, string> = { h264: 'libx264', h265: 'libx265', av1: 'libsvtav1' };

function expertArgs(opts: ExpertOpts): string[] {
  const out: string[] = [];
  for (const [flag, val] of Object.entries(opts)) {
    if (val === false || val === '' || (Array.isArray(val) && val.length === 0)) continue;
    if (val === true) out.push(flag);
    else if (Array.isArray(val)) for (const v of val) out.push(flag, v);
    else out.push(flag, String(val));
  }
  return out;
}

/** Options for the preset only: format selection, post processing, embeds. */
export function presetArgs(p: Preset): string[] {
  const a: string[] = [];
  if (p.kind === 'video') {
    const v = p.video;
    const sort: string[] = [];
    if (v.maxHeight) sort.push(`res:${v.maxHeight}`);
    if (v.fps) sort.push(`fps:${v.fps}`);
    if (v.codec === 'h264') sort.push('vcodec:h264');
    else if (v.codec === 'h265') sort.push('vcodec:h265');
    else if (v.codec === 'av1') sort.push('vcodec:av01');
    else if (v.codec === 'vp9') sort.push('vcodec:vp9');
    if (v.hdr) sort.push('hdr:12');
    if (v.container === 'mp4' || v.container === 'mov') sort.push('ext:mp4:m4a');
    else if (v.container === 'webm') sort.push('ext:webm:webm');
    a.push('-f', 'bv*+ba/b');
    if (sort.length) a.push('-S', sort.join(','));
    if (v.container !== 'auto') a.push('--merge-output-format', v.container);
    if (v.recode !== 'none') {
      const target = v.container === 'auto' ? 'mp4' : v.container;
      a.push('--recode-video', target, '--postprocessor-args', `VideoConvertor:-c:v ${RECODE_ENCODER[v.recode]}`);
    }
  } else if (p.kind === 'audio') {
    a.push('-f', 'ba/b', '-x', '--audio-format', p.audio.format);
    if (p.audio.quality) a.push('--audio-quality', p.audio.quality);
  } else {
    a.push('-f', p.custom.format || 'bv*+ba/b');
    if (p.custom.container !== 'auto') a.push('--merge-output-format', p.custom.container);
  }
  const e = p.embed;
  if (e.subs || e.autoSubs) {
    if (e.subs) a.push('--write-subs');
    if (e.autoSubs) a.push('--write-auto-subs');
    if (e.subLangs) a.push('--sub-langs', e.subLangs);
    if (p.kind !== 'audio') a.push('--embed-subs');
  }
  if (e.thumbnail) a.push('--embed-thumbnail');
  if (e.metadata) a.push('--embed-metadata');
  if (e.chapters) a.push('--embed-chapters');
  if (e.infoJson) a.push('--write-info-json');
  if (e.splitChapters) a.push('--split-chapters');
  if (e.sponsorblockRemove.length) a.push('--sponsorblock-remove', e.sponsorblockRemove.join(','));
  a.push(...expertArgs(p.expert));
  if (p.extra.trim()) a.push(...shellSplit(p.extra));
  return a;
}

/** Options from the settings that apply to every download. */
export function globalArgs(s: Settings, archiveFile = ''): string[] {
  const a: string[] = [];
  if (s.cookiesFile) a.push('--cookies', s.cookiesFile);
  else if (s.cookiesBrowser) a.push('--cookies-from-browser', s.cookiesBrowser);
  if (s.proxy) a.push('--proxy', s.proxy);
  if (s.rateLimit) a.push('--limit-rate', s.rateLimit);
  if (s.ffmpegPath) a.push('--ffmpeg-location', s.ffmpegPath);
  if (s.jsSolver) {
    a.push('--remote-components', 'ejs:github');
    if (s.denoPath) a.push('--js-runtimes', `deno:${s.denoPath}`);
  }
  if (archiveFile) a.push('--download-archive', archiveFile);
  a.push(...expertArgs(s.globalExpert));
  if (s.globalExtra.trim()) a.push(...shellSplit(s.globalExtra));
  return a;
}

const PROGRESS =
  'download:' + M.prog +
  '%(progress.status)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|' +
  '%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s|' +
  '%(progress.fragment_index)s|%(progress.fragment_count)s|%(info.format_id)s';

/** Where and under which name the job is stored. */
export function outputPaths(j: Pick<Job, 'folder' | 'template' | 'playlist'>, s: Settings): { dir: string; template: string } {
  let dir = j.folder || s.folder;
  let template = j.template || s.template;
  if (j.playlist) {
    if (s.playlistFolder) dir = dir.replace(/[\\/]+$/, '') + '/' + sanitizeName(j.playlist.title);
    if (s.numberPrefix) {
      const w = Math.max(2, String(j.playlist.count).length);
      template = escapeTemplate(String(j.playlist.index).padStart(w, '0')) + ' - ' + template;
    }
  }
  return { dir, template };
}

/** The full yt-dlp argument list of a job (without the program name). */
export function buildJobArgs(j: Pick<Job, 'url' | 'preset' | 'folder' | 'template' | 'playlist'>, s: Settings, archiveFile = ''): string[] {
  const { dir, template } = outputPaths(j, s);
  return [
    '--ignore-config', '--encoding', 'utf-8', '--no-warnings', '--newline', '--progress', '--color', 'no_color',
    '--no-simulate', '--no-playlist',
    '--progress-template', PROGRESS,
    '--progress-template', 'postprocess:' + M.pp + '%(progress.status)s|%(progress.postprocessor)s',
    '--print', 'before_dl:' + M.plan + '%(requested_formats.:.{format_id,filesize,filesize_approx})j',
    '--print', 'before_dl:' + M.info + '%(id)s|%(duration)s|%(title)s',
    '--print', 'after_move:' + M.file + '%(filepath)s',
    ...(dir ? ['-P', dir] : []),
    '-o', template,
    ...globalArgs(s, archiveFile),
    ...presetArgs(j.preset),
    '--', j.url
  ];
}

/** The command a user can paste into a terminal (no machine readable extras). */
export function previewArgs(j: Pick<Job, 'url' | 'preset' | 'folder' | 'template' | 'playlist'>, s: Settings, archiveFile = ''): string[] {
  const { dir, template } = outputPaths(j, s);
  return [
    ...(dir ? ['-P', dir] : []), '-o', template,
    ...globalArgs(s, archiveFile), ...presetArgs(j.preset), j.url
  ];
}
