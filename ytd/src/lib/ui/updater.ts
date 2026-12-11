// Updates of the app itself, from the latest GitHub release (published by scripts/release.mjs).
import { getVersion } from '@tauri-apps/api/app';
import { invoke } from '@tauri-apps/api/core';
import { check, type Update } from '@tauri-apps/plugin-updater';
import { backend } from '../engine/backend';
import { t } from '../i18n';
import { app, ui } from './store.svelte';

/** State file that tells the next start it follows an update. */
const MARK = 'update.json';
let found: Update | null = null;

export const appVersion = () => getVersion();

/** The version that can be installed, or '' when this one is the newest. */
export async function checkForUpdate(): Promise<string> {
  if (ui.updating) return ui.update;
  found = await check({ timeout: 30_000 });
  ui.update = found?.version ?? '';
  return ui.update;
}

export async function installUpdate() {
  if (!found || ui.updating) return;
  let size = 0;
  let got = 0;
  ui.updating = t('update.downloading');
  try {
    // the download inherits the timeout of the check unless it gets its own
    await found.download(e => {
      if (e.event === 'Started') size = e.data.contentLength ?? 0;
      else if (e.event === 'Progress') {
        got += e.data.chunkLength;
        if (size) ui.updating = `${t('update.downloading')} ${Math.floor((got / size) * 100)}%`;
      }
    }, { timeout: 3600_000 });
    ui.updating = t('update.installing');
    await app.queue.shutdown();
    await app.flush();
    await backend().writeState(MARK, JSON.stringify({ at: Date.now() }));
    await found.install(); // on Windows the app ends here and the installer starts the new one
    await invoke('restart');
  } catch (e) {
    await backend().writeState(MARK, '');
    app.queue.reopen();
    throw e;
  } finally {
    ui.updating = '';
  }
}

/** True on the first start after an update. */
export async function restartedByUpdate(): Promise<boolean> {
  const text = await backend().readState(MARK).catch(() => null);
  if (!text) return false;
  await backend().writeState(MARK, '');
  try { return Date.now() - JSON.parse(text).at < 10 * 60_000; } catch { return false; }
}
