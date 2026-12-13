// Builds src-tauri/adblock/ubo-resources.json: uBlock Origin's scriptlets (json-prune,
// set-constant, trusted-replace-fetch-response, ...) and redirect resources in the
// format of adblock-rust, as Brave's brave-core-crx-packager does. The filter lists
// (EasyList, uBO filters, quick fixes, ...) refer to them by name: `youtube.com##+js(...)`.
//
// The app ships this file and also downloads the newest copy from this repository
// once a day, so run this script and commit the file when uBO publishes new scriptlets.
//
//   node scripts/adblock-resources.mjs [--tag 1.77.4] [--work <folder for the download>]
//
// uBlock Origin is GPL-3.0; the scriptlets stay readable JavaScript in the JSON.
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, extname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const out = join(here, '..', 'src-tauri', 'adblock', 'ubo-resources.json');
const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : undefined; };

async function json(url) {
  const r = await fetch(url, { headers: { 'user-agent': 'ytd-build' } });
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}

const MIME = {
  '.js': 'application/javascript', '.html': 'text/html', '.txt': 'text/plain', '.css': 'text/css',
  '.gif': 'image/gif', '.png': 'image/png', '.jpg': 'image/jpeg', '.mp3': 'audio/mp3', '.mp4': 'video/mp4',
  '.xml': 'text/xml', '.json': 'application/json', '.wav': 'audio/wav'
};

const tag = arg('--tag') ?? (await json('https://api.github.com/repos/gorhill/uBlock/releases/latest')).tag_name;
const work = join(arg('--work') ?? tmpdir(), `ytd-ubo-${tag}`);
rmSync(work, { recursive: true, force: true });
mkdirSync(work, { recursive: true });
try {
  console.log(`uBlock Origin ${tag}`);
  const tgz = join(work, 'ubo.tgz');
  const r = await fetch(`https://codeload.github.com/gorhill/uBlock/tar.gz/refs/tags/${tag}`);
  if (!r.ok) throw new Error(`download ${tag}: ${r.status}`);
  writeFileSync(tgz, Buffer.from(await r.arrayBuffer()));
  execFileSync('tar', ['-xzf', 'ubo.tgz'], { cwd: work });
  const root = readdirSync(work, { withFileTypes: true }).find(d => d.isDirectory()).name;
  const src = join(work, root, 'src');
  // the sources are ES modules without a package.json of their own
  writeFileSync(join(src, 'package.json'), '{"type":"module"}');

  const { builtinScriptlets } = await import(pathToFileURL(join(src, 'js', 'resources', 'scriptlets.js')).href);
  const names = new Set(builtinScriptlets.map(s => s.name));
  const scriptlets = builtinScriptlets
    // isolated-world scriptlets need an extension's content script world: the webview has none
    .filter(s => s.world !== 'ISOLATED')
    .map(s => {
      for (const d of s.dependencies ?? []) if (!names.has(d)) console.warn(`${s.name}: missing dependency ${d}`);
      return {
        name: s.name,
        aliases: s.aliases ?? [],
        kind: { mime: s.name.endsWith('.fn') ? 'fn/javascript' : 'application/javascript' },
        content: Buffer.from(s.fn.toString()).toString('base64'),
        dependencies: s.dependencies ?? [],
        // bit 0: only lists the app trusts may use `trusted-*` scriptlets (all of its lists are)
        ...(s.requiresTrust ? { permission: 1 } : {})
      };
    });

  const { default: redirects } = await import(pathToFileURL(join(src, 'js', 'redirect-resources.js')).href);
  const war = join(src, 'web_accessible_resources');
  const files = [];
  for (const [name, props] of redirects) {
    const file = join(war, name);
    if (!existsSync(file)) { console.warn(`missing ${name}`); continue; }
    const mime = MIME[extname(name)] ?? 'application/octet-stream';
    const raw = readFileSync(file);
    const body = mime.startsWith('text/') || mime === 'application/javascript' ? Buffer.from(raw.toString('utf8').replace(/\r/g, '')) : raw;
    const alias = props.alias === undefined ? [] : [props.alias].flat();
    files.push({ name, aliases: alias, kind: { mime }, content: body.toString('base64') });
  }

  const resources = [...files, ...scriptlets];
  mkdirSync(dirname(out), { recursive: true });
  writeFileSync(out, JSON.stringify({ source: `uBlock Origin ${tag}`, resources }) + '\n');
  console.log(`${scriptlets.length} scriptlets, ${files.length} redirect resources -> ${out}`);
} finally {
  rmSync(work, { recursive: true, force: true });
}
