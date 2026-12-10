<script lang="ts">
  import { previewArgs } from '../engine/args';
  import { backend } from '../engine/backend';
  import { extractUrls } from '../engine/probe';
  import { formatBytes, formatDuration } from '../engine/progress';
  import { joinCommand } from '../engine/shell';
  import type { Preset, ProbeResult } from '../engine/types';
  import { app, copy, guard, toast, ui } from './store.svelte';
  import { downloadUrls } from './integration';
  import OptionsPanel from './OptionsPanel.svelte';
  import PlaylistTable from './PlaylistTable.svelte';

  let preset = $state<Preset>(copy(app.preset(app.settings.defaultPreset)));
  let result = $state.raw<ProbeResult | null>(null);
  let busy = $state(false);
  let error = $state('');
  let showFormats = $state(false);
  let picked = $state<string[]>([]);
  let selected = $state.raw(new Set<number>());
  let probed = '';
  let serial = 0;

  const urls = $derived(extractUrls(ui.input));
  const presets = $derived((ui.rev, app.presets));
  const command = $derived((ui.rev, joinCommand('yt-dlp', previewArgs(
    { url: urls[0] ?? 'URL', preset, folder: '', template: '', playlist: null }, app.settings))));

  // one link: look it up as soon as it is there
  $effect(() => {
    const one = urls.length === 1 ? urls[0] : '';
    if (one === probed) return;
    const timer = setTimeout(() => void look(one), 500);
    return () => clearTimeout(timer);
  });

  async function look(url: string) {
    probed = url;
    const mine = ++serial;
    result = null; error = ''; picked = []; showFormats = false;
    if (!url) { busy = false; return; }
    busy = true;
    try {
      const r = await app.probe(url);
      if (mine !== serial) return;
      result = r;
      selected = new Set(r.entries.map(e => e.index));
    } catch (e) {
      if (mine === serial) error = e instanceof Error ? e.message : String(e);
    } finally {
      if (mine === serial) busy = false;
    }
  }

  function usePreset(id: string) { preset = copy(app.preset(id)); }

  function pick(id: string, on: boolean) {
    picked = on ? [...picked, id] : picked.filter(x => x !== id);
    preset.kind = picked.length ? 'custom' : app.preset(preset.id).kind;
    preset.custom.format = picked.length ? picked.join('+') : 'bv*+ba/b';
  }

  function download() {
    const chosen = copy(preset);
    if (result?.kind === 'playlist') {
      const n = app.addPlaylist(result, selected, chosen).length;
      toast(`Added ${n} of ${selected.size} to the queue`);
    } else if (result) {
      const n = app.addVideo(result, chosen).length;
      toast(n ? 'Added to the queue' : 'Already in the queue');
    } else {
      const n = app.addUrls(urls, chosen).length;
      toast(`Added ${n} to the queue`);
    }
    clear();
    ui.view = 'queue';
  }

  function clear() { ui.input = ''; probed = ''; serial++; result = null; error = ''; busy = false; }

  async function paste() { ui.input = await backend().readClipboard(); }

  function subscribe() {
    if (!result) return;
    // the options on screen may differ from the saved preset: keep them
    const unchanged = app.presets.some(p => p.id === preset.id && JSON.stringify(p) === JSON.stringify(preset));
    const saved = unchanged ? preset : app.savePreset(copy(preset), `Subscription: ${result.title}`.slice(0, 60));
    app.subscribe(result, saved.id);
    toast(`Subscribed to "${result.title}": videos added from now on are downloaded automatically`);
  }

  let saveName = $state<string | null>(null);

  function saveAs() {
    if (saveName?.trim()) preset = copy(app.savePreset(copy(preset), saveName.trim()));
    saveName = null;
  }

  const idle = $derived(!ui.input.trim());
</script>

