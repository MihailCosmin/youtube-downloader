<script lang="ts">
  import { onMount } from 'svelte';
  import { app, guard, tr, ui, type View } from './store.svelte';
  import { downloadUrls, start } from './integration';
  import { installUpdate } from './updater';
  import DownloadView from './DownloadView.svelte';
  import BrowseView from './BrowseView.svelte';
  import QueueView from './QueueView.svelte';
  import HistoryView from './HistoryView.svelte';
  import SubsView from './SubsView.svelte';
  import PresetsView from './PresetsView.svelte';
  import ExpertView from './ExpertView.svelte';
  import SettingsView from './SettingsView.svelte';

  const NAV: View[] = ['download', 'browse', 'queue', 'history', 'subs', 'presets', 'expert', 'settings'];
  const open = $derived((ui.rev, app.queue.jobs.filter(j => j.status !== 'done' && j.status !== 'canceled').length));

  onMount(() => void guard(start));
</script>

<div class="shell">
  <nav>
    {#each NAV as id}
      <button class:active={ui.view === id} onclick={() => (ui.view = id)}>
        {tr(`nav.${id}`)}
        {#if id === 'queue' && open}<span class="badge">{open}</span>{/if}
      </button>
    {/each}
  </nav>
  <main>
    {#if ui.update && !ui.updateLater}
      <div class="panel row banner">
        <span class="grow ellipsis">{ui.updating || tr('update.available', { version: ui.update })}</span>
        <button class="primary" disabled={!!ui.updating} onclick={() => guard(installUpdate)}>{tr('update.install')}</button>
        <button disabled={!!ui.updating} onclick={() => (ui.updateLater = true)}>{tr('update.later')}</button>
      </div>
    {/if}
    {#if ui.clip}
      <div class="panel row banner">
        <span class="grow ellipsis">{tr('clip.copied', { url: ui.clip })}</span>
        <button class="primary" onclick={() => { downloadUrls(ui.clip.split('\n')); ui.clip = ''; }}>{tr('download')}</button>
        <button onclick={() => { ui.input = ui.clip; ui.clip = ''; ui.view = 'download'; }}>{tr('clip.options')}</button>
        <button onclick={() => (ui.clip = '')}>{tr('clip.dismiss')}</button>
      </div>
    {/if}
    {#if !ui.ready}
      <p class="dim">{tr('starting')}</p>
    {:else}
      <!-- the download view keeps its probe result while another view is shown -->
      <div class="page" hidden={ui.view !== 'download'}><DownloadView /></div>
      {#if ui.view === 'browse'}<div class="page"><BrowseView /></div>
      {:else if ui.view === 'queue'}<div class="page"><QueueView /></div>
      {:else if ui.view === 'history'}<div class="page"><HistoryView /></div>
      {:else if ui.view === 'subs'}<div class="page"><SubsView /></div>
      {:else if ui.view === 'presets'}<div class="page"><PresetsView /></div>
      {:else if ui.view === 'expert'}<div class="page"><ExpertView /></div>
      {:else if ui.view === 'settings'}<div class="page"><SettingsView /></div>
      {/if}
    {/if}
  </main>
  <!-- the Browse tab's webview would cover it: that tab shows the message in its action bar -->
  {#if ui.toast && ui.view !== 'browse'}<button class="toast" onclick={() => (ui.toast = '')}>{ui.toast}</button>{/if}
</div>

<style>
  .shell { display: flex; height: 100%; }
  nav { display: flex; flex-direction: column; gap: 4px; padding: 10px; width: 160px; flex: none; background: var(--panel); border-right: 1px solid var(--line); }
  nav button { background: none; border-color: transparent; text-align: left; display: flex; justify-content: space-between; }
  nav button.active { background: var(--panel2); border-color: var(--line); font-weight: 600; }
  .badge { background: var(--accent); color: var(--accent-fg); border-radius: 9px; padding: 0 7px; font-size: 12px; }
  main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 12px; padding: 14px; }
  .page { flex: 1; min-height: 0; }
  .page[hidden] { display: none; }
  .banner { border-color: var(--accent); }
  .toast { position: fixed; right: 16px; bottom: 16px; max-width: 60%; white-space: normal; text-align: left; border-color: var(--accent); background: var(--panel); box-shadow: 0 6px 24px #0006; }
</style>
