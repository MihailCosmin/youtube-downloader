// Builds the signed installer and publishes it as the GitHub release that installed apps update from.
// Runs on the machine that holds the private key (~/.tauri/ytd.key, or YTD_SIGNING_KEY).
//
//   npm run release                          build, then publish ytd-v<version of package.json>
//   npm run release -- --dry-run             build and write latest.json, publish nothing
//   npm run release -- --notes "..."         text shown on the release
//   npm run release -- --add <file> ...      also ship a Linux .AppImage or .deb built elsewhere
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, join, resolve } from 'node:path';
import { parseArgs } from 'node:util';

const root = resolve(import.meta.dirname, '..');
const { values: opt } = parseArgs({
  options: { 'dry-run': { type: 'boolean' }, notes: { type: 'string' }, add: { type: 'string', multiple: true } }
});
const json = f => JSON.parse(readFileSync(join(root, f), 'utf8'));
const { version } = json('package.json');
const tag = `ytd-v${version}`;
const repo = json('src-tauri/tauri.conf.json').plugins.updater.endpoints[0].split('/releases/')[0];
const key = process.env.YTD_SIGNING_KEY ?? join(homedir(), '.tauri', 'ytd.key');
const env = { ...process.env, TAURI_SIGNING_PRIVATE_KEY: key, TAURI_SIGNING_PRIVATE_KEY_PASSWORD: process.env.TAURI_SIGNING_PRIVATE_KEY_PASSWORD ?? '' };
const read = (cmd, args) => execFileSync(cmd, args, { cwd: root, encoding: 'utf8' }).trim();
const run = (cmd, args, extra = {}) => execFileSync(cmd, args, { cwd: root, stdio: 'inherit', ...extra });
const tauri = (args, withEnv = env) => run(process.execPath, [join(root, 'node_modules', '@tauri-apps', 'cli', 'tauri.js'), ...args], { env: withEnv });
// `signer sign` refuses -f while the variable that `build` reads is set
const signEnv = { ...env };
delete signEnv.TAURI_SIGNING_PRIVATE_KEY;

if (!existsSync(key)) throw new Error(`no signing key at ${key}`);
if (!opt['dry-run']) {
  // the release must be what is committed and pushed
  if (read('git', ['status', '--porcelain', '--', '.'])) throw new Error('commit the changes under ytd/ first');
  run('git', ['fetch', '--quiet']);
  run('git', ['merge-base', '--is-ancestor', 'HEAD', '@{u}']);
  const tags = read('gh', ['release', 'list', '-R', repo, '--limit', '100', '--json', 'tagName', '-q', '.[].tagName']);
  if (tags.split('\n').includes(tag)) throw new Error(`${tag} is already released: raise the version in package.json`);
}

tauri(['build', '--config', JSON.stringify({ bundle: { createUpdaterArtifacts: true } })]);

const bundle = join(root, 'src-tauri', 'target', 'release', 'bundle');
const installer = process.platform === 'win32'
  ? join(bundle, 'nsis', `ytd_${version}_x64-setup.exe`)
  : join(bundle, 'appimage', `ytd_${version}_${process.arch === 'arm64' ? 'aarch64' : 'amd64'}.AppImage`);

const platforms = {};
const files = [];
for (const file of [installer, ...(opt.add ?? []).map(f => resolve(f))]) {
  const name = basename(file);
  if (!name.includes(`_${version}_`)) throw new Error(`${name} is not version ${version}`);
  if (file !== installer) tauri(['signer', 'sign', '-f', key, '--app-version', version, '--password', env.TAURI_SIGNING_PRIVATE_KEY_PASSWORD, file], signEnv);
  const arch = /aarch64|arm64/.test(name) ? 'aarch64' : 'x86_64';
  const target = name.endsWith('.exe') ? `windows-${arch}` : name.endsWith('.deb') ? `linux-${arch}-deb` : `linux-${arch}`;
  platforms[target] = { signature: readFileSync(`${file}.sig`, 'utf8').trim(), url: `${repo}/releases/download/${tag}/${name}` };
  files.push(file);
}
const latest = join(bundle, 'latest.json');
const notes = opt.notes ?? `YT Downloader ${version}`;
writeFileSync(latest, JSON.stringify({ version, notes, pub_date: new Date().toISOString(), platforms }, null, 2));
console.log('wrote', latest, 'for', Object.keys(platforms).join(', '));

if (opt['dry-run']) console.log('dry run: nothing published');
else run('gh', ['release', 'create', tag, ...files, latest, '-R', repo, '--target', read('git', ['rev-parse', 'HEAD']),
  '--title', `ytd ${version}`, '--notes', notes, '--latest']);
