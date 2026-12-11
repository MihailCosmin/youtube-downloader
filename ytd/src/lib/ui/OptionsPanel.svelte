<!-- The typed options of a preset. `preset` is edited in place (it must be $state). -->
<script lang="ts">
  import { AUDIO_FORMATS, AUDIO_QUALITIES, HEIGHTS, SPONSORBLOCK } from '../engine/presets';
  import type { Preset } from '../engine/types';
  import ExpertForm from './ExpertForm.svelte';
  import { tr } from './store.svelte';

  let { preset }: { preset: Preset } = $props();
  let expert = $state(false);
  const count = $derived(Object.keys(preset.expert).length);

  function toggle(cat: string, on: boolean) {
    const rest = preset.embed.sponsorblockRemove.filter(c => c !== cat);
    preset.embed.sponsorblockRemove = on ? [...rest, cat] : rest;
  }
</script>

<div class="options">
  <div class="row">
    {#each ['video', 'audio', 'custom'] as const as kind}
      <button class:on={preset.kind === kind} onclick={() => (preset.kind = kind)}>{tr(`kind.${kind}`)}</button>
    {/each}
  </div>

  <div class="fields">
    {#if preset.kind === 'video'}
      <label>{tr('quality')}
        <select bind:value={preset.video.maxHeight}>
          <option value={null}>{tr('opt.best')}</option>
          {#each HEIGHTS as h}<option value={h}>{tr('opt.upTo', { h })}</option>{/each}
        </select>
      </label>
      <label>{tr('opt.container')}
        <select bind:value={preset.video.container}>
          <option value="auto">{tr('automatic')}</option>
          {#each ['mp4', 'mkv', 'webm', 'mov'] as c}<option value={c}>{c}</option>{/each}
        </select>
      </label>
      <label>{tr('opt.codec')}
        <select bind:value={preset.video.codec}>
          <option value="any">{tr('opt.any')}</option><option value="h264">H.264</option><option value="h265">H.265</option>
          <option value="av1">AV1</option><option value="vp9">VP9</option>
        </select>
      </label>
      <label>{tr('opt.fps')}
        <select bind:value={preset.video.fps}>
          <option value={null}>{tr('opt.any')}</option><option value={60}>60</option><option value={30}>30</option>
        </select>
      </label>
      <label>HDR
        <select bind:value={preset.video.hdr}>
          <option value={false}>{tr('opt.noPreference')}</option><option value={true}>{tr('opt.preferHdr')}</option>
        </select>
      </label>
      <label>{tr('opt.recode')}
        <select bind:value={preset.video.recode}>
          <option value="none">{tr('opt.no')}</option><option value="h264">H.264</option>
          <option value="h265">H.265</option><option value="av1">AV1</option>
        </select>
      </label>
    {:else if preset.kind === 'audio'}
      <label>{tr('opt.audioFormat')}
        <select bind:value={preset.audio.format}>
          {#each AUDIO_FORMATS as f}<option value={f}>{f === 'best' ? tr('opt.keepOriginal') : f}</option>{/each}
        </select>
      </label>
      <label>{tr('quality')}
        <select bind:value={preset.audio.quality}>
          {#each AUDIO_QUALITIES as q}
            <option value={q}>{q === '' ? tr('default') : /K$/.test(q) ? `${q.slice(0, -1)} kbit/s` : tr('opt.vbr', { q })}</option>
          {/each}
        </select>
      </label>
    {:else}
      <label class="wide">{tr('opt.formatSelector')}
        <input type="text" bind:value={preset.custom.format} />
      </label>
      <label>{tr('opt.mergeInto')}
        <select bind:value={preset.custom.container}>
          <option value="auto">{tr('automatic')}</option>
          {#each ['mp4', 'mkv', 'webm', 'mov'] as c}<option value={c}>{c}</option>{/each}
        </select>
      </label>
    {/if}
  </div>

  <div class="checks">
    <label><input type="checkbox" bind:checked={preset.embed.thumbnail} />{tr('opt.thumbnail')}</label>
    <label><input type="checkbox" bind:checked={preset.embed.metadata} />{tr('opt.metadata')}</label>
    <label><input type="checkbox" bind:checked={preset.embed.chapters} />{tr('opt.chapters')}</label>
    <label><input type="checkbox" bind:checked={preset.embed.subs} />{tr('opt.subs')}</label>
    <label><input type="checkbox" bind:checked={preset.embed.autoSubs} />{tr('opt.autoSubs')}</label>
    {#if preset.embed.subs || preset.embed.autoSubs}
      <label>{tr('opt.languages')} <input type="text" size="12" bind:value={preset.embed.subLangs} /></label>
    {/if}
    <label><input type="checkbox" bind:checked={preset.embed.splitChapters} />{tr('opt.splitChapters')}</label>
    <label><input type="checkbox" bind:checked={preset.embed.infoJson} />{tr('opt.infoJson')}</label>
  </div>

  <details>
    <summary>{tr('opt.sponsorblock')} {preset.embed.sponsorblockRemove.length ? `(${preset.embed.sponsorblockRemove.length})` : ''}</summary>
    <div class="checks">
      {#each SPONSORBLOCK as cat}
        <label><input type="checkbox" checked={preset.embed.sponsorblockRemove.includes(cat)}
          onchange={e => toggle(cat, e.currentTarget.checked)} />{cat}</label>
      {/each}
    </div>
  </details>

  <div class="row">
    <button onclick={() => (expert = true)}>{count ? tr('opt.allSet', { n: count }) : tr('opt.all')}…</button>
    <input class="grow" type="text" placeholder={tr('opt.extra')} bind:value={preset.extra} />
  </div>
</div>

{#if expert}
  <div class="modal">
    <div class="panel view">
      <div class="row"><b class="grow">{tr('opt.title')}</b><button class="primary" onclick={() => (expert = false)}>{tr('opt.done')}</button></div>
      <ExpertForm value={preset.expert} onchange={v => (preset.expert = v)} />
    </div>
  </div>
{/if}

<style>
  .options { display: flex; flex-direction: column; gap: 10px; }
  .wide { grid-column: span 2; }
  summary { cursor: pointer; margin-bottom: 4px; }
  .modal { position: fixed; inset: 0; background: #0009; padding: 30px; z-index: 10; }
  .modal > .panel { max-width: 900px; margin: 0 auto; height: 100%; }
</style>
