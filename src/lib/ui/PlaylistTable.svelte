<script lang="ts">
  import { formatDuration } from '../engine/progress';
  import { selectByQuery } from '../engine/ranges';
  import type { ProbeEntry } from '../engine/types';
  import { app, tr, ui } from './store.svelte';

  let { entries, selected, onselect }: { entries: ProbeEntry[]; selected: Set<number>; onselect: (s: Set<number>) => void } = $props();
  let query = $state('');
  const downloaded = $derived((ui.rev, app.downloadedIds()));

  function apply() {
    onselect(query.trim() ? selectByQuery(entries, query, downloaded) : new Set(entries.map(e => e.index)));
  }
  function toggle(i: number, on: boolean) {
    const next = new Set(selected);
    if (on) next.add(i); else next.delete(i);
    onselect(next);
  }
</script>

<div class="panel">
  <div class="row">
    <input class="grow" type="search" placeholder={tr('pl.query')}
      bind:value={query} onkeydown={e => e.key === 'Enter' && apply()} />
    <button onclick={apply}>{tr('pl.select')}</button>
    <button onclick={() => onselect(new Set(entries.map(e => e.index)))}>{tr('pl.all')}</button>
    <button onclick={() => onselect(new Set())}>{tr('pl.none')}</button>
    <span class="dim">{selected.size} / {entries.length}</span>
  </div>
  <div class="list scroll">
    {#each entries as e (e.index)}
      <label class="entry">
        <input type="checkbox" checked={selected.has(e.index)} onchange={ev => toggle(e.index, ev.currentTarget.checked)} />
        <span class="dim num">{e.index}</span>
        <img class="thumb" src={e.thumbnail || undefined} alt="" loading="lazy" />
        <span class="grow ellipsis">{e.title}</span>
        {#if e.unavailable}<span class="bad">{tr('pl.unavailable')}</span>{/if}
        {#if downloaded.has(e.id)}<span class="ok">{tr('pl.downloaded')}</span>{/if}
        <span class="dim">{formatDuration(e.duration)}</span>
      </label>
    {/each}
  </div>
</div>

<style>
  .list { max-height: 340px; margin-top: 8px; }
  .entry { display: flex; gap: 10px; align-items: center; padding: 4px 0; border-bottom: 1px solid var(--line); cursor: pointer; content-visibility: auto; contain-intrinsic-size: auto 49px; }
  .num { width: 34px; text-align: right; }
  .thumb { width: 72px; height: 40px; }
</style>
