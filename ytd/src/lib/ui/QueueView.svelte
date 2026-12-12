<script lang="ts">
  import { backend } from '../engine/backend';
  import { formatBytes, formatEta, formatSpeed } from '../engine/progress';
  import { presetLabel, stageText } from '../i18n';
  import { app, guard, tr, ui } from './store.svelte';

  const jobs = $derived((ui.rev, app.queue.jobs.map(j => ({ ...j }))));
  const paused = $derived((ui.rev, app.queue.paused));
  const running = $derived(jobs.filter(j => j.status === 'downloading' || j.status === 'processing'));
  // the parts that are known, separated: no dangling "·" while the speed is still unknown
  const dots = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(' · ');
  let logOf = $state('');
  const log = $derived((ui.rev, (app.queue.logs.get(logOf) ?? []).join('\n')));
</script>

<div class="view">
  <div class="row">
    {#if paused}
      <button class="primary" onclick={() => app.queue.startAll()}>{tr('q.start')}</button>
    {:else}
      <button onclick={() => guard(() => app.queue.pauseAll())}>{tr('q.pauseQueue')}</button>
    {/if}
    <button disabled={!jobs.some(j => j.status === 'failed')} onclick={() => app.queue.retryFailed()}>{tr('q.retryFailed')}</button>
    <button disabled={!jobs.some(j => j.status === 'done' || j.status === 'canceled')} onclick={() => app.queue.clearFinished()}>{tr('q.clearFinished')}</button>
    <span class="grow"></span>
    <span class="dim">{dots(tr('q.summary', { running: running.length, waiting: jobs.filter(j => j.status === 'queued').length }), formatSpeed(running.reduce((n, j) => n + (j.speed ?? 0), 0) || null))}</span>
  </div>

  <div class="grow scroll">
    {#each jobs as j (j.id)}
      <div class="job panel">
        {#if j.thumbnail}<img class="thumb" src={j.thumbnail} alt="" loading="lazy" />{:else}<div class="thumb"></div>{/if}
        <div class="info">
          <div class="ellipsis" title={j.url}>{j.title}</div>
          <progress max="100" value={j.percent} class:done={j.status === 'done'}></progress>
          <div class="dim line ellipsis selectable" title={j.error}>
            <span class:bad={j.status === 'failed'} class:ok={j.status === 'done'}>
              {j.status === 'downloading' || j.status === 'processing' ? (void ui.lang, stageText(j.stage)) : tr(`status.${j.status}`)}
            </span>
            {#if j.status === 'downloading'}· {dots(`${j.percent.toFixed(1)} %`,
              j.downloaded > 0 && `${formatBytes(j.downloaded)}${j.total ? ` ${tr('q.of', { total: formatBytes(j.total) })}` : ''}`,
              formatSpeed(j.speed), j.eta != null && tr('q.left', { time: formatEta(j.eta) }))}{/if}
            {#if j.status === 'done' && j.stage}· {(void ui.lang, stageText(j.stage))}{/if}
            {#if j.error}· {j.error}{/if}
            · {(void ui.lang, presetLabel(j.presetName))}
          </div>
        </div>
        <div class="actions">
          {#if j.status === 'queued' || j.status === 'downloading' || j.status === 'processing'}
            <button class="small" onclick={() => guard(() => app.queue.pauseJob(j.id))}>{tr('q.pause')}</button>
            <button class="small" onclick={() => guard(() => app.queue.cancelJob(j.id))}>{tr('cancel')}</button>
          {:else if j.status !== 'done'}
            <button class="small" onclick={() => app.queue.resumeJob(j.id)}>{tr(j.status === 'paused' ? 'q.resume' : 'q.retry')}</button>
          {:else if j.filepath}
            <button class="small" onclick={() => guard(() => backend().showFile(j.filepath))}>{tr('showFile')}</button>
          {/if}
          <button class="small" title={tr('q.top')} onclick={() => app.queue.move(j.id, -Infinity)}>⤒</button>
          <button class="small" title={tr('q.up')} onclick={() => app.queue.move(j.id, -1)}>↑</button>
          <button class="small" title={tr('q.down')} onclick={() => app.queue.move(j.id, 1)}>↓</button>
          <button class="small" onclick={() => (logOf = logOf === j.id ? '' : j.id)}>{tr('q.log')}</button>
          <button class="small" title={tr('q.removeTip')} onclick={() => guard(() => app.queue.remove(j.id))}>✕</button>
        </div>
      </div>
      {#if logOf === j.id}<pre class="cmd log">{log || tr('q.noLog')}</pre>{/if}
    {:else}
      <p class="dim">{tr('q.empty')}</p>
    {/each}
  </div>
</div>

<style>
  .job { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin-bottom: 8px; padding: 8px 10px; content-visibility: auto; contain-intrinsic-size: auto 74px; }
  progress { width: 100%; height: 6px; appearance: none; border: 0; background: var(--panel2); border-radius: 3px; overflow: hidden; display: block; margin: 4px 0; }
  progress::-webkit-progress-bar { background: var(--panel2); }
  progress::-webkit-progress-value { background: var(--accent); }
  progress.done::-webkit-progress-value { background: var(--ok); }
  .line { font-size: 12px; }
  /* in a narrow window the buttons move under the row instead of squeezing the title */
  .info { flex: 1 1 300px; min-width: 0; }
  .actions { display: flex; gap: 4px; flex: none; margin-left: auto; }
  .log { margin-bottom: 8px; max-height: 260px; }
</style>
