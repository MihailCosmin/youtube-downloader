// Builds the signed packages and publishes them as the GitHub release that installed apps update from:
// the Windows installer (NSIS) and the Linux .deb, .rpm and .AppImage. Runs on the machine that holds
// the private key (~/.tauri/ytd.key, or YTD_SIGNING_KEY).
//
// On Windows the Linux packages are built in WSL (scripts/build-linux.sh, in a clean checkout of
// HEAD in the distribution's ~/ytd-build); on Linux they are built on the machine itself.
//
//   npm run release                          build all, then publish ytd-v<version of package.json>
//   npm run release -- --dry-run             build all and write latest.json, publish nothing
//   npm run release -- --no-linux            Windows installer only
//   npm run release -- --wsl <name>          WSL distribution for the Linux build (default Ubuntu)
//   npm run release -- --notes "..."         text shown on the release
//   npm run release -- --add <file> ...      also ship a package built elsewhere (signed here)
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, join, resolve } from 'node:path';
import { parseArgs } from 'node:util';

const root = resolve(import.meta.dirname, '..');
const { values: opt } = parseArgs({
  options: {
    'dry-run': { type: 'boolean' },
    'no-linux': { type: 'boolean' },
    wsl: { type: 'string', default: 'Ubuntu' },
    notes: { type: 'string' },
    add: { type: 'string', multiple: true }
  }
});
const win = process.platform === 'win32';
const json = f => JSON.parse(readFileSync(join(root, f), 'utf8'));
const { version } = json('package.json');
const tag = `ytd-v${version}`;
const repo = json('src-tauri/tauri.conf.json').plugins.updater.endpoints[0].split('/releases/')[0];
const key = resolve(process.env.YTD_SIGNING_KEY ?? join(homedir(), '.tauri', 'ytd.key'));
const password = process.env.TAURI_SIGNING_PRIVATE_KEY_PASSWORD ?? '';
const env = { ...process.env, TAURI_SIGNING_PRIVATE_KEY: key, TAURI_SIGNING_PRIVATE_KEY_PASSWORD: password };
const read = (cmd, args) => execFileSync(cmd, args, { cwd: root, encoding: 'utf8' }).trim();
const run = (cmd, args, extra = {}) => execFileSync(cmd, args, { cwd: root, stdio: 'inherit', ...extra });
const tauri = (args, withEnv = env) => run(process.execPath, [join(root, 'node_modules', '@tauri-apps', 'cli', 'tauri.js'), ...args], { env: withEnv });
// `signer sign` refuses -f while the variable that `build` reads is set
const signEnv = { ...env };
delete signEnv.TAURI_SIGNING_PRIVATE_KEY;
// gh is often installed but not on PATH on Windows
const gh = win && !hasCommand('gh') && existsSync('C:\\Program Files\\GitHub CLI\\gh.exe') ? 'C:\\Program Files\\GitHub CLI\\gh.exe' : 'gh';

function hasCommand(name) {
  try {
    execFileSync(win ? 'where' : 'which', [name], { stdio: 'ignore' });
    return true;
  } catch {
    return false;
  }
}

/** C:\a\b -> /mnt/c/a/b */
const wslPath = p => p.replace(/^([A-Za-z]):/, (_, d) => `/mnt/${d.toLowerCase()}`).replaceAll('\\', '/');
const script = join(root, 'scripts', 'build-linux.sh');
/** Runs build-linux.sh in WSL (without the CR a Windows checkout may add) or on this Linux machine. */
function linuxBuild(args) {
  if (!win) return run('bash', [script, ...args], { env: { ...process.env, TAURI_SIGNING_PRIVATE_KEY_PASSWORD: password } });
  const quoted = args.map(a => `'${a.replaceAll("'", "'\\''")}'`).join(' ');
  run('wsl', ['-d', opt.wsl, '--', 'bash', '-c', `sed 's/\\r$//' '${wslPath(script)}' | bash -s -- ${quoted}`], {
    env: { ...process.env, TAURI_SIGNING_PRIVATE_KEY_PASSWORD: password, WSLENV: [process.env.WSLENV, 'TAURI_SIGNING_PRIVATE_KEY_PASSWORD'].filter(Boolean).join(':') }
  });
}

if (!existsSync(key)) throw new Error(`no signing key at ${key}`);
const head = read('git', ['rev-parse', 'HEAD']);
if (!opt['dry-run']) {
  // the release must be what is committed and pushed
  if (read('git', ['status', '--porcelain', '--', '.'])) throw new Error('commit the changes under ytd/ first');
  run('git', ['fetch', '--quiet']);
  run('git', ['merge-base', '--is-ancestor', 'HEAD', '@{u}']);
  const tags = read(gh, ['release', 'list', '-R', repo, '--limit', '100', '--json', 'tagName', '-q', '.[].tagName']);
  if (tags.split('\n').includes(tag)) throw new Error(`${tag} is already released: raise the version in package.json`);
} else if (!opt['no-linux'] && read('git', ['status', '--porcelain', '--', '.'])) {
  console.warn('dry run: the Linux packages are built from HEAD, without the uncommitted changes');
}

const bundle = join(root, 'src-tauri', 'target', 'release', 'bundle');
const linuxOut = join(bundle, 'linux');
const linux = !opt['no-linux'];
// find a missing library before the long Windows build, not after it
if (linux) linuxBuild(['--check']);

const files = [];
if (win) {
  tauri(['build', '--bundles', 'nsis', '--config', JSON.stringify({ bundle: { createUpdaterArtifacts: true } })]);
  files.push(join(bundle, 'nsis', `ytd_${version}_x64-setup.exe`));
}
if (linux) {
  rmSync(linuxOut, { recursive: true, force: true });
  mkdirSync(linuxOut, { recursive: true });
  const top = read('git', ['rev-parse', '--show-toplevel']);
  linuxBuild(win ? [wslPath(top), head, wslPath(linuxOut), wslPath(key)] : [top, head, linuxOut, key]);
  for (const f of readdirSync(linuxOut)) if (!f.endsWith('.sig')) files.push(join(linuxOut, f));
}

const platforms = {};
for (const file of [...files, ...(opt.add ?? []).map(f => resolve(f))]) {
  const name = basename(file);
  if (!name.includes(version)) throw new Error(`${name} is not version ${version}`);
  if (!files.includes(file)) {
    tauri(['signer', 'sign', '-f', key, '--app-version', version, '--password', password, file], signEnv);
    files.push(file);
  }
  const arch = /aarch64|arm64/.test(name) ? 'aarch64' : 'x86_64';
  const target = name.endsWith('.exe') ? `windows-${arch}`
    : name.endsWith('.deb') ? `linux-${arch}-deb`
    : name.endsWith('.rpm') ? `linux-${arch}-rpm`
    : `linux-${arch}`;
  platforms[target] = { signature: readFileSync(`${file}.sig`, 'utf8').trim(), url: `${repo}/releases/download/${tag}/${name}` };
}
const latest = join(bundle, 'latest.json');
const notes = opt.notes ?? `YT Downloader ${version}`;
writeFileSync(latest, JSON.stringify({ version, notes, pub_date: new Date().toISOString(), platforms }, null, 2));
console.log('wrote', latest, 'for', Object.keys(platforms).join(', '));
for (const f of files) console.log('  ', f);

if (opt['dry-run']) console.log('dry run: nothing published');
else run(gh, ['release', 'create', tag, ...files, latest, '-R', repo, '--target', head,
  '--title', `ytd ${version}`, '--notes', notes, '--latest']);
