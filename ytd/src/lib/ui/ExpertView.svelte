<!-- Expert mode: the options applied to every download, or those of one of your presets. -->
<script lang="ts">
  import { previewArgs } from '../engine/args';
  import { backend } from '../engine/backend';
  import { exportConfig, importConfig } from '../engine/config';
  import { joinCommand } from '../engine/shell';
  import type { ExpertOpts } from '../engine/types';
  import { app, copy, guard, toast, ui } from './store.svelte';
  import ExpertForm from './ExpertForm.svelte';

  let scope = $state('');   // '' = every download, else a preset id
  const own = $derived((ui.rev, app.presets.filter(p => !p.builtin)));
  const current = $derived((ui.rev, scope ? app.preset(scope) : null));
  const value = $derived((ui.rev, current ? current.expert : app.settings.globalExpert));
  const extra = $derived((ui.rev, current ? current.extra : app.settings.globalExtra));
  const command = $derived((ui.rev, joinCommand('yt-dlp', previewArgs(
    { url: 'URL', preset: current ?? app.preset(app.settings.defaultPreset), folder: '', template: '', playlist: null }, app.settings))));

  function save(expert: ExpertOpts, text = extra) {
    if (current) app.savePreset({ ...copy(current), expert, extra: text });
    else app.saveSettings({ globalExpert: expert, globalExtra: text });
  }

  async function importFile() {
    const path = await backend().pickFile();
    if (!path) return;
    const content = await backend().readText(path);
    if (content === null) throw new Error(`Cannot read ${path}`);
    const r = importConfig(content, await app.schema());
    save({ ...value, ...r.expert }, [extra, r.extra].filter(Boolean).join(' '));
    toast(`Imported ${Object.keys(r.expert).length} option(s)${r.extra ? '; the rest went to the extra arguments' : ''}`);
  }

  async function exportFile() {
    const path = await backend().pickSaveFile('yt-dlp.conf');
    if (path) await backend().writeText(path, exportConfig(value, extra));
  }

  async function copyCommand() {
    await navigator.clipboard.writeText(command);
    toast('Command copied');
  }
</script>

<div class="view">
  <div class="row">
    <span class="dim">Applies to</span>
    <select bind:value={scope}>
      <option value="">every download</option>
      {#each own as p (p.id)}<option value={p.id}>preset: {p.name}</option>{/each}
    </select>
    <span class="grow dim">One download only: "All yt-dlp options" on the Download screen.</span>
    <button onclick={() => guard(importFile)}>Import config…</button>
    <button onclick={() => guard(exportFile)}>Export config…</button>
  </div>
  <ExpertForm {value} onchange={v => save(v)} />
  <input type="text" placeholder="extra arguments (anything yt-dlp accepts)" value={extra}
    onchange={e => save(value, e.currentTarget.value)} />
  <div class="row">
    <pre class="cmd grow">{command}</pre>
    <button onclick={() => guard(copyCommand)}>Copy</button>
  </div>
</div>
