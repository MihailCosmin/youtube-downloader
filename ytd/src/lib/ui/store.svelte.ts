// One App instance for the whole UI. The engine mutates plain objects; `ui.rev` tells
// the components to read them again (at most ~7 times a second).
import { App } from '../engine/app';
import { errorText, setLanguage, t, type Key, type Params } from '../i18n';

export type View = 'download' | 'browse' | 'queue' | 'history' | 'subs' | 'presets' | 'expert' | 'settings';

export const app = new App();
export const ui = $state({
  rev: 0,
  ready: false,
  view: 'download' as View,
  /** the language on screen */
  lang: setLanguage('system'),
  /** text in the big URL box (kept while switching views) */
  input: '',
  toast: '',
  /** URL seen in the clipboard, waiting for the user's yes */
  clip: '',
  /** version of a newer app that can be installed */
  update: '',
  /** progress text while the update is installed */
  updating: '',
  /** the banner was closed */
  updateLater: false,
  /** what the Browse tab shows */
  page: { url: '', title: '' },
  /** the ad blocker of the Browse tab (adblock.rs Status) */
  adblock: null as AdblockStatus | null
});

export interface AdblockStatus {
  updated: number; rules: number; lists: number; failed: string[]; resources: string;
  ready: boolean; updating: boolean; error: string;
}

/** `t` for components: they render again when the language changes. */
export function tr(key: Key, params?: Params): string {
  void ui.lang;
  return t(key, params);
}

let pending = false;
app.onChange = () => {
  if (pending) return;
  pending = true;
  setTimeout(() => { pending = false; ui.rev++; }, 150);
};

let toastTimer: ReturnType<typeof setTimeout>;
export function toast(text: string) {
  ui.toast = text;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { ui.toast = ''; }, 6000);
}

/** Run an action and show its error instead of losing it. */
export async function guard<T>(f: () => Promise<T> | T): Promise<T | undefined> {
  try { return await f(); } catch (e) { toast(errorText(e instanceof Error ? e.message : String(e))); return undefined; }
}

export const copy = <T>(v: T): T => JSON.parse(JSON.stringify(v));
