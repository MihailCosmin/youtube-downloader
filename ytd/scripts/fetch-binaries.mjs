// Downloads yt-dlp, deno and (Windows) ffmpeg into src-tauri/binaries, to be bundled with the app.
// On Linux ffmpeg comes from the system (the .deb depends on it).
// Archives are kept in $YTD_DOWNLOADS (default: <repo>/ytd/node_modules/.cache/binaries).
import { execFileSync } from 'node:child_process';
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const root = resolve(import.meta.dirname, '..');
const out = join(root, 'src-tauri', 'binaries');
const cache = process.env.YTD_DOWNLOADS ?? join(root, 'node_modules', '.cache', 'binaries');
const win = process.platform === 'win32';
const arm = process.arch === 'arm64';
mkdirSync(out, { recursive: true });
mkdirSync(cache, { recursive: true });

async function get(url, name) {
  const file = join(cache, name);
  if (!existsSync(file)) {
    console.log('downloading', url);
    const r = await fetch(url);
    if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
    writeFileSync(file, Buffer.from(await r.arrayBuffer()));
  }
  return file;
}

function unzip(file) {
  const dir = mkdtempSync(join(cache, 'x-'));
  // Windows ships bsdtar, which reads zip files; Linux has unzip
  if (win) execFileSync(join(process.env.SystemRoot, 'System32', 'tar.exe'), ['-xf', file, '-C', dir]);
  else execFileSync('unzip', ['-q', file, '-d', dir]);
  return dir;
}

const GH = 'https://github.com';
const ytdlp = win ? 'yt-dlp.exe' : arm ? 'yt-dlp_linux_aarch64' : 'yt-dlp_linux';
const ytdlpOut = join(out, win ? 'yt-dlp.exe' : 'yt-dlp');
copyFileSync(await get(`${GH}/yt-dlp/yt-dlp/releases/latest/download/${ytdlp}`, ytdlp), ytdlpOut);

const target = win ? 'x86_64-pc-windows-msvc' : arm ? 'aarch64-unknown-linux-gnu' : 'x86_64-unknown-linux-gnu';
const deno = unzip(await get(`${GH}/denoland/deno/releases/latest/download/deno-${target}.zip`, `deno-${target}.zip`));
const denoOut = join(out, win ? 'deno.exe' : 'deno');
copyFileSync(join(deno, win ? 'deno.exe' : 'deno'), denoOut);
rmSync(deno, { recursive: true, force: true });

if (win) {
  const name = 'ffmpeg-master-latest-win64-gpl-shared';
  const dir = unzip(await get(`${GH}/yt-dlp/FFmpeg-Builds/releases/latest/download/${name}.zip`, `${name}.zip`));
  const bin = join(dir, name, 'bin');
  for (const f of readdirSync(bin)) if (f !== 'ffplay.exe') copyFileSync(join(bin, f), join(out, f));
  rmSync(dir, { recursive: true, force: true });
} else {
  chmodSync(ytdlpOut, 0o755);
  chmodSync(denoOut, 0o755);
}
console.log('binaries ready in', out);
