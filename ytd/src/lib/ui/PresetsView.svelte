<script lang="ts">
  // Tauri's confirm is asynchronous: window.confirm must not be used
  import { confirm } from '@tauri-apps/plugin-dialog';
  import { newPreset } from '../engine/presets';
  import type { Preset } from '../engine/types';
  import { app, copy, toast, ui } from './store.svelte';
  import OptionsPanel from './OptionsPanel.svelte';

  const presets = $derived((ui.rev, app.presets));
  const def = $derived((ui.rev, app.settings.defaultPreset));
  const first = app.preset(app.settings.defaultPreset);
  let preset = $state<Preset>(copy(first));
  let name = $state(first.name);

  function select(p: Preset) { preset = copy(p); name = p.name; }
  function create() { select(newPreset({ id: '', name: 'My preset' })); }
  function save() {
    let wanted = name.trim() || 'My preset';
    if (preset.builtin && wanted === preset.name) wanted += ' (mine)';
    select(app.savePreset(copy(preset), wanted));
    toast(`Saved "${wanted}"`);
  }
  async function remove() {
    if (!(await confirm(`Delete the preset "${preset.name}"?`))) return;
    app.deletePreset(preset.id);
    select(app.preset(app.settings.defaultPreset));
  }
</script>

<div class="split">
  <div class="list scroll">
    {#each presets as p (p.id)}
      <button class:on={p.id === preset.id} onclick={() => select(p)}>{p.id === def ? '★ ' : ''}{p.name}</button>
    {/each}
    <button onclick={create}>+ New preset</button>
  </div>
  <div class="grow scroll editor">
    <div class="row">
      <input class="grow" type="text" aria-label="Preset name" bind:value={name} />
      <button class="primary" onclick={save}>{preset.builtin ? 'Save a copy' : 'Save'}</button>
      <button disabled={!preset.id || preset.id === def} onclick={() => app.saveSettings({ defaultPreset: preset.id })}>Make default</button>
      <button disabled={preset.builtin || !preset.id} onclick={remove}>Delete</button>
    </div>
    <div class="panel"><OptionsPanel {preset} /></div>
    <p class="dim">The default preset is used for the hotkey, the clipboard banner, the tray and links from the browser.</p>
  </div>
</div>

<style>
  .split { display: flex; gap: 12px; height: 100%; }
  .list { display: flex; flex-direction: column; gap: 4px; width: 250px; flex: none; }
  .list button { text-align: left; white-space: normal; flex: none; }
  .editor { display: flex; flex-direction: column; gap: 12px; }
  .editor > * { flex: none; }
</style>
