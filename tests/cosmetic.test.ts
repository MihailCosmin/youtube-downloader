// The Browse tab's cosmetic filter engine (src-tauri/adblock/cosmetic.js) in a jsdom page.
import { readFileSync } from 'node:fs';
import { JSDOM } from 'jsdom';
import { describe, expect, it } from 'vitest';

const ENGINE = readFileSync(new URL('../src-tauri/adblock/cosmetic.js', import.meta.url), 'utf8');

interface Page {
  window: any;
  document: Document;
  messages: any[];
  C: any;
}

function page(body: string, url = 'https://news.example/articles/1?x=1', channel = true): Page {
  const dom = new JSDOM(`<!DOCTYPE html><html><head></head><body>${body}</body></html>`, {
    url,
    runScripts: 'outside-only',
    pretendToBeVisual: true
  });
  const messages: any[] = [];
  if (channel) dom.window.chrome = { webview: { postMessage: (m: string) => messages.push(JSON.parse(m)) } };
  dom.window.eval(ENGINE);
  return { window: dom.window, document: dom.window.document, messages, C: dom.window.__ytdCosmetic };
}

const tick = (ms = 160) => new Promise((r) => setTimeout(r, ms));
const op = (type: string, arg: string) => ({ type, arg });
const hidden = (p: Page, sel: string) => p.window.getComputedStyle(p.document.querySelector(sel)).display === 'none';

