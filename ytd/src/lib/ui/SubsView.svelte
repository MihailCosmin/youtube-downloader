<script lang="ts">
  // Tauri's confirm is asynchronous: window.confirm must not be used
  import { confirm } from '@tauri-apps/plugin-dialog';
  import { app, guard, toast, ui } from './store.svelte';

  const subs = $derived((ui.rev, app.subscriptions));
  const presets = $derived((ui.rev, app.presets));
  let busy = $state('');

  async function remove(id: string, title: string) {
    if (await confirm(`Remove the subscription "${title}"?`)) app.removeSubscription(id);
  }

  async function check(id: string) {
    busy = id;
    const n = await guard(() => app.checkSubscription(id));
    busy = '';
    if (n !== undefined) toast(n ? `${n} new video(s) added to the queue` : 'Nothing new');
  }
</script>

<div class="view">
  <p class="dim">Playlists and channels checked while the app runs (turn on "close to tray" in Settings to keep it running). Add one with "Subscribe" on the Download screen.</p>
  <div class="grow scroll">
    {#each subs as s (s.id)}
      <div class="panel sub">
        <div class="row">
          <label class="row grow">
            <input type="checkbox" checked={s.enabled} onchange={e => app.updateSubscription(s.id, { enabled: e.currentTarget.checked })} />
            <b class="ellipsis" title={s.url}>{s.title}</b>
          </label>
          <button class="small" disabled={busy === s.id} onclick={() => check(s.id)}>{busy === s.id ? 'Checking…' : 'Check now'}</button>
          <button class="small" onclick={() => remove(s.id, s.title)}>Remove</button>
        </div>
        <div class="row">
          <span class="dim">Preset</span>
          <select value={s.presetId} onchange={e => app.updateSubscription(s.id, { presetId: e.currentTarget.value })}>
            {#each presets as p (p.id)}<option value={p.id}>{p.name}</option>{/each}
          </select>
          <span class="dim">every</span>
          <input type="number" min="1" value={s.intervalHours} style="width: 70px"
            onchange={e => app.updateSubscription(s.id, { intervalHours: Math.max(1, Number(e.currentTarget.value) || 12) })} />
          <span class="dim">hours · {s.seen.length} known · last check {s.lastCheck ? new Date(s.lastCheck).toLocaleString() : 'never'}</span>
        </div>
        {#if s.lastError}<div class="bad">{s.lastError}</div>{/if}
      </div>
    {:else}
      <p class="dim">No subscriptions.</p>
    {/each}
  </div>
</div>

<style>
  p { margin: 0; }
  .sub { display: flex; flex-direction: column; gap: 8px; margin-bottom: 8px; }
</style>
