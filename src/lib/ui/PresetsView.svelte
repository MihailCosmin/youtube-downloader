<script lang="ts">
  // Tauri's confirm is asynchronous: window.confirm must not be used
  import { confirm } from '@tauri-apps/plugin-dialog';
  import { newPreset } from '../engine/presets';
  import type { Preset } from '../engine/types';
  import { presetLabel } from '../i18n';
  import { app, copy, toast, tr, ui } from './store.svelte';
  import OptionsPanel from './OptionsPanel.svelte';

  const presets = $derived((ui.rev, app.presets));
  const def = $derived((ui.rev, app.settings.defaultPreset));
  const first = app.preset(app.settings.defaultPreset);
  let preset = $state<Preset>(copy(first));
  let name = $state(presetLabel(first.name));

  function select(p: Preset) { preset = copy(p); name = presetLabel(p.name); }
  function create() { select(newPreset({ id: '', name: tr('p.myPreset') })); }
  function save() {
    let wanted = name.trim() || tr('p.myPreset');
    if (preset.builtin && wanted === presetLabel(preset.name)) wanted = tr('dl.mine', { name: wanted });
    select(app.savePreset(copy(preset), wanted));
    toast(tr('p.saved', { name: wanted }));
  }
  async function remove() {
    if (!(await confirm(tr('p.confirmDelete', { name: preset.name }), { okLabel: tr('ok'), cancelLabel: tr('cancel') }))) return;
    app.deletePreset(preset.id);
    select(app.preset(app.settings.defaultPreset));
  }
</script>

<div class="split">
  <div class="list scroll">
    {#each presets as p (p.id)}
      <button class:on={p.id === preset.id} onclick={() => select(p)}>{p.id === def ? '★ ' : ''}{(void ui.lang, presetLabel(p.name))}</button>
    {/each}
    <button onclick={create}>{tr('p.new')}</button>
  </div>
  <div class="grow scroll editor">
    <div class="row">
      <input class="grow" type="text" aria-label={tr('presetName')} bind:value={name} />
      <button class="primary" onclick={save}>{tr(preset.builtin ? 'p.saveCopy' : 'save')}</button>
      <button disabled={!preset.id || preset.id === def} onclick={() => app.saveSettings({ defaultPreset: preset.id })}>{tr('p.makeDefault')}</button>
      <button disabled={preset.builtin || !preset.id} onclick={remove}>{tr('delete')}</button>
    </div>
    <div class="panel"><OptionsPanel {preset} /></div>
    <p class="dim">{tr('p.note')}</p>
  </div>
</div>

<style>
  .split { display: flex; gap: 12px; height: 100%; }
  .list { display: flex; flex-direction: column; gap: 4px; width: 250px; flex: none; }
  .list button { text-align: left; white-space: normal; flex: none; }
  .editor { display: flex; flex-direction: column; gap: 12px; }
  .editor > * { flex: none; }
</style>
