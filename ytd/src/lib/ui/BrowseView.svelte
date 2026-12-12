<script lang="ts">
  // The Browse tab: the browser itself is a second native webview that the backend lays over
  // `area` (browse.rs); this page draws the address bar and the action bar above it.
  import { onDestroy, onMount } from 'svelte';
  import { invoke } from '@tauri-apps/api/core';
  import { addressOf, classifyPage, videoId } from '../engine/page';
  import { presetLabel } from '../i18n';
  import { app, guard, toast, tr, ui } from './store.svelte';

  let area: HTMLDivElement;
  let address = $state('');
  let editing = $state(false);
  let presetId = $state(app.settings.defaultPreset);

  const page = $derived(classifyPage(ui.page.url, ui.page.title));
  const presets = $derived((ui.rev, app.presets));
  const queued = $derived((ui.rev, !!page.videoUrl && app.queue.jobs.some(j =>
    j.status !== 'done' && j.status !== 'canceled' && j.preset.id === presetId && videoId(j.url) === videoId(page.videoUrl))));
  const caption = $derived(tr(
    page.kind === 'video' ? 'br.video' : page.kind === 'videoInPlaylist' ? 'br.videoInPlaylist'
      : page.kind === 'playlist' ? 'br.playlist' : 'br.nothing'));

  $effect(() => { if (!editing) address = ui.page.url; });

  // in physical pixels: the backend places the webview with them (browse.rs)
  function rect() {
    const r = area.getBoundingClientRect();
    const k = devicePixelRatio;
    return { x: Math.round(r.left * k), y: Math.round(r.top * k), width: Math.round(r.width * k), height: Math.round(r.height * k) };
  }
  const place = () => void guard(() => invoke('browse_bounds', rect()));
  const observer = new ResizeObserver(place);

  onMount(() => {
    observer.observe(area);
    addEventListener('resize', place);
    void guard(() => invoke('browse_show', rect()));
  });
  onDestroy(() => {
    observer.disconnect();
    removeEventListener('resize', place);
    void guard(() => invoke('browse_hide'));
  });

  const go = (action: string, url?: string) => guard(() => invoke('browse_go', { action, url }));

  function open() {
    const url = addressOf(address);
    editing = false;
    if (url) void go('open', url);
  }

  function add(first: boolean) {
    const preset = app.preset(presetId);
    const n = app.addUrls([page.videoUrl], preset, first).length;
    toast(n ? tr('toast.addedPreset', { n, preset: presetLabel(preset.name) }) : tr('toast.alreadyQueued'));
  }

  // the playlist opens in the Download tab, as a pasted one: a list to choose from
  function grab() {
    ui.input = page.playlistUrl;
    ui.view = 'download';
  }
</script>

<div class="browse">
  <div class="row">
    <button class="icon" title={tr('br.back')} aria-label={tr('br.back')} onclick={() => go('back')}>←</button>
    <button class="icon" title={tr('br.forward')} aria-label={tr('br.forward')} onclick={() => go('forward')}>→</button>
    <button class="icon" title={tr('br.reload')} aria-label={tr('br.reload')} onclick={() => go('reload')}>⟳</button>
    <button class="icon" title={tr('br.home')} aria-label={tr('br.home')} onclick={() => go('home')}>⌂</button>
    <input class="grow" type="text" placeholder={tr('br.address')} aria-label={tr('br.address')}
      bind:value={address} onfocus={() => (editing = true)} onblur={() => (editing = false)}
      onkeydown={e => { if (e.key === 'Enter') open(); else if (e.key === 'Escape') { editing = false; address = ui.page.url; } }} />
  </div>

  <div class="panel row actions">
    <div class="info">
      <div class="dim small">{ui.toast || caption}</div>
      <div class="ellipsis" title={page.title}><b>{page.title || tr('br.hint')}</b></div>
    </div>
    <select aria-label={tr('preset')} value={presetId} onchange={e => (presetId = e.currentTarget.value)}>
      {#each presets as p (p.id)}<option value={p.id}>{(void ui.lang, presetLabel(p.name))}</option>{/each}
    </select>
    <button class="primary" disabled={!page.videoUrl} title={tr('br.downloadNowTip')} onclick={() => add(true)}>{tr('br.downloadNow')}</button>
    <button disabled={!page.videoUrl || queued} onclick={() => add(false)}>{tr(queued ? 'br.inQueue' : 'br.addToQueue')}</button>
    <button disabled={!page.playlistUrl} title={tr('br.grabTip')} onclick={grab}>{tr('br.grabPlaylist')}</button>
  </div>

  <div class="area" bind:this={area}></div>
</div>

<style>
  .browse { display: flex; flex-direction: column; gap: 8px; height: 100%; }
  .browse > .row, .actions { flex: none; }
  .icon { width: 34px; padding-left: 0; padding-right: 0; }
  .info { flex: 1 1 260px; min-width: 0; }
  .small { font-size: 12px; }
  .actions select { max-width: 200px; }
  /* the browser webview covers this box */
  .area { flex: 1; min-height: 120px; border: 1px solid var(--line); border-radius: 6px; }
</style>
