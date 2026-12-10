// Standalone pane reply path: sendMessageFn posts to the OpenCode prompt API.
import assert from 'node:assert/strict';
import { createOpenCodeSendMessageFn } from '../sidecars/fleet_pane/main.mjs';

const calls = [];
const send = createOpenCodeSendMessageFn({
  fetchFn: async (url, init) => { calls.push({ url, init }); return { ok: true, status: 200 }; },
  getBase: async () => 'http://127.0.0.1:9999',
  getPassword: async () => 'test-only-value',
});

assert.equal(send.sesOnly, true, 'sender declares ses-only capability');
await send('ses_abc123', 'hello agent');
assert.equal(calls.length, 1);
assert.ok(calls[0].url.endsWith('/api/session/ses_abc123/prompt'), 'posts to prompt endpoint');
assert.equal(calls[0].init.method, 'POST');
assert.deepEqual(JSON.parse(calls[0].init.body), { text: 'hello agent' });
assert.ok(String(calls[0].init.headers.Authorization).startsWith('Basic '), 'basic auth header set');

await assert.rejects(() => send('not-an-opencode-session', 'x'), /OpenCode sessions only/);
assert.equal(calls.length, 1, 'unsupported conversation never reaches fetch');

const failing = createOpenCodeSendMessageFn({
  fetchFn: async () => ({ ok: false, status: 503 }),
  getBase: async () => 'http://127.0.0.1:9999',
  getPassword: async () => 'test-only-value',
});
await assert.rejects(() => failing('ses_abc123', 'x'), /503/);

console.log('opencode standalone send: PASS');
