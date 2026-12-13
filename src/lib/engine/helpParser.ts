// Builds the expert-mode schema from the output of `yt-dlp --help`, so the form always
// matches the installed yt-dlp version.

export type OptType = 'flag' | 'text' | 'number' | 'path' | 'choice';

export interface OptionDef {
  /** canonical flag: the long one when there is one (`--format`) */
  flag: string;
  aliases: string[];
  metavar: string;
  type: OptType;
  choices?: string[];
  repeatable: boolean;
  /** the value is optional (`--update-to [CHANNEL]@[TAG]`) */
  optionalValue: boolean;
  help: string;
  section: string;
}

export interface OptionSchema {
  version: string;
  sections: { name: string; options: OptionDef[] }[];
  byFlag: Map<string, OptionDef>;
}

const CHOICES: Record<string, string[]> = {
  '--merge-output-format': ['mkv', 'mp4', 'webm', 'mov', 'avi', 'flv', 'ogg'],
  '--audio-format': ['best', 'aac', 'alac', 'flac', 'm4a', 'mp3', 'opus', 'vorbis', 'wav'],
  '--recode-video': ['mp4', 'mkv', 'webm', 'mov', 'avi', 'flv', 'gif', 'ogg', 'opus', 'aac', 'flac', 'mp3', 'wav'],
  '--remux-video': ['mp4', 'mkv', 'webm', 'mov', 'avi', 'flv', 'gif', 'ogg'],
  '--convert-subs': ['ass', 'lrc', 'srt', 'vtt'],
  '--convert-thumbnails': ['jpg', 'png', 'webp'],
  '--ip-version': ['4', '6'],
  '--color': ['always', 'auto', 'never', 'no_color']
};
const NUMERIC = new Set(['N', 'NUMBER', 'COUNT', 'SECONDS', 'RETRIES', 'WIDTH', 'HEIGHT', 'TIMES']);
const PATHISH = /FILE|PATH|DIR|FOLDER/;

export function parseHelp(text: string, version = ''): OptionSchema {
  const lines = text.split(/\r?\n/);
  const sections: { name: string; options: OptionDef[] }[] = [];
  let section: { name: string; options: OptionDef[] } | null = null;
  let cur: OptionDef | null = null;
  let helpLines: string[] = [];
  const flush = () => {
    if (cur) {
      cur.help = helpLines.join(' ').replace(/\s+/g, ' ').trim();
      cur.repeatable = /multiple times|can be used multiple|specified multiple/i.test(cur.help);
      section?.options.push(cur);
    }
    cur = null; helpLines = [];
  };
  for (const line of lines) {
    const head = line.match(/^ {0,2}(\S.*) Options:\s*$/);
    if (head) {
      flush();
      section = { name: head[1], options: [] };
      sections.push(section);
      continue;
    }
    if (!section) continue;
    const opt = line.match(/^ {2,4}(-\S.*?)(?:\s{2,}(.*))?$/);
    if (opt) {
      flush();
      cur = parseSpec(opt[1], section.name);
      if (opt[2]) helpLines.push(opt[2]);
      continue;
    }
    if (cur && /^\s{10,}\S/.test(line)) helpLines.push(line.trim());
  }
  flush();
  const clean = sections.filter(s => s.options.length);
  const byFlag = new Map<string, OptionDef>();
  for (const s of clean) for (const o of s.options) { byFlag.set(o.flag, o); o.aliases.forEach(a => byFlag.set(a, o)); }
  return { version, sections: clean, byFlag };
}

function parseSpec(spec: string, section: string): OptionDef {
  // `-f, --format FORMAT`, `--no-playlist`, `--update-to [CHANNEL]@[TAG]`
  const parts = spec.split(/,\s+/);
  const flags: string[] = [];
  let metavar = '';
  for (const part of parts) {
    const m = part.match(/^(-{1,2}[\w-]+)(?:[ =](.+))?$/);
    if (!m) continue;
    flags.push(m[1]);
    if (m[2]) metavar = m[2].trim();
  }
  const long = flags.find(f => f.startsWith('--')) ?? flags[0] ?? spec;
  const aliases = flags.filter(f => f !== long);
  const optionalValue = metavar.startsWith('[');
  let type: OptType = 'flag';
  let choices: string[] | undefined;
  if (metavar) {
    const bare = metavar.replace(/[[\]]/g, '');
    if (CHOICES[long]) { type = 'choice'; choices = CHOICES[long]; }
    else if (NUMERIC.has(bare)) type = 'number';
    else if (PATHISH.test(bare)) type = 'path';
    else type = 'text';
  }
  return { flag: long, aliases, metavar, type, choices, repeatable: false, optionalValue, help: '', section };
}
