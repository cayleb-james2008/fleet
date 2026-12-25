import assert from 'node:assert/strict';
import { appendFileSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { startStandaloneServer } from '../server_core.mjs';
import { createViewerSignal, VIEWER_TTL_MS, viewerFile } from '../viewer_signal.mjs';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function sandbox(t) {
  const root = mkdtempSync(join(tmpdir(), 'viewer-'));
  const before = process.env.FLEET_OPENCODE_SWARM_ROOT;
  process.env.FLEET_OPENCODE_SWARM_ROOT = root;
  t.after(() => {
    if (before === undefined) delete process.env.FLEET_OPENCODE_SWARM_ROOT;
    else process.env.FLEET_OPENCODE_SWARM_ROOT = before;
    rmSync(root, { recursive: true, force: true });
  });
  return root;
}

test('a signal is active for VIEWER_TTL_MS after the last ask', (t) => {
  const root = sandbox(t);
  t.mock.timers.enable({ apis: ['Date'], now: 1_800_000_000_000 });
  const viewer = createViewerSignal();
  assert.equal(viewer.active(), false);
  viewer.touch();
  assert.equal(viewerFile(), join(root, 'viewer.touch'));
  assert.equal(existsSync(viewerFile()), true);
  t.mock.timers.tick(VIEWER_TTL_MS - 1);
  assert.equal(viewer.active(), true);
  t.mock.timers.tick(1);
  assert.equal(viewer.active(), false);
});

test('health checks do not count; an open stream is scanned only while the page asks', async (t) => {
  const root = sandbox(t);
  const id = 'ses_viewer';
  const swarm = join(root, 'brain', id, '.system_generated', 'swarm');
  mkdirSync(swarm, { recursive: true });
  writeFileSync(join(swarm, 'members.json'), JSON.stringify({ title: 'T', members: { a: { conversation_id: id } } }));
  const server = await startStandaloneServer({ port: 0, appDataDir: root });
  t.after(() => server.close());

  await (await fetch(`${server.url}/api/health`)).text();
  assert.equal(existsSync(join(root, 'viewer.touch')), false);

  t.mock.timers.enable({ apis: ['Date'], now: Date.now() });
  const abort = new AbortController();
  t.after(() => abort.abort());
  const stream = await fetch(`${server.url}/api/swarm/stream?conversationId=${id}`, { signal: abort.signal });
  assert.equal(existsSync(join(root, 'viewer.touch')), true);
  let received = '';
  const reader = stream.body.getReader();
  void (async () => {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      received += Buffer.from(value).toString();
    }
  })().catch(() => {});
  const events = () => received.split('event: swarm').length - 1;
  const post = (seq) => appendFileSync(join(swarm, 'board.jsonl'), `${JSON.stringify({ seq, agent: 'a', text: 'x' })}\n`);
  await sleep(400);
  assert.equal(events(), 1);

  t.mock.timers.tick(VIEWER_TTL_MS + 1); // the page stopped asking (hidden or frozen)
  post(1);
  await sleep(600);
  assert.equal(events(), 1, 'no scanning for a page that asks nothing');

  await (await fetch(`${server.url}/api/swarm?conversationId=${id}`)).text();
  t.mock.timers.tick(2000);
  await sleep(600);
  assert.equal(events(), 2);
});
