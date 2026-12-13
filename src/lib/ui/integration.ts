// Everything that ties the app to the desktop: window, tray, hotkey, clipboard, links, theme.
import { invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';
import { getCurrentWindow } from '@tauri-apps/api/window';
import { register, unregisterAll } from '@tauri-apps/plugin-global-shortcut';
import { backend, setBackend } from '../engine/backend';
import { parseLaunchArgs } from '../engine/launch';
import { extractUrls } from '../engine/probe';
import { presetLabel, setLanguage, t } from '../i18n';
import { tauriBackend } from '../tauri';
import { app, guard, toast, ui, type AdblockStatus } from './store.svelte';
import { checkForUpdate, restartedByUpdate } from './updater';

export function downloadUrls(urls: string[], presetId = '') {
  if (!urls.length) return;
  const preset = app.presets.find(p => p.id === presetId || p.name === presetId) ?? app.preset(app.settings.defaultPreset);
  const n = app.addUrls(urls, preset).length;
  toast(n ? t('toast.addedPreset', { n, preset: presetLabel(preset.name) }) : t('toast.alreadyQueued'));
}

async function downloadClipboard() {
  const urls = extractUrls(await backend().readClipboard());
  if (urls.length) downloadUrls(urls);
  else toast(t('toast.noLink'));
}

function handleArgs(argv: string[]) {
  const r = parseLaunchArgs(argv);
  downloadUrls(r.urls, r.preset);
}

let hotkey = '';
async function applyHotkey() {
  const wanted = app.settings.hotkey.trim();
  if (wanted === hotkey) return;
  hotkey = wanted;
  await unregisterAll();
  if (wanted) {
    await register(wanted, e => { if (e.state === 'Pressed') void guard(downloadClipboard); })
      .catch(error => toast(t('toast.hotkey', { key: wanted, error: String(error) })));
  }
}

export function applyTheme() {
  const t = app.settings.theme;
  const light = t === 'light' || (t === 'system' && matchMedia('(prefers-color-scheme: light)').matches);
  document.documentElement.dataset.theme = light ? 'light' : 'dark';
  // the title bar follows too (null = as the system)
  void guard(() => getCurrentWindow().setTheme(t === 'system' ? null : light ? 'light' : 'dark'));
}

let trayLang = '';
function applyLanguage() {
  ui.lang = setLanguage(app.settings.language);
  document.documentElement.lang = ui.lang;
  if (ui.lang === trayLang) return;
  trayLang = ui.lang;
  void guard(() => invoke('tray_labels', { show: t('tray.show'), paste: t('tray.paste'), quit: t('tray.quit') }));
}

/** Called after a settings change. */
export function applySettings() {
  applyLanguage();
  applyTheme();
  void guard(applyHotkey);
  void guard(() => invoke('adblock_set_enabled', { on: app.settings.adblock }));
}

function watchClipboard() {
  let last: string | null = null;
  setInterval(async () => {
    if (!app.settings.clipboardWatch) { last = null; return; }
    const text = await backend().readClipboard();
    // what was already there when watching began is not news
    if (last !== null && text !== last) {
      const urls = extractUrls(text);
      if (urls.length && text.trim().startsWith('http') && !ui.input.includes(urls[0])) ui.clip = urls.join('\n');
    }
    last = text;
  }, 1500);
}

function acceptDrops() {
  addEventListener('dragover', e => e.preventDefault());
  addEventListener('drop', e => {
    e.preventDefault();
    const text = e.dataTransfer?.getData('text/uri-list') || e.dataTransfer?.getData('text/plain') || '';
    const urls = extractUrls(text);
    if (urls.length) { ui.input = urls.join('\n'); ui.view = 'download'; }
  });
}

async function quit() {
  await app.queue.shutdown();
  await app.flush();
  await invoke('quit');
}

export async function start() {
  setBackend(tauriBackend(() => ({
    'yt-dlp': app.settings.ytdlpPath, ffmpeg: app.settings.ffmpegPath, deno: app.settings.denoPath
  })));
  await app.init();
  ui.ready = true;
  ui.rev++;
  applySettings();
  acceptDrops();
  watchClipboard();
  await listen<string[]>('launch', e => handleArgs(e.payload));
  await listen('tray-paste', () => void guard(downloadClipboard));
  await listen('quit-requested', () => void guard(quit));
  await listen<{ url: string; title: string }>('browse-page', e => { ui.page = e.payload; });
  await listen<AdblockStatus>('adblock-status', e => { ui.adblock = e.payload; });
  void invoke<AdblockStatus>('adblock_status').then(s => { ui.adblock = s; }).catch(e => console.warn(e));
  await getCurrentWindow().onCloseRequested(async e => {
    e.preventDefault();
    if (app.settings.closeToTray) await getCurrentWindow().hide();
    else await quit();
  });
  // after an update the installer passes the old command line again: those links were already added
  if (!(await restartedByUpdate())) handleArgs(await invoke<string[]>('launch_args'));
  // silent: offline or no release yet is not worth a message
  const lookForUpdate = () => { if (app.settings.checkUpdates) void checkForUpdate().catch(e => console.warn(e)); };
  lookForUpdate();
  setInterval(lookForUpdate, 24 * 3600_000);
  void app.checkDueSubscriptions();
  // so the Expert tab has the option list when it is opened; kept on disk after the first time
  void app.schema().catch(e => console.warn(e));
  setInterval(() => void app.checkDueSubscriptions(), 5 * 60_000);
}
