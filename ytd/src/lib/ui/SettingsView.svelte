<script lang="ts">
  import { backend } from '../engine/backend';
  import type { Settings } from '../engine/types';
  import { app, guard, toast, ui } from './store.svelte';
  import { applySettings } from './integration';
  import { appVersion, checkForUpdate, installUpdate } from './updater';

  const s = $derived((ui.rev, { ...app.settings }));
  const tools = $derived((ui.rev, app.tools));
  const presets = $derived((ui.rev, app.presets));
  let updating = $state(false);
  let updateText = $state('');
  let version = $state('');
  let checking = $state(false);
  void appVersion().then(v => (version = v));

  const FIELDS = ['title', 'id', 'uploader', 'upload_date', 'playlist_title', 'resolution', 'duration', 'channel'];
  const ENGINE = [['ytdlpPath', 'yt-dlp'], ['ffmpegPath', 'ffmpeg'], ['denoPath', 'deno']] as const;

  function set(patch: Partial<Settings>) { app.saveSettings(patch); applySettings(); }

  async function chooseFolder() {
    const p = await backend().pickFolder();
    if (p) set({ folder: p });
  }
  async function chooseFile(key: 'ytdlpPath' | 'ffmpegPath' | 'denoPath' | 'cookiesFile') {
    const p = await backend().pickFile();
    if (p) set({ [key]: p });
  }
  function insert(field: string) {
    const t = app.settings.template;
    const tag = `%(${field})s`;
    set({ template: t.endsWith('.%(ext)s') ? `${t.slice(0, -'.%(ext)s'.length)} ${tag}.%(ext)s` : t + tag });
  }
  async function checkApp() {
    checking = true;
    const found = await guard(checkForUpdate);
    checking = false;
    ui.updateLater = false;
    if (found === '') toast('YT Downloader is up to date');
  }
  async function update() {
    updating = true;
    const text = await guard(() => app.updateYtdlp());
    updating = false;
    if (text !== undefined) { updateText = text; toast('yt-dlp update finished'); }
  }
</script>

