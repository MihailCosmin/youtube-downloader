import { rmSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { App } from '../src/lib/engine/app';
import { buildJobArgs, presetArgs } from '../src/lib/engine/args';
import { setBackend } from '../src/lib/engine/backend';
import { exportConfig, importConfig } from '../src/lib/engine/config';
import { parseHelp } from '../src/lib/engine/helpParser';
import { parseLaunchArgs } from '../src/lib/engine/launch';
import { BUILTIN_PRESETS, defaultSettings } from '../src/lib/engine/presets';
import { parseProbe } from '../src/lib/engine/probe';
import { ProgressParser } from '../src/lib/engine/progress';
import { selectByQuery } from '../src/lib/engine/ranges';
import { shellSplit } from '../src/lib/engine/shell';
import { errorText, presetLabel, resolveLanguage, setLanguage, stageText, t } from '../src/lib/i18n';
import { STRINGS } from '../src/lib/i18n/strings';
import { nodeBackend } from './nodeBackend';
import { testDir } from './tmp';

const preset = (id: string) => BUILTIN_PRESETS.find(p => p.id === id)!;

describe('arguments', () => {
  it('splits like a shell and keeps backslashes', () => {
    expect(shellSplit('-o "C:\\a b\\%(title)s" --x \'y z\' ""')).toEqual(['-o', 'C:\\a b\\%(title)s', '--x', 'y z', '']);
  });
  it('builds audio and video presets', () => {
    expect(presetArgs(preset('audio-mp3-320')).join(' ')).toContain('-x --audio-format mp3 --audio-quality 320K');
    expect(presetArgs(preset('video-1080-mp4')).join(' ')).toContain('-S res:1080,vcodec:h264,ext:mp4:m4a --merge-output-format mp4');
  });
  it('ends with the URL and puts playlist items in their folder, numbered', () => {
    const s = { ...defaultSettings('D:/dl'), numberPrefix: true };
    const a = buildJobArgs({ url: '-weird', preset: preset('video-best'), folder: '', template: '', playlist: { title: 'A: b', index: 3, count: 120 } }, s);
    expect(a.slice(-2)).toEqual(['--', '-weird']);
    expect(a[a.indexOf('-P') + 1]).toBe('D:/dl/A_ b');
    expect(a[a.indexOf('-o') + 1]).toBe('003 - %(title)s [%(id)s].%(ext)s');
  });
  it('reads launch arguments and ytdl:// links', () => {
    expect(parseLaunchArgs(['-p', 'audio-m4a', 'https://a.example/1'])).toEqual({ urls: ['https://a.example/1'], preset: 'audio-m4a' });
    expect(parseLaunchArgs(['ytdl://download?url=https%3A%2F%2Fa.example%2Fv%3Fx%3D1&preset=archive']))
      .toEqual({ urls: ['https://a.example/v?x=1'], preset: 'archive' });
  });
});

describe('languages', () => {
  it('follows the system and falls back to English', () => {
    expect(resolveLanguage('system', 'ro-RO')).toBe('ro');
    expect(resolveLanguage('system', 'ja-JP')).toBe('en');
    expect(resolveLanguage('de', 'ro-RO')).toBe('de');
  });
  it('keeps the same placeholders in every translation', () => {
    const names = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort();
    for (const [key, row] of Object.entries(STRINGS)) {
      for (const text of row) expect(names(text), key).toEqual(names(row[0]));
    }
  });
  it('translates stored stages, built-in presets, engine errors and selection words', () => {
    setLanguage('ro');
    try {
      expect(t('dl.formatsCount', { n: 3 })).toBe('formate: 3');
      expect(stageText('Downloading 1/2')).toBe('Se descarcă 1/2');
      expect(stageText('Merging')).toBe('Se combină');
      expect(presetLabel('Audio: FLAC lossless')).toBe('Audio: FLAC fără pierderi');
      expect(presetLabel('My own')).toBe('My own');
      expect(errorText('not found: /a b')).toBe('negăsit: /a b');
      const { entries } = parseProbe({ entries: [{ id: 'a' }, { id: 'b' }] }, 'u');
      expect([...selectByQuery(entries, 'noi', new Set(['a']))]).toEqual([2]);
    } finally { setLanguage('en'); }
  });
});

describe('probe', () => {
  it('tells feed items without an id apart', () => {
    const r = parseProbe({ _type: 'playlist', entries: [{ url: 'http://x/a.mp3', title: 'a' }, { url: 'http://x/b.mp3' }] }, 'http://x/feed');
    expect(r.entries.map(e => e.id)).toEqual(['http://x/a.mp3', 'http://x/b.mp3']);
  });
});

describe('progress', () => {
  it('shows the total of all streams from the start, or none', () => {
    const known = new ProgressParser();
    known.feed('YTDPLAN|[{"format_id": "395", "filesize": 6000000}, {"format_id": "251", "filesize": 2000000}]');
    expect(known.feed('YTDP|downloading|4000000|6000000|NA|100|5|NA|NA|395')).toMatchObject({ percent: 49.5, total: 8000000 });
    const unknown = new ProgressParser();
    unknown.feed('YTDPLAN|[{"format_id": "395"}, {"format_id": "251"}]');
    expect(unknown.feed('YTDP|downloading|4000000|6000000|NA|100|5|NA|NA|395')).toMatchObject({ total: null });
  });

  it('combines two streams into one rising percentage', () => {
    const p = new ProgressParser();
    p.feed('YTDPLAN|[{"format_id": "395", "filesize": 1000000}, {"format_id": "251", "filesize_approx": 1000000}]');
    const a = p.feed('YTDP|downloading|500|1000000|NA|100|5|NA|NA|395')!;
    expect(a.stage).toBe('Downloading 1/2');
    const b = p.feed('YTDP|finished|1000000|1000000|NA|NA|NA|NA|NA|395')!;
    const c = p.feed('YTDP|downloading|500000|1000000|NA|100|5|NA|NA|251')!;
    expect(b.percent).toBeCloseTo(49.5);
    expect(c.percent).toBeCloseTo(74.25);
    expect(p.feed('YTDPP|started|Merger')).toMatchObject({ status: 'processing', stage: 'Merging' });
    expect(p.feed('YTDF|D:\\x.webm')).toMatchObject({ filepath: 'D:\\x.webm', percent: 100 });
    p.feed('ERROR: nope');
    expect(p.lastError).toBe('nope');
  });
});

describe('playlist selection', () => {
  const entries = [1, 2, 3, 4, 5].map(i => ({ index: i, id: 'v' + i, title: i === 4 ? 'Live Set' : 'song ' + i, url: '', duration: null, thumbnail: '', uploader: '' }));
  it('understands numbers, ranges, new and text', () => {
    expect([...selectByQuery(entries, '2-3, 5')]).toEqual([2, 3, 5]);
    expect([...selectByQuery(entries, '-2, live')]).toEqual([1, 2, 4]);
    expect([...selectByQuery(entries, 'new', new Set(['v1', 'v2', 'v3', 'v4']))]).toEqual([5]);
  });
});

describe('expert mode', () => {
  it('reads every option of the installed yt-dlp and round-trips a config file', async () => {
    const b = nodeBackend(testDir('units'));
    const help = await b.run('yt-dlp', ['--help']);
    const schema = parseHelp(help.stdout);
    const count = schema.sections.reduce((n, s) => n + s.options.length, 0);
    expect(count).toBeGreaterThan(200);
    expect(schema.sections.map(s => s.name)).toContain('Post-Processing');
    expect(schema.byFlag.get('-f')?.flag).toBe('--format');
    expect(schema.byFlag.get('--no-playlist')?.type).toBe('flag');
    expect(schema.byFlag.get('--retries')?.type).toBe('number');
    const { expert, extra } = importConfig('# c\n-r 5M\n--no-mtime\n--paths "C:\\a b"\n--unknown 1\n', schema);
    expect(expert).toMatchObject({ '--limit-rate': '5M', '--no-mtime': true });
    expect(extra).toBe('--unknown 1');
    expect(importConfig(exportConfig(expert), schema).expert).toEqual(expert);
    rmSync(testDir('units'), { recursive: true, force: true });
  });

  it('runs yt-dlp for the option list only when the program changed', async () => {
    const files = new Map<string, string>();
    let stamp = 'a', runs = 0;
    setBackend({
      ...nodeBackend(testDir('schema')),
      toolStamp: async () => stamp,
      readState: async name => files.get(name) ?? null,
      writeState: async (name, content) => { files.set(name, content); },
      run: async (_tool, args) => {
        runs++;
        const stdout = args.includes('--help') ? '  General Options:\n    -h, --help    Print this help\n' : '2026.01.01\n';
        return { code: 0, stdout, stderr: '' };
      }
    });
    await new App().schema();
    const again = await new App().schema();
    expect(runs).toBe(2);
    expect(again.version).toBe('2026.01.01');
    stamp = 'b';
    await new App().schema();
    expect(runs).toBe(4);
    rmSync(testDir('schema'), { recursive: true, force: true });
  });
});
