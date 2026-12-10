// The queue and the app core against a real yt-dlp and a local HTTP server (no internet).
import { createServer, type Server } from 'node:http';
import { rmSync, statSync } from 'node:fs';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { App } from '../src/lib/engine/app';
import { setBackend } from '../src/lib/engine/backend';
import { nodeBackend } from './nodeBackend';
import { testDir } from './tmp';

const dir = testDir('queue');
const BYTES = Buffer.alloc(300_000, 7);
let server: Server, base = '';

beforeAll(async () => {
  rmSync(dir, { recursive: true, force: true });
  server = createServer((req, res) => {
    if (!req.url!.endsWith('.mp4')) { res.writeHead(404).end(); return; }
    const slow = req.url!.includes('slow');
    res.writeHead(200, { 'content-type': 'video/mp4', 'content-length': BYTES.length });
    if (req.method === 'HEAD') { res.end(); return; }
    if (!slow) { res.end(BYTES); return; }
    let at = 0;
    const timer = setInterval(() => {
      res.write(BYTES.subarray(at, at += 5000));
      if (at >= BYTES.length) { clearInterval(timer); res.end(); }
    }, 100);
    res.on('close', () => clearInterval(timer));
  });
  await new Promise<void>(r => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
  setBackend(nodeBackend(dir));
});
afterAll(() => { server.closeAllConnections(); server.close(); rmSync(dir, { recursive: true, force: true }); });

const until = async (cond: () => boolean, ms = 60_000) => {
  const end = Date.now() + ms;
  while (!cond()) {
    if (Date.now() > end) throw new Error('timeout');
    await new Promise(r => setTimeout(r, 50));
  }
};

describe('queue', () => {
  it('downloads, reports failures, pauses, resumes and persists', async () => {
    const app = new App();
    await app.init();
    app.saveSettings({ jsSolver: false });
    const best = app.preset('video-best');

    const [ok, bad] = app.addUrls([`${base}/a.mp4`, `${base}/missing`], best);
    await until(() => ok.status === 'done' && bad.status === 'failed');
    expect(statSync(ok.filepath).size).toBe(BYTES.length);
    expect(ok.percent).toBe(100);
    expect(bad.error).toMatch(/404/);
    expect(app.history).toHaveLength(1);
    expect(app.addUrls([`${base}/missing`], best)).toHaveLength(1);   // retries the failed job

    expect(app.queue.jobs).toHaveLength(2);
    await until(() => bad.status === 'failed' && bad.attempts === 2);

    const [slow] = app.addUrls([`${base}/slow.mp4`], best);
    await until(() => slow.percent > 5);
    await app.queue.pauseJob(slow.id);
    await until(() => slow.status === 'paused' && app.queue.activeCount === 0);
    app.queue.resumeJob(slow.id);
    await until(() => slow.status === 'done');
    expect(statSync(slow.filepath).size).toBe(BYTES.length);

    await app.flush();
    const again = new App();
    await again.init();
    expect(again.queue.jobs.map(j => j.status)).toContain('done');
    expect(again.history.length).toBeGreaterThanOrEqual(2);
  });
});
