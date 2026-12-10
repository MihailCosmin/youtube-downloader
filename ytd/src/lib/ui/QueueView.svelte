<script lang="ts">
  import { backend } from '../engine/backend';
  import { formatBytes, formatEta, formatSpeed } from '../engine/progress';
  import { app, guard, ui } from './store.svelte';

  const jobs = $derived((ui.rev, app.queue.jobs.map(j => ({ ...j }))));
  const paused = $derived((ui.rev, app.queue.paused));
  const running = $derived(jobs.filter(j => j.status === 'downloading' || j.status === 'processing'));
  let logOf = $state('');
  const log = $derived((ui.rev, (app.queue.logs.get(logOf) ?? []).join('\n')));
</script>

<div class="view">
  <div class="row">
    {#if paused}
      <button class="primary" onclick={() => app.queue.startAll()}>Start queue</button>
    {:else}
      <button onclick={() => guard(() => app.queue.pauseAll())}>Pause queue</button>
    {/if}
    <button disabled={!jobs.some(j => j.status === 'failed')} onclick={() => app.queue.retryFailed()}>Retry failed</button>
    <button disabled={!jobs.some(j => j.status === 'done' || j.status === 'canceled')} onclick={() => app.queue.clearFinished()}>Clear finished</button>
    <span class="grow"></span>
    <span class="dim">{running.length} running · {jobs.filter(j => j.status === 'queued').length} waiting · {formatSpeed(running.reduce((n, j) => n + (j.speed ?? 0), 0) || null)}</span>
  </div>

  <div class="grow scroll">
    {#each jobs as j (j.id)}
      <div class="job panel">
        {#if j.thumbnail}<img class="thumb" src={j.thumbnail} alt="" loading="lazy" />{:else}<div class="thumb"></div>{/if}
        <div class="grow">
          <div class="ellipsis" title={j.url}>{j.title}</div>
          <progress max="100" value={j.percent} class:done={j.status === 'done'}></progress>
          <div class="dim line ellipsis" title={j.error}>
            <span class:bad={j.status === 'failed'} class:ok={j.status === 'done'}>
              {j.status === 'downloading' || j.status === 'processing' ? j.stage : j.status}
            </span>
            {#if j.status === 'downloading'}· {j.percent.toFixed(1)} % · {formatBytes(j.downloaded)}{j.total ? ` of ${formatBytes(j.total)}` : ''} · {formatSpeed(j.speed)}{j.eta != null ? ` · ${formatEta(j.eta)} left` : ''}{/if}
            {#if j.status === 'done' && j.stage}· {j.stage}{/if}
            {#if j.error}· {j.error}{/if}
            · {j.presetName}
          </div>
        </div>
        <div class="actions">
          {#if j.status === 'queued' || j.status === 'downloading' || j.status === 'processing'}
            <button class="small" onclick={() => guard(() => app.queue.pauseJob(j.id))}>Pause</button>
            <button class="small" onclick={() => guard(() => app.queue.cancelJob(j.id))}>Cancel</button>
          {:else if j.status !== 'done'}
            <button class="small" onclick={() => app.queue.resumeJob(j.id)}>{j.status === 'paused' ? 'Resume' : 'Retry'}</button>
          {:else if j.filepath}
            <button class="small" onclick={() => guard(() => backend().showFile(j.filepath))}>Show file</button>
          {/if}
          <button class="small" title="Move to top" onclick={() => app.queue.move(j.id, -Infinity)}>⤒</button>
          <button class="small" title="Move up" onclick={() => app.queue.move(j.id, -1)}>↑</button>
          <button class="small" title="Move down" onclick={() => app.queue.move(j.id, 1)}>↓</button>
          <button class="small" onclick={() => (logOf = logOf === j.id ? '' : j.id)}>Log</button>
          <button class="small" title="Remove from the list" onclick={() => guard(() => app.queue.remove(j.id))}>✕</button>
        </div>
      </div>
      {#if logOf === j.id}<pre class="cmd log">{log || 'No log: this job has not run since the app started.'}</pre>{/if}
    {:else}
      <p class="dim">The queue is empty.</p>
    {/each}
  </div>
</div>

<style>
  .job { display: flex; gap: 12px; align-items: center; margin-bottom: 8px; padding: 8px 10px; content-visibility: auto; contain-intrinsic-size: auto 74px; }
  progress { width: 100%; height: 6px; appearance: none; border: 0; background: var(--panel2); border-radius: 3px; overflow: hidden; display: block; margin: 4px 0; }
  progress::-webkit-progress-bar { background: var(--panel2); }
  progress::-webkit-progress-value { background: var(--accent); }
  progress.done::-webkit-progress-value { background: var(--ok); }
  .line { font-size: 12px; }
  .actions { display: flex; gap: 4px; flex: none; }
  .log { margin-bottom: 8px; max-height: 260px; }
</style>
