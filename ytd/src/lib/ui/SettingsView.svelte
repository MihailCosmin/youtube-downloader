<script lang="ts">
  import { backend } from '../engine/backend';
  import type { Settings } from '../engine/types';
  import { dateLocale, LANGUAGES, presetLabel, type LangSetting } from '../i18n';
  import { invoke } from '@tauri-apps/api/core';
  import { app, guard, toast, tr, ui } from './store.svelte';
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
    if (found === '') toast(tr('set.upToDate'));
  }
  const ab = $derived(ui.adblock);
  async function updateLists() {
    const s = await guard(() => invoke<typeof ui.adblock>('adblock_update'));
    if (s) { ui.adblock = s; toast(tr('set.listsUpdated')); }
  }
  async function update() {
    updating = true;
    const text = await guard(() => app.updateYtdlp());
    updating = false;
    if (text !== undefined) { updateText = text; toast(tr('set.ytdlpUpdated')); }
  }
</script>

<div class="view scroll">
  <section class="panel">
    <h3>{tr('set.files')}</h3>
    <div class="row"><span class="label">{tr('set.folder')}</span><input class="grow" type="text" value={s.folder} onchange={e => set({ folder: e.currentTarget.value })} />
      <button onclick={() => guard(chooseFolder)}>{tr('choose')}</button>
      <button onclick={() => guard(() => backend().openFolder(s.folder))}>{tr('open')}</button></div>
    <div class="row"><span class="label">{tr('set.fileName')}</span><input class="grow" type="text" value={s.template} onchange={e => set({ template: e.currentTarget.value })} />
      <button onclick={() => set({ template: '%(title)s [%(id)s].%(ext)s' })}>{tr('reset')}</button></div>
    <div class="row"><span class="label">{tr('set.insert')}</span>{#each FIELDS as f}<button class="small" onclick={() => insert(f)}>{f}</button>{/each}</div>
    <div class="checks">
      <label><input type="checkbox" checked={s.playlistFolder} onchange={e => set({ playlistFolder: e.currentTarget.checked })} />{tr('set.playlistFolder')}</label>
      <label><input type="checkbox" checked={s.numberPrefix} onchange={e => set({ numberPrefix: e.currentTarget.checked })} />{tr('set.numberPrefix')}</label>
      <label><input type="checkbox" checked={s.useArchive} onchange={e => set({ useArchive: e.currentTarget.checked })} />{tr('set.archive')}</label>
    </div>
  </section>

  <section class="panel">
    <h3>{tr('set.downloading')}</h3>
    <div class="fields">
      <label>{tr('set.parallel')}<input type="number" min="1" max="10" value={s.concurrency} onchange={e => set({ concurrency: Math.min(10, Math.max(1, Number(e.currentTarget.value) || 1)) })} /></label>
      <label>{tr('set.rate')}<input type="text" value={s.rateLimit} onchange={e => set({ rateLimit: e.currentTarget.value.trim() })} /></label>
      <label>{tr('set.proxy')}<input type="text" placeholder="socks5://host:port" value={s.proxy} onchange={e => set({ proxy: e.currentTarget.value.trim() })} /></label>
      <label>{tr('set.cookiesBrowser')}
        <select value={s.cookiesBrowser} onchange={e => set({ cookiesBrowser: e.currentTarget.value })}>
          <option value="">{tr('none')}</option>
          {#each ['firefox', 'chrome', 'edge', 'brave', 'chromium', 'opera', 'vivaldi'] as b}<option value={b}>{b}</option>{/each}
        </select>
      </label>
      <label>{tr('set.defaultPreset')}
        <select value={s.defaultPreset} onchange={e => set({ defaultPreset: e.currentTarget.value })}>
          {#each presets as p (p.id)}<option value={p.id}>{(void ui.lang, presetLabel(p.name))}</option>{/each}
        </select>
      </label>
    </div>
    <div class="row"><span class="label">{tr('set.cookiesFile')}</span><input class="grow" type="text" value={s.cookiesFile} onchange={e => set({ cookiesFile: e.currentTarget.value })} />
      <button onclick={() => guard(() => chooseFile('cookiesFile'))}>{tr('choose')}</button></div>
  </section>

  <section class="panel">
    <h3>{tr('set.app')}</h3>
    <div class="fields">
      <label>{tr('set.language')}
        <select value={s.language} onchange={e => set({ language: e.currentTarget.value as LangSetting })}>
          <option value="system">{tr('set.system')}</option>
          {#each LANGUAGES as [code, name]}<option value={code}>{name}</option>{/each}
        </select>
      </label>
      <label>{tr('set.theme')}
        <select value={s.theme} onchange={e => set({ theme: e.currentTarget.value as Settings['theme'] })}>
          <option value="dark">{tr('set.dark')}</option><option value="light">{tr('set.light')}</option><option value="system">{tr('set.systemTheme')}</option>
        </select>
      </label>
      <label>{tr('set.hotkey')}<input type="text" value={s.hotkey} onchange={e => set({ hotkey: e.currentTarget.value })} /></label>
    </div>
    <div class="checks">
      <label><input type="checkbox" checked={s.clipboardWatch} onchange={e => set({ clipboardWatch: e.currentTarget.checked })} />{tr('set.clipboard')}</label>
      <label><input type="checkbox" checked={s.closeToTray} onchange={e => set({ closeToTray: e.currentTarget.checked })} />{tr('set.tray')}</label>
      <label><input type="checkbox" checked={s.checkUpdates} onchange={e => set({ checkUpdates: e.currentTarget.checked })} />{tr('set.checkUpdates')}</label>
    </div>
    <div class="row"><span class="label">{tr('set.version')}</span><span>{version}</span>
      {#if ui.update}
        <button class="primary" disabled={!!ui.updating} onclick={() => guard(installUpdate)}>{ui.updating || tr('set.installVersion', { version: ui.update })}</button>
      {:else}
        <button disabled={checking} onclick={checkApp}>{tr(checking ? 'checking' : 'set.check')}</button>
      {/if}</div>
  </section>

  <section class="panel">
    <h3>{tr('nav.browse')}</h3>
    <div class="checks"><label><input type="checkbox" checked={s.adblock} onchange={e => set({ adblock: e.currentTarget.checked })} />{tr('set.adblock')}</label></div>
    <div class="row"><span class="label">{tr('set.lists')}</span>
      <span class="grow dim">
        {#if ab?.updating}{tr('set.listsUpdating')}
        {:else if ab?.ready}{tr('set.listsInfo', { rules: ab.rules.toLocaleString(dateLocale()), lists: ab.lists, date: new Date(ab.updated * 1000).toLocaleString(dateLocale()) })}
        {:else}{tr('set.listsNone')}{/if}
      </span>
      <button disabled={!!ab?.updating} onclick={updateLists}>{tr('set.updateLists')}</button></div>
    {#if ab?.failed.length}<div class="dim small">{tr('set.listsFailed', { names: ab.failed.join(', ') })}</div>{/if}
    {#if ab?.error && !ab.updating}<div class="bad small">{ab.error}</div>{/if}
  </section>

  <section class="panel">
    <h3>{tr('set.engine')}</h3>
    {#each ENGINE as [key, tool]}
      <div class="row"><span class="label">{tool}</span>
        <input class="grow" type="text" placeholder={tools[tool] || tr('set.notFound')} value={s[key]} onchange={e => set({ [key]: e.currentTarget.value })} />
        <button onclick={() => guard(() => chooseFile(key))}>{tr('choose')}</button></div>
    {/each}
    <div class="checks"><label><input type="checkbox" checked={s.jsSolver} onchange={e => set({ jsSolver: e.currentTarget.checked })} />{tr('set.jsSolver')}</label></div>
    <div class="row"><span class="label">{tr('set.updates')}</span>
      <select value={s.channel} onchange={e => set({ channel: e.currentTarget.value as Settings['channel'] })}>
        <option value="stable">stable</option><option value="nightly">nightly</option><option value="master">master</option>
      </select>
      <button disabled={updating} onclick={update}>{tr(updating ? 'set.updating' : 'set.updateYtdlp')}</button></div>
    {#if updateText}<pre class="cmd">{updateText}</pre>{/if}
  </section>
</div>

<style>
  section { display: flex; flex-direction: column; gap: 10px; flex: none; }
  h3 { margin: 0; font-size: 14px; }
  .label { width: 90px; color: var(--dim); font-size: 12px; }
  .small { font-size: 12px; }
</style>
