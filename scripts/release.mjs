// Builds the signed packages and publishes them as the GitHub release that installed apps update from:
// the Windows installer (NSIS) and the Linux .deb, .rpm and .AppImage. Runs on the machine that holds
// the private key (~/.tauri/ytd.key, or YTD_SIGNING_KEY).
//
// On Windows the Linux packages are built in WSL (scripts/build-linux.sh, in a clean checkout of
// HEAD in each distribution's ~/youtube-downloader-build); on Linux they are built on the machine itself. Packages need
// the glibc and WebKitGTK of the system they were built on or newer (built on Ubuntu 26.04 they do not
// start on 24.04), so each Ubuntu release gets its own .deb (Youtube-Downloader_<v>_ubuntu24.04_amd64.deb), and the
// first, oldest distribution also builds the .rpm and .AppImage. latest.json (the updater) names the
// packages of the first distribution, which run on all the newer ones.
//
//   npm run release                          build all, then publish v<version of package.json>
//                                            (release.bat does the same)
//   npm run release -- --dry-run             build all and write latest.json, publish nothing
//   npm run release -- --no-linux            Windows installer only
//   npm run release -- --wsl <name> ...      WSL distributions for the Linux builds, oldest first
//                                            (default Ubuntu-22.04 Ubuntu-24.04 Ubuntu, the last is 26.04)
//   npm run release -- --notes "..."         text shown on the release (default: the version's
//                                            section of CHANGELOG.md)
//   npm run release -- --add <file> ...      also ship a package built elsewhere (signed here)
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, join, resolve } from 'node:path';
import { parseArgs } from 'node:util';

const root = resolve(import.meta.dirname, '..');
const { values: opt } = parseArgs({
  options: {
    'dry-run': { type: 'boolean' },
    'no-linux': { type: 'boolean' },
    wsl: { type: 'string', multiple: true, default: ['Ubuntu-22.04', 'Ubuntu-24.04', 'Ubuntu'] },
    notes: { type: 'string' },
    add: { type: 'string', multiple: true }
  }
});
const win = process.platform === 'win32';
const json = f => JSON.parse(readFileSync(join(root, f), 'utf8'));
const { version } = json('package.json');
const tag = `v${version}`;
const APP = 'Youtube Downloader';
/** GitHub turns the spaces of an asset name into dots, which would break the URLs in latest.json. */
const assetName = n => n.replaceAll(' ', '-');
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
function linuxBuild(args, distro = opt.wsl[0]) {
  if (!win) return run('bash', [script, ...args], { env: { ...process.env, TAURI_SIGNING_PRIVATE_KEY_PASSWORD: password } });
  const quoted = args.map(a => `'${a.replaceAll("'", "'\\''")}'`).join(' ');
  run('wsl', ['-d', distro, '--', 'bash', '-c', `sed 's/\\r$//' '${wslPath(script)}' | bash -s -- ${quoted}`], {
    env: { ...process.env, TAURI_SIGNING_PRIVATE_KEY_PASSWORD: password, WSLENV: [process.env.WSLENV, 'TAURI_SIGNING_PRIVATE_KEY_PASSWORD'].filter(Boolean).join(':') }
  });
}