<div class="view scroll">
  <section class="panel">
    <h3>Files</h3>
    <div class="row"><span class="label">Folder</span><input class="grow" type="text" value={s.folder} onchange={e => set({ folder: e.currentTarget.value })} />
      <button onclick={() => guard(chooseFolder)}>Choose…</button>
      <button onclick={() => guard(() => backend().openFolder(s.folder))}>Open</button></div>
    <div class="row"><span class="label">File name</span><input class="grow" type="text" value={s.template} onchange={e => set({ template: e.currentTarget.value })} />
      <button onclick={() => set({ template: '%(title)s [%(id)s].%(ext)s' })}>Reset</button></div>
    <div class="row"><span class="label">Insert</span>{#each FIELDS as f}<button class="small" onclick={() => insert(f)}>{f}</button>{/each}</div>
    <div class="checks">
      <label><input type="checkbox" checked={s.playlistFolder} onchange={e => set({ playlistFolder: e.currentTarget.checked })} />A folder per playlist</label>
      <label><input type="checkbox" checked={s.numberPrefix} onchange={e => set({ numberPrefix: e.currentTarget.checked })} />Number playlist files</label>
      <label><input type="checkbox" checked={s.useArchive} onchange={e => set({ useArchive: e.currentTarget.checked })} />Keep an archive and never download a video twice</label>
    </div>
  </section>

  <section class="panel">
    <h3>Downloading</h3>
    <div class="fields">
      <label>Parallel downloads<input type="number" min="1" max="10" value={s.concurrency} onchange={e => set({ concurrency: Math.min(10, Math.max(1, Number(e.currentTarget.value) || 1)) })} /></label>
      <label>Speed limit (e.g. 5M)<input type="text" value={s.rateLimit} onchange={e => set({ rateLimit: e.currentTarget.value.trim() })} /></label>
      <label>Proxy<input type="text" placeholder="socks5://host:port" value={s.proxy} onchange={e => set({ proxy: e.currentTarget.value.trim() })} /></label>
      <label>Cookies from browser
        <select value={s.cookiesBrowser} onchange={e => set({ cookiesBrowser: e.currentTarget.value })}>
          <option value="">none</option>
          {#each ['firefox', 'chrome', 'edge', 'brave', 'chromium', 'opera', 'vivaldi'] as b}<option value={b}>{b}</option>{/each}
        </select>
      </label>
      <label>Default preset
        <select value={s.defaultPreset} onchange={e => set({ defaultPreset: e.currentTarget.value })}>
          {#each presets as p (p.id)}<option value={p.id}>{p.name}</option>{/each}
        </select>
      </label>
    </div>
    <div class="row"><span class="label">Cookies file</span><input class="grow" type="text" value={s.cookiesFile} onchange={e => set({ cookiesFile: e.currentTarget.value })} />
      <button onclick={() => guard(() => chooseFile('cookiesFile'))}>Choose…</button></div>
  </section>

  <section class="panel">
    <h3>App</h3>
    <div class="fields">
      <label>Theme
        <select value={s.theme} onchange={e => set({ theme: e.currentTarget.value as Settings['theme'] })}>
          <option value="dark">dark</option><option value="light">light</option><option value="system">system</option>
        </select>
      </label>
      <label>Hotkey: download the copied link<input type="text" value={s.hotkey} onchange={e => set({ hotkey: e.currentTarget.value })} /></label>
    </div>
    <div class="checks">
      <label><input type="checkbox" checked={s.clipboardWatch} onchange={e => set({ clipboardWatch: e.currentTarget.checked })} />Offer to download copied links</label>
      <label><input type="checkbox" checked={s.closeToTray} onchange={e => set({ closeToTray: e.currentTarget.checked })} />Closing the window keeps the app in the tray</label>
      <label><input type="checkbox" checked={s.checkUpdates} onchange={e => set({ checkUpdates: e.currentTarget.checked })} />Look for a new version of the app</label>
    </div>
    <div class="row"><span class="label">Version</span><span>{version}</span>
      {#if ui.update}
        <button class="primary" disabled={!!ui.updating} onclick={() => guard(installUpdate)}>{ui.updating || `Install ${ui.update} and restart`}</button>
      {:else}
        <button disabled={checking} onclick={checkApp}>{checking ? 'Checking…' : 'Check for updates'}</button>
      {/if}</div>
  </section>

  <section class="panel">
    <h3>Engine</h3>
    {#each ENGINE as [key, tool]}
      <div class="row"><span class="label">{tool}</span>
        <input class="grow" type="text" placeholder={tools[tool] || 'not found'} value={s[key]} onchange={e => set({ [key]: e.currentTarget.value })} />
        <button onclick={() => guard(() => chooseFile(key))}>Choose…</button></div>
    {/each}
    <div class="checks"><label><input type="checkbox" checked={s.jsSolver} onchange={e => set({ jsSolver: e.currentTarget.checked })} />Solve YouTube's JavaScript challenges (deno, solver from GitHub)</label></div>
    <div class="row"><span class="label">Updates</span>
      <select value={s.channel} onchange={e => set({ channel: e.currentTarget.value as Settings['channel'] })}>
        <option value="stable">stable</option><option value="nightly">nightly</option><option value="master">master</option>
      </select>
      <button disabled={updating} onclick={update}>{updating ? 'Updating…' : 'Update yt-dlp'}</button></div>
    {#if updateText}<pre class="cmd">{updateText}</pre>{/if}
  </section>
</div>

<style>
  section { display: flex; flex-direction: column; gap: 10px; flex: none; }
  h3 { margin: 0; font-size: 14px; }
  .label { width: 90px; color: var(--dim); font-size: 12px; }
</style>
