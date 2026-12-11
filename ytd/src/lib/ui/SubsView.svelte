<script lang="ts">
  // Tauri's confirm is asynchronous: window.confirm must not be used
  import { confirm } from '@tauri-apps/plugin-dialog';
  import { dateLocale, presetLabel } from '../i18n';
  import { app, guard, toast, tr, ui } from './store.svelte';

  const subs = $derived((ui.rev, app.subscriptions));
  const presets = $derived((ui.rev, app.presets));
  let busy = $state('');

  async function remove(id: string, title: string) {
    if (await confirm(tr('s.confirmRemove', { title }), { okLabel: tr('ok'), cancelLabel: tr('cancel') })) app.removeSubscription(id);
  }

  async function check(id: string) {
    busy = id;
    const n = await guard(() => app.checkSubscription(id));
    busy = '';
    if (n !== undefined) toast(n ? tr('s.newVideos', { n }) : tr('s.nothingNew'));
  }
</script>

<div class="view">
  <p class="dim">{tr('s.intro')}</p>
  <div class="grow scroll">
    {#each subs as s (s.id)}
      <div class="panel sub">
        <div class="row">
          <label class="row grow">
            <input type="checkbox" checked={s.enabled} onchange={e => app.updateSubscription(s.id, { enabled: e.currentTarget.checked })} />
            <b class="ellipsis" title={s.url}>{s.title}</b>
          </label>
          <button class="small" disabled={busy === s.id} onclick={() => check(s.id)}>{tr(busy === s.id ? 'checking' : 's.checkNow')}</button>
          <button class="small" onclick={() => remove(s.id, s.title)}>{tr('remove')}</button>
        </div>
        <div class="row">
          <span class="dim">{tr('preset')}</span>
          <select value={s.presetId} onchange={e => app.updateSubscription(s.id, { presetId: e.currentTarget.value })}>
            {#each presets as p (p.id)}<option value={p.id}>{(void ui.lang, presetLabel(p.name))}</option>{/each}
          </select>
          <span class="dim">{tr('s.every')}</span>
          <input type="number" min="1" value={s.intervalHours} style="width: 70px"
            onchange={e => app.updateSubscription(s.id, { intervalHours: Math.max(1, Number(e.currentTarget.value) || 12) })} />
          <span class="dim">{tr('s.status', { n: s.seen.length, when: s.lastCheck ? new Date(s.lastCheck).toLocaleString(dateLocale()) : tr('s.never') })}</span>
        </div>
        {#if s.lastError}<div class="bad">{s.lastError}</div>{/if}
      </div>
    {:else}
      <p class="dim">{tr('s.empty')}</p>
    {/each}
  </div>
</div>

<style>
  p { margin: 0; }
  .sub { display: flex; flex-direction: column; gap: 8px; margin-bottom: 8px; }
</style>
