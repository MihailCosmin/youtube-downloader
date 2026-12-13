// Hands a link to the desktop app through the ytdl:// protocol.
const api = globalThis.browser ?? globalThis.chrome;

const PRESETS = [
  ['default', 'Download (default preset)', ''],
  ['video', 'Download video (best)', 'video-best'],
  ['mp3', 'Download audio (MP3)', 'audio-mp3-320']
];

api.runtime.onInstalled.addListener(() => {
  for (const [id, title] of PRESETS) api.contextMenus.create({ id, title, contexts: ['page', 'link', 'video', 'audio'] });
});

function send(tab, url, preset) {
  if (!/^https?:/i.test(url ?? '')) return;
  const link = `ytdl://download?url=${encodeURIComponent(url)}${preset ? `&preset=${preset}` : ''}`;
  // a click on a protocol link from the page itself keeps the tab where it is
  api.scripting.executeScript({ target: { tabId: tab.id }, func: href => { location.href = href; }, args: [link] });
}

api.contextMenus.onClicked.addListener((info, tab) => {
  const preset = PRESETS.find(p => p[0] === info.menuItemId)?.[2] ?? '';
  send(tab, info.linkUrl ?? info.pageUrl, preset);
});
api.action.onClicked.addListener(tab => send(tab, tab.url, ''));
