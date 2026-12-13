// Shared types of the engine (no UI, no Tauri imports: tested in node).
import type { LangSetting } from '../i18n';

export type Kind = 'video' | 'audio' | 'custom';
export type OptVal = string | number | boolean | string[];
export type ExpertOpts = Record<string, OptVal>;

export interface VideoOpts {
  /** max height in pixels, null = best */
  maxHeight: number | null;
  /** 'auto' lets yt-dlp choose (mkv/webm/mp4 by codecs) */
  container: 'auto' | 'mp4' | 'mkv' | 'webm' | 'mov';
  codec: 'any' | 'h264' | 'h265' | 'av1' | 'vp9';
  fps: number | null;
  hdr: boolean;
  /** re-encode the video after the download (needs ffmpeg support for the encoder) */
  recode: 'none' | 'h264' | 'h265' | 'av1';
}

export type AudioFormat = 'best' | 'mp3' | 'm4a' | 'aac' | 'opus' | 'flac' | 'wav' | 'vorbis' | 'alac';

export interface AudioOpts {
  format: AudioFormat;
  /** '320K', '128K' or a VBR scale '0'..'10'; '' = yt-dlp default */
  quality: string;
}

export interface EmbedOpts {
  subs: boolean;
  autoSubs: boolean;
  subLangs: string;
  thumbnail: boolean;
  metadata: boolean;
  chapters: boolean;
  infoJson: boolean;
  splitChapters: boolean;
  sponsorblockRemove: string[];
}

export interface Preset {
  id: string;
  name: string;
  kind: Kind;
  video: VideoOpts;
  audio: AudioOpts;
  /** yt-dlp format selector or format ids (137+140) for kind 'custom' */
  custom: { format: string; container: 'auto' | 'mp4' | 'mkv' | 'webm' | 'mov' };
  embed: EmbedOpts;
  /** any yt-dlp option by flag (`--retries`: 10); applied after the typed options */
  expert: ExpertOpts;
  /** free text, split like a shell would, appended last */
  extra: string;
  builtin?: boolean;
}

export interface Settings {
  folder: string;
  template: string;
  /** playlist items go into a sub folder named after the playlist */
  playlistFolder: boolean;
  /** prefix playlist file names with the zero padded index */
  numberPrefix: boolean;
  /** keep one archive file so that re-runs skip what was downloaded */
  useArchive: boolean;
  cookiesBrowser: string;
  cookiesFile: string;
  proxy: string;
  rateLimit: string;
  concurrency: number;
  ytdlpPath: string;
  ffmpegPath: string;
  denoPath: string;
  jsSolver: boolean;
  channel: 'stable' | 'nightly' | 'master';
  theme: 'dark' | 'light' | 'system';
  language: LangSetting;
  clipboardWatch: boolean;
  hotkey: string;
  closeToTray: boolean;
  /** look for a new version of the app at start and once a day */
  checkUpdates: boolean;
  /** block ads in the Browse tab */
  adblock: boolean;
  defaultPreset: string;
  /** options and free text applied to every download, below the preset's own */
  globalExpert: ExpertOpts;
  globalExtra: string;
}

export type JobStatus =
  | 'queued' | 'downloading' | 'processing' | 'paused' | 'done' | 'failed' | 'canceled';

export interface JobPlaylist { title: string; index: number; count: number }

export interface Job {
  id: string;
  url: string;
  title: string;
  thumbnail: string;
  duration: number | null;
  videoId: string;
  status: JobStatus;
  /** 0..100 */
  percent: number;
  stage: string;
  speed: number | null;
  eta: number | null;
  downloaded: number;
  total: number | null;
  filepath: string;
  error: string;
  presetName: string;
  /** the full preset the job was added with (a copy) */
  preset: Preset;
  folder: string;
  template: string;
  playlist: JobPlaylist | null;
  subscriptionId: string;
  added: number;
  finished: number;
  attempts: number;
}

export interface Subscription {
  id: string;
  url: string;
  title: string;
  presetId: string;
  folder: string;
  intervalHours: number;
  enabled: boolean;
  lastCheck: number;
  seen: string[];
  lastError: string;
}

export interface ProbeFormat {
  format_id: string;
  ext: string;
  resolution: string;
  height: number | null;
  fps: number | null;
  vcodec: string;
  acodec: string;
  abr: number | null;
  vbr: number | null;
  tbr: number | null;
  filesize: number | null;
  note: string;
  dynamic_range: string;
}

export interface ProbeEntry {
  /** a private or deleted video that the playlist still lists */
  unavailable?: boolean;
  id: string;
  url: string;
  title: string;
  duration: number | null;
  thumbnail: string;
  uploader: string;
  index: number;
}

export interface ProbeResult {
  kind: 'video' | 'playlist';
  url: string;
  title: string;
  uploader: string;
  thumbnail: string;
  duration: number | null;
  id: string;
  formats: ProbeFormat[];
  entries: ProbeEntry[];
  entryCount: number;
}
