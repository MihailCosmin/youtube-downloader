<!-- The typed options of a preset. `preset` is edited in place (it must be $state). -->
<script lang="ts">
  import { AUDIO_FORMATS, AUDIO_QUALITIES, HEIGHTS, SPONSORBLOCK } from '../engine/presets';
  import type { Preset } from '../engine/types';
  import ExpertForm from './ExpertForm.svelte';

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
    {#each [['video', 'Video'], ['audio', 'Audio'], ['custom', 'Custom']] as const as [kind, label]}
      <button class:on={preset.kind === kind} onclick={() => (preset.kind = kind)}>{label}</button>
    {/each}
  </div>

  <div class="fields">
    {#if preset.kind === 'video'}
      <label>Quality
        <select bind:value={preset.video.maxHeight}>
          <option value={null}>Best available</option>
          {#each HEIGHTS as h}<option value={h}>up to {h}p</option>{/each}
        </select>
      </label>
      <label>Container
        <select bind:value={preset.video.container}>
          <option value="auto">Automatic</option>
          {#each ['mp4', 'mkv', 'webm', 'mov'] as c}<option value={c}>{c}</option>{/each}
        </select>
      </label>
      <label>Preferred codec
        <select bind:value={preset.video.codec}>
          <option value="any">Any</option><option value="h264">H.264</option><option value="h265">H.265</option>
          <option value="av1">AV1</option><option value="vp9">VP9</option>
        </select>
      </label>
      <label>Preferred FPS
        <select bind:value={preset.video.fps}>
          <option value={null}>Any</option><option value={60}>60</option><option value={30}>30</option>
        </select>
      </label>
      <label>HDR
        <select bind:value={preset.video.hdr}>
          <option value={false}>No preference</option><option value={true}>Prefer HDR</option>
        </select>
      </label>
      <label>Re-encode (slow)
        <select bind:value={preset.video.recode}>
          <option value="none">No</option><option value="h264">H.264</option>
          <option value="h265">H.265</option><option value="av1">AV1</option>
        </select>
      </label>
    {:else if preset.kind === 'audio'}
      <label>Audio format
        <select bind:value={preset.audio.format}>
          {#each AUDIO_FORMATS as f}<option value={f}>{f === 'best' ? 'keep original' : f}</option>{/each}
        </select>
      </label>
      <label>Quality
        <select bind:value={preset.audio.quality}>
          {#each AUDIO_QUALITIES as q}
            <option value={q}>{q === '' ? 'default' : /K$/.test(q) ? `${q.slice(0, -1)} kbit/s` : `VBR ${q} (0 = best)`}</option>
          {/each}
        </select>
      </label>
    {:else}
      <label class="wide">Format selector or IDs (e.g. 137+140)
        <input type="text" bind:value={preset.custom.format} />
      </label>
      <label>Merge into
        <select bind:value={preset.custom.container}>
          <option value="auto">Automatic</option>
          {#each ['mp4', 'mkv', 'webm', 'mov'] as c}<option value={c}>{c}</option>{/each}
        </select>
      </label>
    {/if}
  </div>

  <div class="checks">
    <label><input type="checkbox" bind:checked={preset.embed.thumbnail} />Cover / thumbnail</label>
    <label><input type="checkbox" bind:checked={preset.embed.metadata} />Tags / metadata</label>
    <label><input type="checkbox" bind:checked={preset.embed.chapters} />Chapters</label>
    <label><input type="checkbox" bind:checked={preset.embed.subs} />Subtitles</label>
    <label><input type="checkbox" bind:checked={preset.embed.autoSubs} />Auto subtitles</label>
    {#if preset.embed.subs || preset.embed.autoSubs}
      <label>Languages <input type="text" size="12" bind:value={preset.embed.subLangs} /></label>
    {/if}
    <label><input type="checkbox" bind:checked={preset.embed.splitChapters} />Split by chapters</label>
    <label><input type="checkbox" bind:checked={preset.embed.infoJson} />Info JSON</label>
  </div>

  <details>
    <summary>SponsorBlock: cut segments {preset.embed.sponsorblockRemove.length ? `(${preset.embed.sponsorblockRemove.length})` : ''}</summary>
    <div class="checks">
      {#each SPONSORBLOCK as cat}
        <label><input type="checkbox" checked={preset.embed.sponsorblockRemove.includes(cat)}
          onchange={e => toggle(cat, e.currentTarget.checked)} />{cat}</label>
      {/each}
    </div>
  </details>

  <div class="row">
    <button onclick={() => (expert = true)}>All yt-dlp options{count ? ` (${count} set)` : ''}…</button>
    <input class="grow" type="text" placeholder="extra arguments, e.g. --retries 20 --no-mtime" bind:value={preset.extra} />
  </div>
</div>

{#if expert}
  <div class="modal">
    <div class="panel view">
      <div class="row"><b class="grow">Options of this download / preset</b><button class="primary" onclick={() => (expert = false)}>Done</button></div>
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
