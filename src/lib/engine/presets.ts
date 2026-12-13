import type { AudioOpts, EmbedOpts, Preset, Settings, VideoOpts } from './types';

export const defaultVideo = (): VideoOpts => ({
  maxHeight: null, container: 'auto', codec: 'any', fps: null, hdr: false, recode: 'none'
});
export const defaultAudio = (): AudioOpts => ({ format: 'mp3', quality: '320K' });
export const defaultEmbed = (): EmbedOpts => ({
  subs: false, autoSubs: false, subLangs: 'en.*', thumbnail: false, metadata: false,
  chapters: false, infoJson: false, splitChapters: false, sponsorblockRemove: []
});

export function newPreset(p: Partial<Preset> & { id: string; name: string }): Preset {
  return {
    kind: 'video', video: defaultVideo(), audio: defaultAudio(),
    custom: { format: 'bv*+ba/b', container: 'auto' }, embed: defaultEmbed(),
    expert: {}, extra: '', ...p
  };
}

export const BUILTIN_PRESETS: Preset[] = [
  newPreset({ id: 'video-best', name: 'Video: best', kind: 'video', builtin: true }),
  newPreset({
    id: 'video-1080-mp4', name: 'Video: 1080p MP4 (TV friendly)', kind: 'video', builtin: true,
    video: { maxHeight: 1080, container: 'mp4', codec: 'h264', fps: null, hdr: false, recode: 'none' },
    embed: { ...defaultEmbed(), metadata: true, thumbnail: true }
  }),
  newPreset({
    id: 'video-720-mp4', name: 'Video: 720p MP4', kind: 'video', builtin: true,
    video: { maxHeight: 720, container: 'mp4', codec: 'h264', fps: null, hdr: false, recode: 'none' }
  }),
  newPreset({
    id: 'audio-mp3-320', name: 'Audio: MP3 320k, cover and tags', kind: 'audio', builtin: true,
    audio: { format: 'mp3', quality: '320K' },
    embed: { ...defaultEmbed(), metadata: true, thumbnail: true }
  }),
  newPreset({
    id: 'audio-m4a', name: 'Audio: M4A best, cover and tags', kind: 'audio', builtin: true,
    audio: { format: 'm4a', quality: '0' },
    embed: { ...defaultEmbed(), metadata: true, thumbnail: true }
  }),
  newPreset({
    id: 'audio-flac', name: 'Audio: FLAC lossless', kind: 'audio', builtin: true,
    audio: { format: 'flac', quality: '' },
    embed: { ...defaultEmbed(), metadata: true, thumbnail: true }
  }),
  newPreset({
    id: 'archive', name: 'Archive: best + subs + metadata', kind: 'video', builtin: true,
    video: { maxHeight: null, container: 'mkv', codec: 'any', fps: null, hdr: false, recode: 'none' },
    embed: {
      ...defaultEmbed(), subs: true, autoSubs: false, subLangs: 'all,-live_chat',
      thumbnail: true, metadata: true, chapters: true, infoJson: true
    }
  })
];

export const defaultSettings = (folder = ''): Settings => ({
  folder,
  template: '%(title)s [%(id)s].%(ext)s',
  playlistFolder: true,
  numberPrefix: false,
  useArchive: false,
  cookiesBrowser: '',
  cookiesFile: '',
  proxy: '',
  rateLimit: '',
  concurrency: 2,
  ytdlpPath: '',
  ffmpegPath: '',
  denoPath: '',
  jsSolver: true,
  channel: 'stable',
  theme: 'dark',
  language: 'system',
  clipboardWatch: true,
  hotkey: 'CommandOrControl+Shift+Y',
  closeToTray: false,
  checkUpdates: true,
  adblock: true,
  defaultPreset: 'video-best',
  globalExpert: {},
  globalExtra: ''
});

/** Resolution choices for the quality picker. */
export const HEIGHTS = [4320, 2160, 1440, 1080, 720, 480, 360, 240, 144];
export const AUDIO_FORMATS = ['mp3', 'm4a', 'aac', 'opus', 'flac', 'wav', 'vorbis', 'alac', 'best'] as const;
export const AUDIO_QUALITIES = ['', '320K', '256K', '192K', '160K', '128K', '96K', '64K', '0', '2', '5', '9'];
export const SPONSORBLOCK = [
  'sponsor', 'intro', 'outro', 'selfpromo', 'interaction', 'preview', 'music_offtopic', 'filler'
];
