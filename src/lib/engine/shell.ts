/** Split a command line the way a shell would, but keep backslashes (Windows paths). */
export function shellSplit(text: string): string[] {
  const out: string[] = [];
  let cur = '';
  let quote: '"' | "'" | null = null;
  let has = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quote) {
      if (c === quote) quote = null;
      else if (c === '\\' && quote === '"' && text[i + 1] === '"') { cur += '"'; i++; }
      else cur += c;
    } else if (c === '"' || c === "'") { quote = c; has = true; }
    else if (/\s/.test(c)) {
      if (cur || has) out.push(cur);
      cur = ''; has = false;
    } else cur += c;
  }
  if (cur || has) out.push(cur);
  return out;
}

/** Quote one argument for display / copy (works in cmd, PowerShell and sh for plain cases). */
export function quoteArg(a: string): string {
  if (a === '') return '""';
  if (/^[\w@%+=:,./\\-]+$/.test(a)) return a;
  return '"' + a.replace(/"/g, '\\"') + '"';
}

export function joinCommand(bin: string, args: string[]): string {
  return [bin, ...args].map(quoteArg).join(' ');
}

/** Escape literal text for use inside a yt-dlp output template. */
export function escapeTemplate(s: string): string {
  return s.replace(/%/g, '%%');
}

/** Make text safe as one file or folder name on Windows and Linux. */
export function sanitizeName(s: string): string {
  const t = s.replace(/[<>:"/\\|?*\u0000-\u001f]/g, '_').replace(/[. ]+$/g, '').trim();
  return t || '_';
}
