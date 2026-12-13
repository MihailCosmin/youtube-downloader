import type { OptionSchema } from './helpParser';
import { shellSplit } from './shell';
import type { ExpertOpts } from './types';

/** Parse the text of a yt-dlp config file into expert options; what is not recognised goes to `extra`. */
export function importConfig(text: string, schema: OptionSchema | null): { expert: ExpertOpts; extra: string } {
  const expert: ExpertOpts = {};
  const extra: string[] = [];
  const tokens: string[] = [];
  for (const line of text.split(/\r?\n/)) {
    const t = line.replace(/(^|\s)#.*$/, '').trim();
    if (t) tokens.push(...shellSplit(t));
  }
  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i];
    const eq = tok.match(/^(--[\w-]+)=(.*)$/);
    const flag = eq ? eq[1] : tok;
    const def = schema?.byFlag.get(flag);
    if (!def) { extra.push(tok); continue; }
    const key = def.flag;
    if (def.type === 'flag') { expert[key] = true; continue; }
    let value: string | undefined = eq ? eq[2] : undefined;
    if (value === undefined) {
      const next = tokens[i + 1];
      if (next !== undefined && !(next.startsWith('-') && next.length > 1 && /^-{1,2}[A-Za-z]/.test(next))) { value = next; i++; }
      else if (def.optionalValue) value = '';
      else { extra.push(tok); continue; }
    }
    if (def.repeatable) {
      const cur = expert[key];
      expert[key] = Array.isArray(cur) ? [...cur, value] : [value];
    } else expert[key] = def.type === 'number' && value !== '' && !isNaN(Number(value)) ? Number(value) : value;
  }
  return { expert, extra: extra.map(t => (/\s/.test(t) ? `"${t}"` : t)).join(' ') };
}

/** Write expert options as the text of a yt-dlp config file. */
export function exportConfig(expert: ExpertOpts, extra = ''): string {
  const lines: string[] = [];
  for (const [flag, val] of Object.entries(expert)) {
    if (val === false || val === '' || (Array.isArray(val) && !val.length)) continue;
    const q = (v: string) => (/[\s"#]/.test(v) ? `"${v.replace(/"/g, '\\"')}"` : v);
    if (val === true) lines.push(flag);
    else if (Array.isArray(val)) val.forEach(v => lines.push(`${flag} ${q(v)}`));
    else lines.push(`${flag} ${q(String(val))}`);
  }
  if (extra.trim()) lines.push(extra.trim());
  return lines.join('\n') + (lines.length ? '\n' : '');
}
