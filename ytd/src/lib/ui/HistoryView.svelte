<script lang="ts">
  // Tauri's confirm is asynchronous: window.confirm must not be used
  import { confirm } from '@tauri-apps/plugin-dialog';
  import { backend } from '../engine/backend';
  import { app, guard, ui } from './store.svelte';

  let search = $state('');
  const items = $derived.by(() => {
    ui.rev;
    const q = search.trim().toLowerCase();
    return app.history.filter(h => !q || `${h.title} ${h.url} ${h.presetName} ${h.filepath}`.toLowerCase().includes(q));
  });

  async function clear() {
    if (await confirm('Clear the whole history? The files stay.')) app.clearHistory();
  }
  function again(url: string) { ui.input = url; ui.view = 'download'; }
</script>

<div class="view">
  <div class="row">
    <input class="grow" type="search" placeholder="Search the history" bind:value={search} />
    <span class="dim">{items.length}</span>
    <button disabled={!items.length} onclick={clear}>Clear</button>
  </div>
  <div class="grow scroll">
    {#each items.slice(0, 500) as h, i (i)}
      <div class="item row">
        <div class="grow">
          <div class="ellipsis">{h.title}</div>
          <div class="dim ellipsis small" title={h.filepath}>{new Date(h.finished).toLocaleString()} · {h.presetName} · {h.filepath}</div>
        </div>
        <button class="small" onclick={() => guard(() => backend().showFile(h.filepath))}>Show file</button>
        <button class="small" onclick={() => guard(() => backend().openUrl(h.url))}>Open page</button>
        <button class="small" onclick={() => again(h.url)}>Download again</button>
      </div>
    {:else}
      <p class="dim">Nothing downloaded yet.</p>
    {/each}
    {#if items.length > 500}<p class="dim">Showing 500 of {items.length}; search to narrow.</p>{/if}
  </div>
</div>

<style>
  .item { padding: 7px 0; border-bottom: 1px solid var(--line); flex-wrap: nowrap; }
  .small { font-size: 12px; }
</style>