if (!existsSync(key)) throw new Error(`no signing key at ${key}`);
const cargoVersion = readFileSync(join(root, 'src-tauri', 'Cargo.toml'), 'utf8').match(/^version = "(.+)"/m)?.[1];
if (cargoVersion !== version) throw new Error(`src-tauri/Cargo.toml is ${cargoVersion}, package.json is ${version}`);
/** The "## <version>" section of CHANGELOG.md. */
const changes = readFileSync(join(root, 'CHANGELOG.md'), 'utf8').replaceAll('\r\n', '\n')
  .split(/^## /m).find(s => s.startsWith(`${version} `) || s.startsWith(`${version}\n`))?.replace(/^.*\n/, '').trim();
if (!changes && !opt.notes) throw new Error(`CHANGELOG.md has no "## ${version}" section`);
// a fresh clone: fetch what the build needs
if (!existsSync(join(root, 'node_modules'))) run(win ? 'cmd' : 'npm', win ? ['/c', 'npm', 'ci'] : ['ci']);
if (win && !existsSync(join(root, 'src-tauri', 'binaries', 'yt-dlp.exe'))) run(process.execPath, [join(root, 'scripts', 'fetch-binaries.mjs')]);
const head = read('git', ['rev-parse', 'HEAD']);
if (!opt['dry-run']) {
  // the release must be what is committed and pushed
  if (read('git', ['status', '--porcelain'])) throw new Error('commit the changes first');
  run('git', ['fetch', '--quiet']);
  run('git', ['merge-base', '--is-ancestor', 'HEAD', '@{u}']);
  const tags = read(gh, ['release', 'list', '-R', repo, '--limit', '100', '--json', 'tagName', '-q', '.[].tagName']);
  if (tags.split('\n').includes(tag)) throw new Error(`${tag} is already released: raise the version in package.json`);
} else if (!opt['no-linux'] && read('git', ['status', '--porcelain'])) {
  console.warn('dry run: the Linux packages are built from HEAD, without the uncommitted changes');
}

const bundle = join(root, 'src-tauri', 'target', 'release', 'bundle');
const linuxOut = join(bundle, 'linux');
const linux = !opt['no-linux'];
// find a missing library before the long Windows build, not after it
if (linux) for (const d of win ? opt.wsl : [undefined]) linuxBuild(['--check'], d);

const files = [];
if (win) {
  tauri(['build', '--bundles', 'nsis', '--config', JSON.stringify({ bundle: { createUpdaterArtifacts: true } })]);
  const built = join(bundle, 'nsis', `${APP}_${version}_x64-setup.exe`);
  const named = join(bundle, 'nsis', assetName(basename(built)));
  for (const ext of ['', '.sig']) renameSync(built + ext, named + ext);
  files.push(named);
}
if (linux) {
  rmSync(linuxOut, { recursive: true, force: true });
  mkdirSync(linuxOut, { recursive: true });
  const top = read('git', ['rev-parse', '--show-toplevel']);
  // the first (oldest) distribution builds every format, the others their own .deb
  (win ? opt.wsl : [undefined]).forEach((d, i) => {
    const out = join(linuxOut, String(i));
    const bundles = i === 0 ? 'deb,rpm,appimage' : 'deb';
    linuxBuild(win ? [wslPath(top), head, wslPath(out), wslPath(key), bundles] : [top, head, out, key, bundles], d);
    for (const f of readdirSync(out).sort()) if (!f.endsWith('.sig')) files.push(join(out, f));
  });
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
  // the oldest build of a kind (the first) also runs on the newer systems
  if (!platforms[target]) platforms[target] = { signature: readFileSync(`${file}.sig`, 'utf8').trim(), url: `${repo}/releases/download/${tag}/${name}` };
}
const latest = join(bundle, 'latest.json');
const notes = opt.notes ?? changes;
writeFileSync(latest, JSON.stringify({ version, notes, pub_date: new Date().toISOString(), platforms }, null, 2));
console.log('wrote', latest, 'for', Object.keys(platforms).join(', '));

// the release page: what changed, then which file to download
const system = name => name.endsWith('.exe') ? 'Windows 10 / 11 (installer)'
  : name.endsWith('.AppImage') ? 'Any Linux, portable (AppImage)'
  : name.endsWith('.rpm') ? 'Fedora, openSUSE (rpm)'
  : `Ubuntu ${name.match(/_ubuntu([\d.]+)_/)?.[1] ?? ''} and newer, Debian (deb)`;
const table = files.map(f => basename(f)).map(n => `| ${system(n)} | [${n}](${repo}/releases/download/${tag}/${n}) |`);
const page = join(bundle, 'release-notes.md');
writeFileSync(page, `${notes}\n\n### Downloads\n\n| System | File |\n|---|---|\n${table.join('\n')}\n`);
for (const f of files) console.log('  ', f);

if (opt['dry-run']) console.log('dry run: nothing published');
else run(gh, ['release', 'create', tag, ...files, latest, '-R', repo, '--target', head,
  '--title', `${APP} ${version}`, '--notes-file', page, '--latest']);
