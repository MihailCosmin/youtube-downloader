// The interface language. Plain TypeScript (the engine uses it too); Svelte components call
// `tr` from the store, which renders them again when the language changes.
import { STRINGS } from './strings';

/** In the order of the columns of STRINGS. */
export const LANGUAGES = [
  ['en', 'English'], ['ro', 'Română'], ['de', 'Deutsch'], ['fr', 'Français'], ['es', 'Español'], ['it', 'Italiano']
] as const;

export type Lang = (typeof LANGUAGES)[number][0];
/** The setting: a language, or the one of the operating system. */
export type LangSetting = Lang | 'system';
export type Key = keyof typeof STRINGS;
export type Params = Record<string, string | number>;

const CODES: readonly Lang[] = LANGUAGES.map(l => l[0]);
let current: Lang = 'en';

export function resolveLanguage(setting: LangSetting, system = globalThis.navigator?.language ?? 'en'): Lang {
  if (setting !== 'system' && CODES.includes(setting)) return setting;
  const base = system.slice(0, 2).toLowerCase() as Lang;
  return CODES.includes(base) ? base : 'en';
}

export function setLanguage(setting: LangSetting): Lang {
  current = resolveLanguage(setting);
  return current;
}

/** Locale for dates: the chosen language (with the system's region when it matches). */
export function dateLocale(): string {
  const system = globalThis.navigator?.language ?? '';
  return system.startsWith(current) ? system : current;
}

export function t(key: Key, params: Params = {}): string {
  const text = STRINGS[key][CODES.indexOf(current)];
  return text.replace(/\{(\w+)\}/g, (all, name: string) => (name in params ? String(params[name]) : all));
}

const byEnglish = (prefix: string) =>
  new Map((Object.keys(STRINGS) as Key[]).filter(k => k.startsWith(prefix)).map(k => [STRINGS[k][0] as string, k]));
const STAGES = byEnglish('stage.');
const PRESETS = byEnglish('preset.');

// jobs and history store the English texts, so they follow a later change of language

/** A job's stage, as stored, in the current language. */
export function stageText(stage: string): string {
  const part = stage.match(/^Downloading (\d+\/\d+)$/);
  if (part) return `${t('stage.downloading')} ${part[1]}`;
  const key = STAGES.get(stage);
  return key ? t(key) : stage;
}

/** The name of a built-in preset in the current language; the user's own names stay. */
export function presetLabel(name: string): string {
  const key = PRESETS.get(name);
  return key ? t(key) : name;
}

/** The messages of the Rust side that a user can run into. */
export function errorText(message: string): string {
  let m = message.match(/^(\S+) was not found; set its path in the settings$/);
  if (m) return t('err.toolMissing', { tool: m[1] });
  m = message.match(/^not a folder: (.*)$/);
  if (m) return t('err.notFolder', { path: m[1] });
  m = message.match(/^not found: (.*)$/);
  return m ? t('err.notFound', { path: m[1] }) : message;
}
