<!-- Every option of the installed yt-dlp, generated from `yt-dlp --help`. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import { backend } from '../engine/backend';
  import type { OptionDef, OptionSchema } from '../engine/helpParser';
  import type { ExpertOpts, OptVal } from '../engine/types';
  import { app, tr } from './store.svelte';

  let { value, onchange }: { value: ExpertOpts; onchange: (v: ExpertOpts) => void } = $props();

  let schema = $state.raw<OptionSchema | null>(null);
  let error = $state('');
  let search = $state('');
  let section = $state('General');
  let onlySet = $state(false);

  onMount(() => {
    app.schema().then(s => (schema = s), e => (error = String(e.message ?? e)));
  });

  const shown = $derived.by(() => {
    if (!schema) return [];
    const q = search.trim().toLowerCase();
    if (onlySet) return schema.sections.flatMap(s => s.options).filter(o => o.flag in value);
    if (!q) return schema.sections.find(s => s.name === section)?.options ?? [];
    return schema.sections.flatMap(s => s.options).filter(o =>
      o.flag.includes(q) || o.aliases.some(a => a === q) || o.help.toLowerCase().includes(q));
  });
  const setIn = (name: string) => schema?.sections.find(s => s.name === name)?.options.filter(o => o.flag in value).length ?? 0;

  function set(o: OptionDef, v: OptVal) {
    const next = { ...value };
    if (v === false || v === '' || (Array.isArray(v) && !v.length)) delete next[o.flag];
    else next[o.flag] = v;
    onchange(next);
  }
  const text = (o: OptionDef) => {
    const v = value[o.flag];
    return Array.isArray(v) ? v.join('\n') : v === undefined ? '' : String(v);
  };
  async function browse(o: OptionDef) {
    const p = /DIR|FOLDER/.test(o.metavar) ? await backend().pickFolder() : await backend().pickFile();
    if (p) set(o, o.repeatable ? [p] : p);
  }
</script>

{#if error}
  <p class="bad">{tr('x.readError', { error })}</p>
{:else if !schema}
  <p class="dim">{tr('x.reading')}</p>
{:else}
  <div class="row">
    <input class="grow" type="search" placeholder={tr('x.search')} bind:value={search} />
    <label><input type="checkbox" bind:checked={onlySet} /> {tr('x.onlySet', { n: Object.keys(value).length })}</label>
    <button disabled={!Object.keys(value).length} onclick={() => onchange({})}>{tr('reset')}</button>
    <span class="dim">yt-dlp {schema.version}</span>
  </div>
  <div class="body">
    <div class="sections scroll">
      {#each schema.sections as s}
        <button class:on={!search && !onlySet && section === s.name}
          onclick={() => { section = s.name; search = ''; onlySet = false; }}>
          {s.name}{setIn(s.name) ? ` (${setIn(s.name)})` : ''}
        </button>
      {/each}
    </div>
    <div class="list scroll">
      {#each shown as o (o.section + o.flag)}
        <div class="opt" class:set={o.flag in value}>
          <div class="name">
            <code>{o.flag}</code>
            {#each o.aliases as a}<code class="dim">{a}</code>{/each}
            {#if o.metavar}<span class="dim">{o.metavar}</span>{/if}
            <div class="dim help">{o.help}</div>
          </div>
          <div class="control">
            {#if o.type === 'flag'}
              <input type="checkbox" aria-label={o.flag} checked={value[o.flag] === true} onchange={e => set(o, e.currentTarget.checked)} />
            {:else if o.type === 'choice' && !o.repeatable}
              <select aria-label={o.flag} value={text(o)} onchange={e => set(o, e.currentTarget.value)}>
                <option value="">{tr('default')}</option>
                {#each o.choices ?? [] as c}<option value={c}>{c}</option>{/each}
              </select>
            {:else if o.repeatable}
              <textarea aria-label={o.flag} rows="2" placeholder={tr('x.onePerLine')} value={text(o)}
                onchange={e => set(o, e.currentTarget.value.split('\n').filter(l => l.trim()))}></textarea>
            {:else}
              <input aria-label={o.flag} type="text" inputmode={o.type === 'number' ? 'numeric' : 'text'} value={text(o)}
                onchange={e => set(o, e.currentTarget.value)} />
              {#if o.type === 'path'}<button class="small" onclick={() => browse(o)}>…</button>{/if}
            {/if}
          </div>
        </div>
      {:else}
        <p class="dim">{tr('x.nothing')}</p>
      {/each}
    </div>
  </div>
{/if}

<style>
  .body { display: flex; gap: 10px; flex: 1; min-height: 0; }
  .sections { display: flex; flex-direction: column; gap: 2px; width: 190px; flex: none; }
  .sections button { text-align: left; background: none; flex: none; white-space: normal; }
  .list { flex: 1; min-width: 0; }
  .opt { display: flex; gap: 12px; padding: 8px 4px; border-bottom: 1px solid var(--line); }
  .opt.set { background: var(--panel2); }
  .name { flex: 1; min-width: 0; }
  .help { font-size: 12px; }
  code { margin-right: 6px; }
  .control { width: 230px; flex: none; display: flex; justify-content: flex-end; align-items: flex-start; gap: 4px; }
  .control > input:not([type='checkbox']), .control > select, .control > textarea { width: 100%; }
</style>