describe('cosmetic.js', () => {
  it('adds hiding CSS one rule at a time', () => {
    const p = page('<div class="ad">a</div><div class="ok">b</div>');
    p.C.css('.ad{display:none!important}\n:bogus-pseudo(x){display:none!important}\n.ok{color:red}');
    const style = p.document.querySelector('style[data-ytd]') as HTMLStyleElement;
    expect(style).toBeTruthy();
    // (jsdom keeps the bad rule; a browser drops only that one)
    expect(hidden(p, '.ad')).toBe(true);
    expect(hidden(p, '.ok')).toBe(false);
    expect(p.window.getComputedStyle(p.document.querySelector('.ok')).color).toBe('rgb(255, 0, 0)');
  });

  it('puts the rules back when the page removes the style element', async () => {
    const p = page('<div class="ad">a</div>');
    p.C.css('.ad{display:none!important}');
    p.document.querySelector('style[data-ytd]')!.remove();
    await tick();
    const style = p.document.querySelector('style[data-ytd]') as HTMLStyleElement;
    expect(style?.sheet!.cssRules.length).toBe(1);
  });

  it('runs procedural filters', async () => {
    const p = page(`
      <div class="card" id="c1"><span class="t">Sponsored</span><b>x</b></div>
      <div class="card" id="c2"><span class="t">News</span><b>y</b></div>
      <section id="s1"><div><p class="badge">Ad</p></div></section>
      <section id="s2"><div><p class="other">Ad</p></div></section>
      <a id="l1" href="#" onclick="go()" data-track="1">link</a>
      <div id="r1" class="promo keep">remove me</div>
      <div id="k1" class="tracker x-ad keep">classes</div>
      <div id="st" class="styled">styled</div>
      <div id="attr1" data-ad-slot="top">slot</div>
      <div id="long" class="txt">a long enough text</div><div id="short" class="txt">ab</div>
      <ul id="x"><li class="row">Promoted</li><li class="row">Normal</li></ul>
      <div id="fixed" style="position: fixed">f</div><div id="static">s</div>
    `);
    p.C.procedural([
      { selector: [op('css-selector', '.card'), op('has-text', '/sponsor/i')] },
      { selector: [op('css-selector', '.card'), op('has-text', 'News'), op('css-selector', ' > b')] },
      { selector: [op('css-selector', '.badge'), op('upward', 'section')] },
      { selector: [op('css-selector', '.other'), op('upward', '2')], action: { type: 'style', arg: 'opacity: 0.5 !important' } },
      { selector: [op('css-selector', '#l1')], action: { type: 'remove-attr', arg: 'onclick|data-track' } },
      { selector: [op('css-selector', '.promo')], action: { type: 'remove' } },
      { selector: [op('css-selector', '#k1')], action: { type: 'remove-class', arg: '/^(tracker|x-ad)$/' } },
      { selector: [op('css-selector', 'div'), op('matches-attr', '/^data-ad/="top"')] },
      { selector: [op('css-selector', '.txt'), op('min-text-length', '10')] },
      { selector: [op('xpath', '//li[contains(text(),"Promoted")]')] },
      { selector: [op('css-selector', 'div'), op('matches-css', 'position: fixed')] },
      { selector: [op('matches-path', '/other-page'), op('css-selector', ' #static')] },
      { selector: [op('css-selector', '.styled'), op('unknown-operator', 'x')] }
    ]);
    await tick();
    const $ = (s: string) => p.document.querySelector(s) as HTMLElement;
    expect(hidden(p, '#c1')).toBe(true);
    expect(hidden(p, '#c2')).toBe(false);
    expect(hidden(p, '#c2 > b')).toBe(true);
    expect(hidden(p, '#c2 > span')).toBe(false);
    expect(hidden(p, '#s1')).toBe(true);
    expect(hidden(p, '#s2')).toBe(false);
    expect(p.window.getComputedStyle($('#s2')).opacity).toBe('0.5');
    expect($('#l1').hasAttribute('onclick') || $('#l1').hasAttribute('data-track')).toBe(false);
    expect($('#l1').getAttribute('href')).toBe('#');
    expect($('#r1')).toBeNull();
    expect($('#k1').className).toBe('keep');
    expect(hidden(p, '#attr1')).toBe(true);
    expect(hidden(p, '#long')).toBe(true);
    expect(hidden(p, '#short')).toBe(false);
    expect(hidden(p, '#x > li:first-child')).toBe(true);
    expect(hidden(p, '#x > li:last-child')).toBe(false);
    expect(hidden(p, '#fixed')).toBe(true);
    expect(hidden(p, '#static'), 'matches-path: another page').toBe(false);
    expect(hidden(p, '#st'), 'unknown operators skip the filter').toBe(false);

    // content added later is filtered too
    const card = p.document.createElement('div');
    card.className = 'card';
    card.id = 'c3';
    card.textContent = 'SPONSORED';
    p.document.body.appendChild(card);
    await tick();
    expect(hidden(p, '#c3')).toBe(true);
  });

  it('applies a leading matches-path to the whole document', async () => {
    const p = page('<div class="x">a</div><p class="x">b</p>', 'https://news.example/watch?v=1');
    p.C.procedural([{ selector: [op('matches-path', '/watch'), op('css-selector', ' div.x')] }]);
    await tick();
    expect(hidden(p, 'div.x')).toBe(true);
    expect(hidden(p, 'p.x')).toBe(false);
  });

  it('sends new class names and ids, and hides what the app answers', async () => {
    const p = page('<div class="ad-banner content" id="top-ad">a</div><div class="content">b</div>');
    await tick();
    expect(p.messages.length).toBe(1);
    const m = p.messages[0];
    expect(m.ytd).toBe('cosmetic');
    expect(m.url).toBe('https://news.example/articles/1?x=1');
    expect([...m.classes].sort()).toEqual(['ad-banner', 'content']);
    expect(m.ids).toEqual(['top-ad']);

    p.C.hide(['.ad-banner', '#top-ad']);
    expect(hidden(p, '#top-ad')).toBe(true);

    // only names not sent before
    const more = p.document.createElement('div');
    more.innerHTML = '<span class="content sidebar-ads"></span><i id="late"></i>';
    p.document.body.appendChild(more);
    p.document.querySelector('.content')!.classList.add('changed-class');
    await tick();
    expect(p.messages.length).toBe(2);
    expect([...p.messages[1].classes].sort()).toEqual(['changed-class', 'sidebar-ads']);
    expect(p.messages[1].ids).toEqual(['late']);

    // $generichide: the app switches the lookups off
    p.C.generic(false);
    p.document.body.insertAdjacentHTML('beforeend', '<div class="newer"></div>');
    await tick();
    expect(p.messages.length).toBe(2);
  });

  it('sends nothing without a channel to the app and is installed once', async () => {
    const p = page('<div class="a"></div>', 'https://news.example/', false);
    await tick();
    expect(p.messages.length).toBe(0);
    const C = p.C;
    p.window.eval(ENGINE);
    expect(p.window.__ytdCosmetic).toBe(C);
    expect(() => { p.window.__ytdCosmetic = null; }).toThrow();
    expect(p.window.__ytdCosmetic).toBe(C);
  });
});
