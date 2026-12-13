import { t as word } from '../i18n';
import type { ProbeEntry } from './types';

/**
 * Selection query for the playlist table: comma separated terms, union of
 *   `3`, `3-10`, `15-` (to the end), `-5` (first five), `new` (not downloaded yet), `all`
 *   (both also in the interface language),
 *   or any other text = the title contains it.
 * Returns the set of entry indexes (entry.index, 1 based).
 */
export function selectByQuery(entries: ProbeEntry[], query: string, downloaded: Set<string> = new Set()): Set<number> {
  const out = new Set<number>();
  const max = entries.length ? Math.max(...entries.map(e => e.index)) : 0;
  for (const raw of query.split(',')) {
    const t = raw.trim();
    if (!t) continue;
    const lower = t.toLowerCase();
    let m: RegExpMatchArray | null;
    if (lower === 'all' || lower === word('pl.allWord')) entries.forEach(e => out.add(e.index));
    else if (lower === 'new' || lower === 'not downloaded' || lower === word('pl.new')) entries.filter(e => !downloaded.has(e.id) && !e.unavailable).forEach(e => out.add(e.index));
    else if ((m = t.match(/^(\d+)$/))) out.add(Number(m[1]));
    else if ((m = t.match(/^(\d*)\s*-\s*(\d*)$/)) && (m[1] || m[2])) {
      const a = m[1] ? Number(m[1]) : 1, b = m[2] ? Number(m[2]) : max;
      for (let i = Math.min(a, b); i <= Math.max(a, b); i++) out.add(i);
    } else entries.filter(e => e.title.toLowerCase().includes(lower)).forEach(e => out.add(e.index));
  }
  const valid = new Set(entries.map(e => e.index));
  return new Set([...out].filter(i => valid.has(i)));
}
