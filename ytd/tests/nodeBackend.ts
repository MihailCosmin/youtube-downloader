// Backend for the tests: real processes (yt-dlp and ffmpeg from PATH), state in a folder.
import { spawn as nodeSpawn, execFileSync, type ChildProcess } from 'node:child_process';
import { mkdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import type { Backend } from '../src/lib/engine/backend';

export function nodeBackend(dir: string): Backend {
  mkdirSync(dir, { recursive: true });
  const procs = new Map<string, ChildProcess>();
  const read = (p: string) => (existsSync(p) ? readFileSync(p, 'utf8') : null);
  return {
    spawn(id, tool, args, onLine) {
      return new Promise((resolve, reject) => {
        const p = nodeSpawn(tool, args, { windowsHide: true, detached: process.platform !== 'win32' });
        procs.set(id, p);
        for (const [stream, pipe] of [['out', p.stdout], ['err', p.stderr]] as const) {
          let buf = '';
          pipe!.setEncoding('utf8').on('data', (d: string) => {
            const parts = (buf + d).split(/\r\n|\r|\n/);
            buf = parts.pop()!;
            parts.filter(Boolean).forEach(l => onLine(stream, l));
          }).on('end', () => { if (buf) onLine(stream, buf); });
        }
        p.on('error', reject);
        p.on('close', code => { procs.delete(id); resolve(code); });
      });
    },
    async kill(id) {
      const p = procs.get(id);
      if (!p?.pid) return;
      try {
        if (process.platform === 'win32') execFileSync('taskkill', ['/T', '/F', '/PID', String(p.pid)], { stdio: 'ignore' });
        else process.kill(-p.pid, 'SIGTERM');
      } catch { /* already gone */ }
    },
    run(tool, args) {
      return new Promise((resolve, reject) => {
        const p = nodeSpawn(tool, args, { windowsHide: true });
        let stdout = '', stderr = '';
        p.stdout.setEncoding('utf8').on('data', d => { stdout += d; });
        p.stderr.setEncoding('utf8').on('data', d => { stderr += d; });
        p.on('error', reject);
        p.on('close', code => resolve({ code, stdout, stderr }));
      });
    },
    toolStamp: async () => '',
    readState: async name => read(join(dir, name)),
    writeState: async (name, content) => writeFileSync(join(dir, name), content),
    defaultFolder: async () => join(dir, 'downloads'),
    archivePath: async scope => join(dir, `archive-${scope}.txt`),
    readText: async p => read(p),
    writeText: async (p, c) => writeFileSync(p, c),
    openFolder: async () => {}, showFile: async () => {}, openUrl: async () => {},
    pickFolder: async () => null, pickFile: async () => null, pickSaveFile: async () => null,
    readClipboard: async () => '',
    toolInfo: async () => ({ 'yt-dlp': 'yt-dlp', ffmpeg: '', deno: '' })
  };
}
