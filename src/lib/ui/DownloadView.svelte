<script lang="ts">
  import { previewArgs } from '../engine/args';
  import { backend } from '../engine/backend';
  import { extractUrls } from '../engine/probe';
  import { formatBytes, formatDuration } from '../engine/progress';
  import { joinCommand } from '../engine/shell';
  import { presetLabel } from '../i18n';
  import type { Preset, ProbeResult } from '../engine/types';
  import { app, copy, guard, toast, tr, ui } from './store.svelte';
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
      selected = new Set(r.entries.filter(e => !e.unavailable).map(e => e.index));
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
      toast(tr('toast.addedOf', { n, total: selected.size }));
    } else if (result) {
      const n = app.addVideo(result, chosen).length;
      toast(tr(n ? 'toast.added' : 'toast.alreadyQueued'));
    } else {
      const n = app.addUrls(urls, chosen).length;
      toast(tr('toast.addedCount', { n }));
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
    const saved = unchanged ? preset : app.savePreset(copy(preset), tr('subscriptionPreset', { title: result.title }).slice(0, 60));
    app.subscribe(result, saved.id);
    toast(tr('toast.subscribed', { title: result.title }));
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
      placeholder={tr('dl.placeholder')} bind:value={ui.input}></textarea>
    <button onclick={() => guard(paste)}>{tr('dl.paste')}</button>
    <button disabled={idle} onclick={clear}>{tr('clear')}</button>
  </div>

  {#if busy}<p class="dim">{tr('dl.lookingUp')}</p>{/if}
  {#if error}<p class="bad">{error}</p>{/if}

  {#if result}
    <div class="panel row">
      {#if result.thumbnail}<img class="thumb" src={result.thumbnail} alt="" />{/if}
      <div class="grow">
        <div class="ellipsis"><b>{result.title}</b></div>
        <div class="dim">
          {result.uploader}
          {#if result.kind === 'video'} · {formatDuration(result.duration)} · {tr('dl.formatsCount', { n: result.formats.length })}
          {:else} · {tr('dl.playlistCount', { n: result.entries.length })}{/if}
        </div>
      </div>
      {#if result.kind === 'video'}
        <button class:on={showFormats} onclick={() => (showFormats = !showFormats)}>{tr('dl.formatTable')}</button>
      {:else}
        <button onclick={() => guard(subscribe)}>{tr('dl.subscribe')}</button>
      {/if}
    </div>
  {/if}

  {#if result?.kind === 'video' && showFormats}
    <div class="panel formats scroll">
      <table>
        <thead><tr><th></th><th>ID</th><th>{tr('col.ext')}</th><th>{tr('col.resolution')}</th><th>FPS</th><th>{tr('col.video')}</th><th>{tr('col.audio')}</th><th>kbit/s</th><th>{tr('col.size')}</th><th>{tr('col.note')}</th></tr></thead>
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
      <span class="dim">{tr('preset')}</span>
      <select class="grow" value={preset.id} onchange={e => usePreset(e.currentTarget.value)}>
        {#each presets as p (p.id)}<option value={p.id}>{(void ui.lang, presetLabel(p.name))}</option>{/each}
      </select>
      {#if saveName === null}
        <button onclick={() => (saveName = preset.builtin ? tr('dl.mine', { name: presetLabel(preset.name) }) : preset.name)}>{tr('dl.saveAs')}</button>
      {:else}
        <input type="text" aria-label={tr('presetName')} bind:value={saveName} onkeydown={e => e.key === 'Enter' && saveAs()} />
        <button onclick={saveAs}>{tr('save')}</button>
        <button onclick={() => (saveName = null)}>{tr('cancel')}</button>
      {/if}
    </div>
    <OptionsPanel {preset} />
    <details><summary class="dim">{tr('dl.commandLine')}</summary><pre class="cmd">{command}</pre></details>
  </div>

  <div class="row">
    <button class="primary" onclick={() => guard(download)}
      disabled={busy || !urls.length || (result?.kind === 'playlist' && !selected.size)}>
      {result?.kind === 'playlist' ? tr('dl.downloadSelected', { n: selected.size }) : urls.length > 1 ? tr('dl.downloadLinks', { n: urls.length }) : tr('download')}
    </button>
    <button onclick={() => downloadUrls(urls)} disabled={!urls.length || !!result}>{tr('dl.quick')}</button>
    {#if urls.length > 1}<span class="dim">{tr('dl.severalNote')}</span>{/if}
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