<div class="view scroll">
  <div class="row">
    <textarea class="grow" rows={Math.min(5, Math.max(1, ui.input.split('\n').length))}
      placeholder="Paste or drop a video, playlist or channel link (several: one per line)" bind:value={ui.input}></textarea>
    <button onclick={() => guard(paste)}>Paste</button>
    <button disabled={idle} onclick={clear}>Clear</button>
  </div>

  {#if busy}<p class="dim">Looking up the link…</p>{/if}
  {#if error}<p class="bad">{error}</p>{/if}

  {#if result}
    <div class="panel row">
      {#if result.thumbnail}<img class="thumb" src={result.thumbnail} alt="" />{/if}
      <div class="grow">
        <div class="ellipsis"><b>{result.title}</b></div>
        <div class="dim">
          {result.uploader}
          {#if result.kind === 'video'} · {formatDuration(result.duration)} · {result.formats.length} formats
          {:else} · playlist, {result.entries.length} videos{/if}
        </div>
      </div>
      {#if result.kind === 'video'}
        <button class:on={showFormats} onclick={() => (showFormats = !showFormats)}>Format table</button>
      {:else}
        <button onclick={() => guard(subscribe)}>Subscribe</button>
      {/if}
    </div>
  {/if}

  {#if result?.kind === 'video' && showFormats}
    <div class="panel formats scroll">
      <table>
        <thead><tr><th></th><th>ID</th><th>Ext</th><th>Resolution</th><th>FPS</th><th>Video</th><th>Audio</th><th>kbit/s</th><th>Size</th><th>Note</th></tr></thead>
        <tbody>
          {#each result.formats as f (f.format_id)}
            <tr>
              <td><input type="checkbox" aria-label={f.format_id} checked={picked.includes(f.format_id)} onchange={e => pick(f.format_id, e.currentTarget.checked)} /></td>
              <td>{f.format_id}</td><td>{f.ext}</td><td>{f.resolution}</td><td>{f.fps ?? ''}</td>
              <td>{f.vcodec === 'none' ? '' : f.vcodec}</td><td>{f.acodec === 'none' ? '' : f.acodec}</td>
              <td>{f.tbr ? Math.round(f.tbr) : ''}</td><td>{formatBytes(f.filesize)}</td>
              <td class="dim">{f.note} {f.dynamic_range !== 'SDR' ? f.dynamic_range : ''}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {/if}

  {#if result?.kind === 'playlist'}
    <PlaylistTable entries={result.entries} {selected} onselect={s => (selected = s)} />
  {/if}

  <div class="panel">
    <div class="row presetrow">
      <span class="dim">Preset</span>
      <select class="grow" value={preset.id} onchange={e => usePreset(e.currentTarget.value)}>
        {#each presets as p (p.id)}<option value={p.id}>{p.name}</option>{/each}
      </select>
      {#if saveName === null}
        <button onclick={() => (saveName = preset.builtin ? `${preset.name} (mine)` : preset.name)}>Save as…</button>
      {:else}
        <input type="text" aria-label="Preset name" bind:value={saveName} onkeydown={e => e.key === 'Enter' && saveAs()} />
        <button onclick={saveAs}>Save</button>
        <button onclick={() => (saveName = null)}>Cancel</button>
      {/if}
    </div>
    <OptionsPanel {preset} />
    <details><summary class="dim">Command line</summary><pre class="cmd">{command}</pre></details>
  </div>

  <div class="row">
    <button class="primary" onclick={() => guard(download)}
      disabled={busy || !urls.length || (result?.kind === 'playlist' && !selected.size)}>
      {result?.kind === 'playlist' ? `Download ${selected.size} selected` : urls.length > 1 ? `Download ${urls.length} links` : 'Download'}
    </button>
    <button onclick={() => downloadUrls(urls)} disabled={!urls.length || !!result}>Quick: default preset</button>
    {#if urls.length > 1}<span class="dim">A playlist link in a list of several downloads only its first video; paste it alone to choose.</span>{/if}
  </div>
</div>

<style>
  textarea { resize: none; }
  .view > :global(*) { flex: none; }
  p { margin: 0; }
  .formats { max-height: 280px; padding: 0 12px; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th, td { text-align: left; padding: 3px 6px; border-bottom: 1px solid var(--line); }
  th { position: sticky; top: 0; background: var(--panel); }
  .presetrow { margin-bottom: 10px; }
  details { margin-top: 10px; }
</style>
