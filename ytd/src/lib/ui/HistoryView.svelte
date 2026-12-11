<script lang="ts">
  // Tauri's confirm is asynchronous: window.confirm must not be used
  import { confirm } from '@tauri-apps/plugin-dialog';
  import { backend } from '../engine/backend';
  import { dateLocale, presetLabel } from '../i18n';
  import { app, guard, tr, ui } from './store.svelte';

  let search = $state('');
  const items = $derived.by(() => {
    ui.rev;
    const q = search.trim().toLowerCase();
    return app.history.filter(h => !q || `${h.title} ${h.url} ${h.presetName} ${presetLabel(h.presetName)} ${h.filepath}`.toLowerCase().includes(q));
  });

  async function clear() {
    if (await confirm(tr('h.confirmClear'), { okLabel: tr('ok'), cancelLabel: tr('cancel') })) app.clearHistory();
  }
  function again(url: string) { ui.input = url; ui.view = 'download'; }
</script>

<div class="view">
  <div class="row">
    <input class="grow" type="search" placeholder={tr('h.search')} bind:value={search} />
    <span class="dim">{items.length}</span>
    <button disabled={!items.length} onclick={clear}>{tr('clear')}</button>
  </div>
  <div class="grow scroll">
    {#each items.slice(0, 500) as h, i (i)}
      <div class="item row">
        <div class="grow">
          <div class="ellipsis">{h.title}</div>
          <div class="dim ellipsis small" title={h.filepath}>{(void ui.lang, new Date(h.finished).toLocaleString(dateLocale()))} · {(void ui.lang, presetLabel(h.presetName))} · {h.filepath}</div>
        </div>
        <button class="small" onclick={() => guard(() => backend().showFile(h.filepath))}>{tr('showFile')}</button>
        <button class="small" onclick={() => guard(() => backend().openUrl(h.url))}>{tr('h.openPage')}</button>
        <button class="small" onclick={() => again(h.url)}>{tr('h.again')}</button>
      </div>
    {:else}
      <p class="dim">{tr('h.empty')}</p>
    {/each}
    {#if items.length > 500}<p class="dim">{tr('h.limited', { n: items.length })}</p>{/if}
  </div>
</div>

<style>
  .item { padding: 7px 0; border-bottom: 1px solid var(--line); flex-wrap: nowrap; }
  .small { font-size: 12px; }
</style>
