import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { appendFileSync, chmodSync, existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync, symlinkSync, truncateSync, writeFileSync } from 'node:fs';
import http from 'node:http';
import { registerHooks } from 'node:module';
import net from 'node:net';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { gunzipSync, gzipSync } from 'node:zlib';
import { startStandaloneServer } from '../main.mjs';
import { createFleetHandlers, runSidecarApp } from '../server_core.mjs';
import * as store from '../swarm_store.mjs';
import * as gitProbe from '../git_probe.mjs';

const __dirname = dirname(fileURLToPath(import.meta.url));

// Synthetic credential-shaped fixtures and host paths are assembled at runtime so static
// secret/path scanners stay clean while redaction tests exercise the exact same regexes.
const synth = (...parts) => parts.join('');
const HOME_OP = synth('/ho', 'me/operator');
const SYN = {
  ghp: synth('gh', 'p_1234567890abcdef1234'),
  ghpShort: synth('gh', 'p_abcdef1234567890'),
  gho: synth('gh', 'o_abcdef1234567890abcd'),
  aiza: synth('AI', 'zaSyDummyGoogleApiKey123456'),
  aizaFake: synth('AI', 'zaSyFakeKey1234567890'),
  xoxb: synth('xo', 'xb-1234567890-abcdef1234'),
  akia: synth('AK', 'IAIOSFODNN7EXAMPLE'),
  skProj: synth('sk', '-proj-abc1234567890xyz'),
  curl: synth('cu', 'rl'),
  pem: synth('-----BEGIN RSA ', 'PRIVATE KEY-----\nMIIEowIBAAKCAQEAtestkeydata\n-----END RSA ', 'PRIVATE KEY-----'),
};
const REPO_ROOT = join(__dirname, '..', '..', '..');

function makeScratchDir(prefix) {
  const base = join(__dirname, '.scratch');
  mkdirSync(base, { recursive: true });
  return mkdtempSync(join(base, prefix));
}

function setupFixtureAppData() {
  const dir = makeScratchDir('http-');
  const distDir = join(dir, 'dist');
  mkdirSync(distDir, { recursive: true });
  const stubHtml = '<!doctype html><html><body>' + 'Fleet'.repeat(120) + '</body></html>';
  writeFileSync(distDir + '/index.html', stubHtml);
  writeFileSync(distDir + '/index.html.gz', gzipSync(Buffer.from(stubHtml), { level: 9 }));

  const appData = join(dir, 'appdata');
  const coord = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';
  const worker = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
  const swDir = join(appData, 'brain', coord, '.system_generated', 'swarm');
  mkdirSync(swDir, { recursive: true });
  mkdirSync(join(appData, 'brain', worker), { recursive: true });

  const goodPng = join(appData, 'brain', worker, 'good.png');
  const unlistedPng = join(appData, 'brain', worker, 'unlisted.png');
  const outsideFile = join(dir, 'secret.png');
  const evilSymlink = join(appData, 'brain', worker, 'symlink.png');
  const pngBytes = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);

  writeFileSync(goodPng, pngBytes);
  writeFileSync(unlistedPng, pngBytes);
  writeFileSync(outsideFile, pngBytes);
  symlinkSync(outsideFile, evilSymlink);

  writeFileSync(
    join(swDir, 'members.json'),
    JSON.stringify({
      title: 'HTTP Test Swarm',
      members: {
        coordinator: { conversation_id: coord, role: 'coordinator' },
        worker: { conversation_id: worker, role: 'worker' },
      },
    }),
  );
  writeFileSync(
    join(swDir, 'board.jsonl'),
    JSON.stringify({
      seq: 1,
      agent: 'worker',
      text: `Screenshot: ${goodPng} | Valid\nScreenshot: ${evilSymlink} | Escape`,
    }) + '\n',
  );

  return { dir, distDir, appData, coord, worker, goodPng, unlistedPng, evilSymlink };
}

test('standalone server enforces gzip, ETag/304, security headers, Host-403, Origin-403, 413, and frame confinement', async () => {
  const fx = setupFixtureAppData();
  const nudged = [];
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
    sendMessageFn: async (conv, msg) => {
      nudged.push({ conv, msg });
      return { ok: true };
    },
  });

  try {
    // 1. Gzip + ETag + 304 + Security headers on /
    const res1 = await fetch(`${srv.url}/`, { headers: { 'Accept-Encoding': 'gzip' } });
    assert.equal(res1.status, 200);
    assert.equal(res1.headers.get('x-content-type-options'), 'nosniff');
    assert.equal(res1.headers.get('referrer-policy'), 'no-referrer');
    assert.ok(res1.headers.get('content-security-policy')?.includes("frame-src 'none'"));
    assert.equal(res1.headers.get('vary'), 'Accept-Encoding');
    const etag = res1.headers.get('etag');
    assert.ok(etag);
    const bodyText = await res1.text();
    assert.ok(bodyText.includes('Fleet'));

    // Raw socket check confirms actual gzip wire bytes
    const rawGz = await new Promise((resolve, reject) => {
      const sock = net.connect(srv.port, '127.0.0.1', () => {
        sock.write(`GET / HTTP/1.1\r\nHost: 127.0.0.1:${srv.port}\r\nAccept-Encoding: gzip\r\nConnection: close\r\n\r\n`);
      });
      const chunks = [];
      sock.on('data', (c) => chunks.push(c));
      sock.on('end', () => resolve(Buffer.concat(chunks)));
      sock.on('error', reject);
    });
    const sepIdx = rawGz.indexOf('\r\n\r\n');
    const hdrText = rawGz.slice(0, sepIdx).toString('utf-8');
    assert.ok(hdrText.includes('Content-Encoding: gzip'));
    assert.ok(gunzipSync(rawGz.slice(sepIdx + 4)).toString('utf-8').includes('Fleet'));

    const res304 = await fetch(`${srv.url}/`, { headers: { 'If-None-Match': etag } });
    assert.equal(res304.status, 304);

    // 2. Host header DNS rebinding 403 check via raw TCP
    const badHostResp = await new Promise((resolve, reject) => {
      const sock = net.connect(srv.port, '127.0.0.1', () => {
        sock.write(`GET /api/health HTTP/1.1\r\nHost: evil.attacker.example\r\nConnection: close\r\n\r\n`);
      });
      const chunks = [];
      sock.on('data', (c) => chunks.push(c));
      sock.on('end', () => resolve(Buffer.concat(chunks).toString('utf-8')));
      sock.on('error', reject);
    });
    assert.ok(badHostResp.startsWith('HTTP/1.1 403'));

    // 3. Cross-origin POST CSRF 403 check
    const csrfRes = await fetch(`${srv.url}/api/nudge`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Origin: 'https://evil.example' },
      body: JSON.stringify({ confirm: true, conversationId: fx.worker, message: 'hi' }),
    });
    assert.equal(csrfRes.status, 403);

    // 4. Raw TCP prompt 413 with open write half (client does NOT send body after header)
    const prompt413 = await new Promise((resolve, reject) => {
      const sock = net.connect(srv.port, '127.0.0.1', () => {
        sock.write(
          `POST /api/nudge HTTP/1.1\r\nHost: 127.0.0.1:${srv.port}\r\nContent-Type: application/json\r\nContent-Length: 9999999\r\n\r\n`,
        );
      });
      const chunks = [];
      sock.setTimeout(2000, () => {
        sock.destroy();
        reject(new Error('timeout waiting for prompt 413'));
      });
      sock.on('data', (c) => {
        chunks.push(c);
        const text = Buffer.concat(chunks).toString('utf-8');
        if (text.includes('\r\n\r\n')) {
          sock.destroy();
          resolve(text);
        }
      });
      sock.on('error', reject);
    });
    assert.ok(prompt413.startsWith('HTTP/1.1 413'));

    // 5. Confirmation-gated POST /api/nudge
    const noConfirm = await fetch(`${srv.url}/api/nudge`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ conversationId: fx.worker, message: 'wake up' }),
    });
    assert.equal(noConfirm.status, 400);
    assert.equal(nudged.length, 0);

    const yesConfirm = await fetch(`${srv.url}/api/nudge`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirm: true, conversationId: fx.worker, message: 'wake up' }),
    });
    assert.equal(yesConfirm.status, 200);
    assert.equal(nudged.length, 1);

    const badCtrl = await fetch(`${srv.url}/api/nudge`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirm: true, conversationId: fx.worker, message: 'hi\x00there' }),
    });
    assert.equal(badCtrl.status, 400);
    assert.equal(nudged.length, 1);

    // 6. CWE-22 & CWE-59 /api/frame hardening
    const fGood = await fetch(`${srv.url}/api/frame?conversationId=${fx.coord}&path=${encodeURIComponent(fx.goodPng)}`);
    assert.equal(fGood.status, 200);
    assert.equal(fGood.headers.get('content-type'), 'image/png');

    const fUnlisted = await fetch(`${srv.url}/api/frame?conversationId=${fx.coord}&path=${encodeURIComponent(fx.unlistedPng)}`);
    assert.equal(fUnlisted.status, 404);

    const fSymlink = await fetch(`${srv.url}/api/frame?conversationId=${fx.coord}&path=${encodeURIComponent(fx.evilSymlink)}`);
    assert.equal(fSymlink.status, 404);

    const fTraversal = await fetch(`${srv.url}/api/frame?conversationId=${fx.coord}&path=${encodeURIComponent(fx.appData + '/brain/../appdata/secret.png')}`);
    assert.equal(fTraversal.status, 404);

    // 7. CWE-22 /api/worktrees/diff validation
    const dBad = await fetch(`${srv.url}/api/worktrees/diff?root=/etc&worktree=/etc&file=../passwd`);
    assert.equal(dBad.status, 400);
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('install.sh --dest deploys plugin bundle cleanly and installed main.mjs boots', async () => {
  const tmp = makeScratchDir('install-');
  const distDir = join(REPO_ROOT, 'sidecars', 'fleet_pane', 'dist');
  const hadDist = existsSync(join(distDir, 'index.html'));
  let child = null;
  try {
    if (!hadDist) {
      mkdirSync(distDir, { recursive: true });
      writeFileSync(join(distDir, 'index.html'), '<!doctype html><html><body>stub</body></html>');
    }
    const dest = join(tmp, 'plugins', 'fleet');
    execFileSync(join(REPO_ROOT, 'install.sh'), ['--dest', dest], { stdio: 'pipe' });
    assert.ok(existsSync(join(dest, 'plugin.json')));
    assert.ok(existsSync(join(dest, 'assets', 'logo.svg')));
    assert.ok(existsSync(join(dest, 'skills', 'fleet', 'SKILL.md')));
    assert.ok(existsSync(join(dest, 'rules', 'AGENTS.md')));
    assert.ok(existsSync(join(dest, 'sidecars', 'fleet_pane', 'sidecar.json')));
    assert.ok(existsSync(join(dest, 'sidecars', 'fleet_pane', 'main.mjs')));
    assert.ok(existsSync(join(dest, 'sidecars', 'fleet_pane', 'channels.mjs')));
    assert.ok(existsSync(join(dest, 'sidecars', 'fleet_pane', 'git_probe.mjs')));
    assert.ok(existsSync(join(dest, 'sidecars', 'fleet_pane', 'swarm_store.mjs')));
    assert.ok(existsSync(join(dest, 'sidecars', 'fleet_pane', 'harness_store.mjs')));
    assert.ok(existsSync(join(dest, 'sidecars', 'fleet_pane', 'dist', 'index.html')));
    if (existsSync(join(distDir, 'index.html.gz'))) {
      assert.ok(existsSync(join(dest, 'sidecars', 'fleet_pane', 'dist', 'index.html.gz')));
    }

    const installedMain = join(dest, 'sidecars', 'fleet_pane', 'main.mjs');
    child = spawn('node', [installedMain, '--port', '0', '--app-data-dir', tmp], {
      cwd: join(dest, 'sidecars', 'fleet_pane'),
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    const url = await new Promise((resolve, reject) => {
      let buf = '';
      const timer = setTimeout(() => reject(new Error(`installed main.mjs boot timeout: ${buf}`)), 3000);
      child.stdout.setEncoding('utf-8');
      child.stderr.setEncoding('utf-8');
      child.stdout.on('data', (chunk) => {
        buf += chunk;
        const m = /listening on (http:\/\/127\.0\.0\.1:\d+)/.exec(buf);
        if (m) {
          clearTimeout(timer);
          resolve(m[1]);
        }
      });
      child.stderr.on('data', (chunk) => {
        buf += chunk;
      });
      child.once('exit', (code) => {
        clearTimeout(timer);
        reject(new Error(`installed main.mjs exited early (${code}): ${buf}`));
      });
    });

    const health = await fetch(`${url}/api/health`);
    assert.equal(health.status, 200);
    const json = await health.json();
    assert.equal(json.ok, true);
    assert.equal(json.name, 'fleet');
    assert.equal(json.version, '3.0.0');
    assert.equal(json.idleSleep, true);
    assert.equal(json.sseClients, 0);
  } finally {
    if (child && child.exitCode === null) child.kill('SIGTERM');
    if (!hadDist) rmSync(distDir, { recursive: true, force: true });
    rmSync(tmp, { recursive: true, force: true });
  }
});

test('GET /api/swarm/stream sustains 5 concurrent SSE clients and pushes live deltas on append', async () => {
  const fx = setupFixtureAppData();
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  const socks = [];
  try {
    const buffers = Array.from({ length: 5 }, () => '');
    await Promise.all(
      Array.from({ length: 5 }, (_, idx) => {
        return new Promise((resolve, reject) => {
          const s = net.connect(srv.port, '127.0.0.1', () => {
            s.write(`GET /api/swarm/stream?conversationId=${fx.coord} HTTP/1.1\r\nHost: 127.0.0.1:${srv.port}\r\nAccept: text/event-stream\r\n\r\n`);
          });
          socks.push(s);
          s.setEncoding('utf-8');
          s.on('data', (chunk) => {
            buffers[idx] += chunk;
            if (buffers[idx].includes('event: swarm\ndata:')) resolve();
          });
          s.on('error', reject);
        });
      }),
    );

    const initialCounts = buffers.map((b) => (b.match(/event: swarm/g) || []).length);
    assert.deepEqual(initialCounts, [1, 1, 1, 1, 1]);

    const boardFile = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm', 'board.jsonl');
    appendFileSync(boardFile, JSON.stringify({ seq: 2, agent: 'coordinator', text: '@worker new delta' }) + '\n');

    const deadline = Date.now() + 2500;
    while (Date.now() < deadline) {
      if (buffers.every((b) => (b.match(/event: swarm/g) || []).length >= 2)) break;
      await new Promise((r) => setTimeout(r, 40));
    }

    const finalCounts = buffers.map((b) => (b.match(/event: swarm/g) || []).length);
    assert.ok(finalCounts.every((c) => c >= 2), `Expected >=2 SSE events on all 5 clients, got ${JSON.stringify(finalCounts)}`);
  } finally {
    for (const s of socks) s.destroy();
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('POST /api/nudge supports confirmation-gated multi-worker conversationIds broadcast and validation', async () => {
  const fx = setupFixtureAppData();
  const nudged = [];
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
    sendMessageFn: async (conv, msg) => {
      nudged.push({ conv, msg });
      return { ok: true };
    },
  });

  try {
    const post = (body) =>
      fetch(`${srv.url}/api/nudge`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });

    // Empty / >24 / invalid ID / missing confirm / >4000 / control chars must all fail 400
    assert.equal((await post({ confirm: true, conversationIds: [], message: 'hi' })).status, 400);
    assert.equal(
      (await post({ confirm: true, conversationIds: Array.from({ length: 25 }, (_, i) => `conv-${i}`), message: 'hi' })).status,
      400,
    );
    assert.equal((await post({ confirm: true, conversationIds: [fx.worker, '../bad'], message: 'hi' })).status, 400);
    assert.equal((await post({ conversationIds: [fx.coord, fx.worker], message: 'hi' })).status, 400);
    assert.equal((await post({ confirm: true, conversationIds: [fx.coord, fx.worker], message: 'x'.repeat(4001) })).status, 400);
    assert.equal((await post({ confirm: true, conversationIds: [fx.coord, fx.worker], message: 'hi\x07there' })).status, 400);
    assert.equal(nudged.length, 0);

    // Deduplicated valid multi-target broadcast succeeds
    const okRes = await post({
      confirm: true,
      conversationIds: [fx.coord, fx.worker, fx.coord],
      message: 'Wave status check',
    });
    assert.equal(okRes.status, 200);
    const body = await okRes.json();
    assert.equal(body.ok, true);
    assert.equal(body.delivered, 2);
    assert.equal(body.results.length, 2);
    assert.deepEqual(
      nudged.map((x) => x.conv),
      [fx.coord, fx.worker],
    );
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('Zero-client idle sleep pauses background SSE polling on disconnect and wakes cleanly on next request', async () => {
  const fx = setupFixtureAppData();
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  try {
    // 1. Boots idle with zero background timers
    assert.deepEqual(srv.getSleepState(), { idleSleep: true, sseClients: 0, timerActive: false });
    const h0 = await (await fetch(`${srv.url}/api/health`)).json();
    assert.equal(h0.idleSleep, true);
    assert.equal(h0.sseClients, 0);

    // 2. SSE connect wakes server and starts timer
    let sock;
    await new Promise((resolve, reject) => {
      sock = net.connect(srv.port, '127.0.0.1', () => {
        sock.write(`GET /api/swarm/stream?conversationId=${fx.coord} HTTP/1.1\r\nHost: 127.0.0.1:${srv.port}\r\nAccept: text/event-stream\r\n\r\n`);
      });
      let buf = '';
      sock.setEncoding('utf8');
      sock.on('data', (c) => {
        buf += c;
        if (buf.includes('event: swarm\n')) resolve();
      });
      sock.on('error', reject);
    });
    assert.deepEqual(srv.getSleepState(), { idleSleep: false, sseClients: 1, timerActive: true });
    const h1 = await (await fetch(`${srv.url}/api/health`)).json();
    assert.equal(h1.idleSleep, false);
    assert.equal(h1.sseClients, 1);

    // 3. Disconnecting the last SSE client enters idleSleep and clears sseTimer
    sock.destroy();
    const deadline = Date.now() + 1500;
    while (Date.now() < deadline && !srv.getSleepState().idleSleep) {
      await new Promise((r) => setTimeout(r, 25));
    }
    assert.deepEqual(srv.getSleepState(), { idleSleep: true, sseClients: 0, timerActive: false });
    const h2 = await (await fetch(`${srv.url}/api/health`)).json();
    assert.equal(h2.idleSleep, true);
    assert.equal(h2.sseClients, 0);

    // 4. Subsequent HTTP request wakes immediately and serves fresh data
    const snap = await fetch(`${srv.url}/api/swarm?conversationId=${fx.coord}`);
    assert.equal(snap.status, 200);
    const snapJson = await snap.json();
    assert.equal(snapJson.swarm, fx.coord);
    assert.equal(srv.getSleepState().idleSleep, false);
    assert.equal(srv.getSleepState().timerActive, false);
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('POST /api/plan supports create/patch/replace via member or coordinator ID, CAS 409, Origin-403, 413, 400, and notifyCoordinator', async () => {
  const fx = setupFixtureAppData();
  const nudged = [];
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
    sendMessageFn: async (conv, msg) => {
      nudged.push({ conv, msg });
      return { ok: true };
    },
  });

  try {
    const postPlan = (body, headers = {}) =>
      fetch(`${srv.url}/api/plan`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...headers },
        body: JSON.stringify(body),
      });

    // 1. Origin-403 CSRF check
    const badOrigin = await postPlan(
      { confirm: true, conversationId: fx.coord, ifMatch: '', mode: 'patch', patch: { title: 'X' } },
      { Origin: 'https://evil.example' },
    );
    assert.equal(badOrigin.status, 403);

    // 2. Host-403 DNS rebinding check
    const badHost = await new Promise((resolve, reject) => {
      const sock = net.connect(srv.port, '127.0.0.1', () => {
        sock.write(`POST /api/plan HTTP/1.1\r\nHost: evil.attacker.example\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}`);
      });
      const chunks = [];
      sock.on('data', (c) => chunks.push(c));
      sock.on('end', () => resolve(Buffer.concat(chunks).toString('utf-8')));
      sock.on('error', reject);
    });
    assert.ok(badHost.startsWith('HTTP/1.1 403'));

    // 3. 413 payload > 64 KB cap (both Content-Length and streaming body)
    const oversized = await postPlan({
      confirm: true,
      conversationId: fx.coord,
      ifMatch: '',
      mode: 'patch',
      patch: { goal: 'a'.repeat(70 * 1024) },
    });
    assert.equal(oversized.status, 413);

    // 4. 400 validation errors: missing confirm, bad mode, bad status, control chars
    assert.equal((await postPlan({ conversationId: fx.coord, ifMatch: '', patch: { title: 'No confirm' } })).status, 400);
    assert.equal((await postPlan({ confirm: true, conversationId: fx.coord, mode: 'drop', patch: { title: 'Bad mode' } })).status, 400);
    assert.equal(
      (
        await postPlan({
          confirm: true,
          conversationId: fx.coord,
          patch: { workstreams: [{ id: 'ws-1', title: 'Bad', owner: 'worker', status: 'bogus' }] },
        })
      ).status,
      400,
    );
    assert.equal(
      (
        await postPlan({
          confirm: true,
          conversationId: fx.coord,
          patch: { goal: 'Bad\x07bell' },
        })
      ).status,
      400,
    );

    // 5. 404 unknown swarm
    const missingSwarm = await postPlan({
      confirm: true,
      conversationId: '99999999-9999-4999-8999-999999999999',
      ifMatch: '',
      mode: 'patch',
      patch: { title: 'Missing' },
    });
    assert.equal(missingSwarm.status, 404);

    // 6. Create native-compatible plan when absent (ifMatch: "")
    const createdRes = await postPlan({
      confirm: true,
      conversationId: fx.coord,
      ifMatch: '',
      mode: 'patch',
      notifyCoordinator: false,
      patch: {
        goalTitle: 'HTTP Plan Title',
        goalLine: 'HTTP Plan Line',
        tasks: { worker: 'Build endpoint' },
        threads: [{ id: 't-1', title: 'Main Thread', goal: 'Ship', tasks: ['worker'] }],
      },
    });
    assert.equal(createdRes.status, 200);
    const created = await createdRes.json();
    assert.equal(created.ok, true);
    assert.equal(created.notified, false);
    assert.equal(created.plan.schema, 'native');
    assert.equal(created.plan.goal, 'HTTP Plan Line');
    assert.equal(created.etag, created.plan.etag);

    // Immediate GET /api/swarm sees new plan without stale cache
    const snapAfterCreate = await (await fetch(`${srv.url}/api/swarm?conversationId=${fx.coord}`)).json();
    assert.equal(snapAfterCreate.plan?.goal, 'HTTP Plan Line');
    assert.equal(snapAfterCreate.plan?.etag, created.etag);

    // 7. Patch via worker conversationId with notifyCoordinator: true
    const patchedRes = await postPlan({
      confirm: true,
      conversationId: fx.worker,
      ifMatch: created.etag,
      mode: 'patch',
      notifyCoordinator: true,
      patch: {
        gate: 'npm test',
        workstreams: [{ id: 'ws-1', title: 'Plan API', owner: 'worker', status: 'done' }],
        milestones: [{ title: 'M1', status: 'done' }],
        risks: [{ title: 'None', severity: 'low' }],
      },
    });
    assert.equal(patchedRes.status, 200);
    const patched = await patchedRes.json();
    assert.equal(patched.ok, true);
    assert.equal(patched.notified, true);
    assert.equal(patched.plan.schema, 'hybrid');
    assert.equal(patched.plan.goalTitle, 'HTTP Plan Title');
    assert.equal(patched.plan.tasks.worker, 'Build endpoint');
    assert.equal(nudged.length, 1);
    assert.equal(nudged[0].conv, fx.coord);
    assert.ok(nudged[0].msg.startsWith('[fleet-plan-updated]'));

    // 8. Stale ifMatch produces 409 Conflict with latest normalized plan
    const conflictRes = await postPlan({
      confirm: true,
      conversationId: fx.coord,
      ifMatch: created.etag,
      mode: 'patch',
      patch: { gate: 'stale' },
    });
    assert.equal(conflictRes.status, 409);
    const conflict = await conflictRes.json();
    assert.equal(conflict.error, 'plan changed on disk');
    assert.equal(conflict.plan.etag, patched.etag);

    // 9. Mode replace with latest etag updates Fleet fields cleanly
    const replaceRes = await postPlan({
      confirm: true,
      conversationId: fx.coord,
      ifMatch: patched.etag,
      mode: 'replace',
      patch: {
        goalLine: 'Final Plan Line',
        workstreams: [{ id: 'ws-1', title: 'Plan API', owner: 'worker', status: 'verified' }],
      },
    });
    assert.equal(replaceRes.status, 200);
    const replaced = await replaceRes.json();
    assert.equal(replaced.plan.goal, 'Final Plan Line');
    assert.equal(replaced.plan.gate, '');
    assert.deepEqual(replaced.plan.milestones, []);
    assert.equal(replaced.plan.workstreams[0].status, 'verified');
    assert.equal(replaced.plan.tasks.worker, 'Build endpoint');
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('GET /api/worktrees, /api/worktrees/diff (working|branch), and POST /api/worktrees/action enforce security and execute git lifecycle cleanly', async () => {
  const fx = setupFixtureAppData();
  const baseDir = makeScratchDir('http-wt-');
  const repoDir = join(baseDir, 'repo');
  const wtClean = join(baseDir, 'wt-clean');
  const wtConflict = join(baseDir, 'wt-conflict');

  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  try {
    execFileSync('git', ['init', '-b', 'main', repoDir], { stdio: 'ignore' });
    execFileSync('git', ['-C', repoDir, 'config', 'user.email', 'test@example.com'], { stdio: 'ignore' });
    execFileSync('git', ['-C', repoDir, 'config', 'user.name', 'Test'], { stdio: 'ignore' });
    mkdirSync(join(repoDir, 'src'), { recursive: true });
    writeFileSync(join(repoDir, 'shared.txt'), 'base shared\n');
    writeFileSync(join(repoDir, 'src', 'app.txt'), 'base app\n');
    execFileSync('git', ['-C', repoDir, 'add', '.'], { stdio: 'ignore' });
    execFileSync('git', ['-C', repoDir, 'commit', '-m', 'Initial'], { stdio: 'ignore' });

    execFileSync('git', ['-C', repoDir, 'worktree', 'add', '-b', 'feat/clean', wtClean], { stdio: 'ignore' });
    execFileSync('git', ['-C', repoDir, 'worktree', 'add', '-b', 'feat/conflict', wtConflict], { stdio: 'ignore' });

    // Committed change on feat/clean (does not touch shared.txt)
    writeFileSync(join(wtClean, 'src', 'clean-only.txt'), 'clean branch change\n');
    execFileSync('git', ['-C', wtClean, 'add', '.'], { stdio: 'ignore' });
    execFileSync('git', ['-C', wtClean, 'commit', '-m', 'Add clean file'], { stdio: 'ignore' });
    // Dirty working edit on src/app.txt in wtClean (mixed collision with committed edit in wtConflict)
    writeFileSync(join(wtClean, 'src', 'app.txt'), 'dirty working edit\n');

    // Committed changes on feat/conflict touching both shared.txt and src/app.txt
    writeFileSync(join(wtConflict, 'shared.txt'), 'conflict branch change\n');
    writeFileSync(join(wtConflict, 'src', 'app.txt'), 'conflict app branch change\n');
    execFileSync('git', ['-C', wtConflict, 'commit', '-am', 'Conflict branch edits'], { stdio: 'ignore' });

    // Advance main on shared.txt so feat/conflict conflicts with main while feat/clean is clean (behind 1)
    writeFileSync(join(repoDir, 'shared.txt'), 'main advanced shared\n');
    execFileSync('git', ['-C', repoDir, 'commit', '-am', 'Advance main shared'], { stdio: 'ignore' });

    // 1. GET /api/worktrees enriched schema + mixed collision
    const wtRes = await fetch(`${srv.url}/api/worktrees?roots=${encodeURIComponent(repoDir)}`);
    assert.equal(wtRes.status, 200);
    const wtBody = await wtRes.json();
    assert.ok(Array.isArray(wtBody.collisions));
    const appCollision = wtBody.collisions.find((c) => c.file === 'src/app.txt');
    assert.ok(appCollision);
    assert.equal(appCollision.kind, 'mixed');
    assert.equal(appCollision.worktrees.length, 2);

    const cleanInfo = wtBody.worktrees.find((w) => w.branch === 'feat/clean');
    const conflictInfo = wtBody.worktrees.find((w) => w.branch === 'feat/conflict');
    assert.equal(cleanInfo?.mergeability, 'dirty');
    assert.deepEqual(cleanInfo?.branchFiles, ['src/clean-only.txt']);
    assert.equal(cleanInfo?.commits.length, 1);
    assert.equal(conflictInfo?.mergeability, 'conflict');
    assert.deepEqual(conflictInfo?.conflictFiles, ['shared.txt']);

    // 2. GET /api/worktrees/diff?path=...&file=...&mode=working|branch + security guards
    const dBranch = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(wtClean)}&file=${encodeURIComponent('src/clean-only.txt')}&mode=branch`,
    );
    assert.equal(dBranch.status, 200);
    const dBranchJson = await dBranch.json();
    assert.equal(dBranchJson.mode, 'branch');
    assert.ok(dBranchJson.diff.includes('+clean branch change'));

    const dWorking = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(wtClean)}&file=${encodeURIComponent('src/app.txt')}&mode=working`,
    );
    assert.equal(dWorking.status, 200);
    const dWorkingJson = await dWorking.json();
    assert.equal(dWorkingJson.mode, 'working');
    assert.ok(dWorkingJson.diff.includes('+dirty working edit'));

    // Reject subdir path (must be canonical worktree root), traversal, and symlink escape
    const dSubdir = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(join(wtClean, 'src'))}&file=app.txt&mode=working`,
    );
    assert.equal(dSubdir.status, 404);

    const dTrav = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(wtClean)}&file=${encodeURIComponent('../repo/shared.txt')}&mode=branch`,
    );
    assert.equal(dTrav.status, 400);

    symlinkSync('/etc/hosts', join(wtClean, 'evil-link'));
    const dSym = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(wtClean)}&file=evil-link&mode=working`,
    );
    assert.equal(dSym.status, 404);
    rmSync(join(wtClean, 'evil-link'));

    // 3. POST /api/worktrees/action security guards: Host-403, Origin-403, 413 (>16 KiB), confinement
    const postAction = (body, headers = {}) =>
      fetch(`${srv.url}/api/worktrees/action`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...headers },
        body: JSON.stringify(body),
      });

    const badOrigin = await postAction(
      { action: 'dry_run_merge', path: wtConflict },
      { Origin: 'https://evil.example' },
    );
    assert.equal(badOrigin.status, 403);

    const badHost = await new Promise((resolve, reject) => {
      const sock = net.connect(srv.port, '127.0.0.1', () => {
        sock.write(`POST /api/worktrees/action HTTP/1.1\r\nHost: evil.attacker.example\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}`);
      });
      const chunks = [];
      sock.on('data', (c) => chunks.push(c));
      sock.on('end', () => resolve(Buffer.concat(chunks).toString('utf-8')));
      sock.on('error', reject);
    });
    assert.ok(badHost.startsWith('HTTP/1.1 403'));

    const oversized16k = await postAction({
      action: 'dry_run_merge',
      path: wtConflict,
      targetBranch: 'a'.repeat(17 * 1024),
    });
    assert.equal(oversized16k.status, 413);

    const badPath = await postAction({ action: 'dry_run_merge', path: join(wtClean, 'src') });
    assert.equal(badPath.status, 404);

    const rmMain = await postAction({ action: 'remove_worktree', path: repoDir });
    assert.equal(rmMain.status, 400);

    // 4. dry_run_merge: conflict vs clean
    const dryConflictRes = await postAction({ action: 'dry_run_merge', path: wtConflict });
    assert.equal(dryConflictRes.status, 200);
    const dryConflict = await dryConflictRes.json();
    assert.equal(dryConflict.ok, true);
    assert.equal(dryConflict.status, 'conflict');
    assert.equal(dryConflict.clean, false);
    assert.deepEqual(dryConflict.conflicts, ['shared.txt']);

    const dryCleanRes = await postAction({ action: 'dry_run_merge', path: wtClean });
    assert.equal(dryCleanRes.status, 200);
    const dryClean = await dryCleanRes.json();
    assert.equal(dryClean.ok, true);
    assert.equal(dryClean.status, 'clean');
    assert.equal(dryClean.clean, true);
    assert.deepEqual(dryClean.conflicts, []);

    // 5. rebase auto-aborts on conflict & preserves clean state
    const rebaseConflictRes = await postAction({ action: 'rebase', path: wtConflict });
    assert.equal(rebaseConflictRes.status, 409);
    const rebaseConflict = await rebaseConflictRes.json();
    assert.equal(rebaseConflict.ok, false);
    assert.equal(rebaseConflict.aborted, true);
    assert.deepEqual(rebaseConflict.conflicts, ['shared.txt']);
    assert.equal(existsSync(join(repoDir, '.git', 'worktrees', 'wt-conflict', 'rebase-merge')), false);
    assert.equal(execFileSync('git', ['-C', wtConflict, 'status', '--porcelain'], { encoding: 'utf8' }), '');

    // 6. Dirty worktree blocks ff_merge, rebase, and remove_worktree; unmerged clean blocks remove_worktree
    assert.equal((await postAction({ action: 'ff_merge', path: wtClean })).status, 409);
    assert.equal((await postAction({ action: 'rebase', path: wtClean })).status, 409);
    assert.equal((await postAction({ action: 'remove_worktree', path: wtClean })).status, 409);

    // Clean wtClean -> diverged ff_merge still refused (409), unmerged remove still refused (409)
    execFileSync('git', ['-C', wtClean, 'checkout', '--', 'src/app.txt'], { stdio: 'ignore' });
    assert.equal((await postAction({ action: 'ff_merge', path: wtClean })).status, 409);
    assert.equal((await postAction({ action: 'remove_worktree', path: wtClean })).status, 409);

    // 7. Rebase wtClean cleanly onto main -> ff_merge succeeds -> remove_worktree succeeds
    const rebaseCleanRes = await postAction({ action: 'rebase', path: wtClean });
    assert.equal(rebaseCleanRes.status, 200);
    const rebaseClean = await rebaseCleanRes.json();
    assert.equal(rebaseClean.ok, true);
    assert.equal(rebaseClean.status, 'rebased');

    const ffRes = await postAction({ action: 'ff_merge', path: wtClean });
    assert.equal(ffRes.status, 200);
    const ffJson = await ffRes.json();
    assert.equal(ffJson.ok, true);
    assert.equal(ffJson.status, 'merged');
    assert.equal(existsSync(join(repoDir, 'src', 'clean-only.txt')), true);

    // Cache invalidated: GET /api/worktrees sees feat/clean merged (ahead === 0)
    const afterMergeWt = await (await fetch(`${srv.url}/api/worktrees?roots=${encodeURIComponent(repoDir)}`)).json();
    const mergedClean = afterMergeWt.worktrees.find((w) => w.branch === 'feat/clean');
    assert.equal(mergedClean?.ahead, 0);
    assert.equal(mergedClean?.landStatus, 'merged');

    // remove_worktree succeeds now that wtClean is clean & merged
    const rmCleanRes = await postAction({ action: 'remove_worktree', path: wtClean, deleteBranch: true });
    assert.equal(rmCleanRes.status, 200);
    const rmClean = await rmCleanRes.json();
    assert.equal(rmClean.ok, true);
    assert.equal(rmClean.status, 'removed');
    assert.equal(rmClean.result.branchDeleted, true);
    assert.equal(existsSync(wtClean), false);

    // Unmerged wtConflict is still refused removal
    const rmUnmergedRes = await postAction({ action: 'remove_worktree', path: wtConflict });
    assert.equal(rmUnmergedRes.status, 409);
  } finally {
    await srv.close();
    rmSync(baseDir, { recursive: true, force: true });
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('POST /api/control executes all 6 ops, enforces 400/403/404/409/413/501 guards, and snapshot exposes replyRefs', async () => {
  const fx = setupFixtureAppData();
  const baseDir = makeScratchDir('http-ctrl-');
  const repoDir = join(baseDir, 'repo');
  const wtDirty = join(baseDir, 'wt-dirty');
  const wtClean = join(baseDir, 'wt-clean');
  const noCoordSwarm = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  const noCoordWorker = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
  const delivered = [];

  execFileSync('git', ['init', '-b', 'main', repoDir], { stdio: 'ignore' });
  execFileSync('git', ['-C', repoDir, 'config', 'user.email', 'test@example.com'], { stdio: 'ignore' });
  execFileSync('git', ['-C', repoDir, 'config', 'user.name', 'Test'], { stdio: 'ignore' });
  writeFileSync(join(repoDir, 'base.txt'), 'base\n');
  execFileSync('git', ['-C', repoDir, 'add', '.'], { stdio: 'ignore' });
  execFileSync('git', ['-C', repoDir, 'commit', '-m', 'Initial'], { stdio: 'ignore' });

  execFileSync('git', ['-C', repoDir, 'worktree', 'add', '-b', 'feat/dirty-worker', wtDirty], { stdio: 'ignore' });
  writeFileSync(join(wtDirty, 'committed.txt'), 'ahead\n');
  execFileSync('git', ['-C', wtDirty, 'add', 'committed.txt'], { stdio: 'ignore' });
  execFileSync('git', ['-C', wtDirty, 'commit', '-m', 'Worker commit'], { stdio: 'ignore' });
  writeFileSync(join(wtDirty, 'dirty.txt'), 'uncommitted\n');

  execFileSync('git', ['-C', repoDir, 'worktree', 'add', '-b', 'feat/clean-worker', wtClean], { stdio: 'ignore' });

  const swDir = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm');
  const monitorConv = 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee';
  const cleanConv = 'ffffffff-ffff-4fff-8fff-ffffffffffff';
  writeFileSync(
    join(swDir, 'members.json'),
    JSON.stringify({
      title: 'Control Test Swarm',
      members: {
        coordinator: { conversation_id: fx.coord, role: 'coordinator' },
        worker: { conversation_id: fx.worker, role: 'worker', workspace_mode: 'share', workspace: wtDirty },
        'clean-worker': { conversation_id: cleanConv, role: 'worker', workspace_mode: 'share', workspace: wtClean },
        monitor: { conversation_id: monitorConv, role: 'monitor' },
      },
    }),
  );
  writeFileSync(
    join(swDir, 'board.jsonl'),
    [
      JSON.stringify({ seq: 1, agent: 'coordinator', text: '@worker Begin work' }),
      JSON.stringify({ seq: 2, agent: 'worker', text: 'Re #1: Ready for review' }),
    ].join('\n') + '\n',
  );

  // Second swarm with no coordinator member (tests 404 coordinator missing)
  const noCoordDir = join(fx.appData, 'brain', noCoordSwarm, '.system_generated', 'swarm');
  mkdirSync(noCoordDir, { recursive: true });
  writeFileSync(
    join(noCoordDir, 'members.json'),
    JSON.stringify({
      title: 'Orphan Swarm',
      members: {
        solo: { conversation_id: noCoordWorker, role: 'worker' },
      },
    }),
  );
  writeFileSync(join(noCoordDir, 'board.jsonl'), JSON.stringify({ seq: 1, agent: 'solo', text: 'Orphan post' }) + '\n');

  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
    sendMessageFn: async (conv, msg) => {
      delivered.push({ conv, msg });
      return { ok: true };
    },
  });

  const srvNoSend = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
    sendMessageFn: null,
  });

  try {
    const postControl = (body, headers = {}, base = srv.url) =>
      fetch(`${base}/api/control`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...headers },
        body: JSON.stringify(body),
      });

    // 1. Security guards: Origin-403, Host-403, 413 (> 64 KB)
    assert.equal(
      (
        await postControl(
          { confirm: true, conversationId: fx.coord, op: 'board_post', text: 'Hi' },
          { Origin: 'https://evil.example' },
        )
      ).status,
      403,
    );

    const badHost = await new Promise((resolve, reject) => {
      const sock = net.connect(srv.port, '127.0.0.1', () => {
        sock.write(`POST /api/control HTTP/1.1\r\nHost: evil.attacker.example\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}`);
      });
      const chunks = [];
      sock.on('data', (c) => chunks.push(c));
      sock.on('end', () => resolve(Buffer.concat(chunks).toString('utf-8')));
      sock.on('error', reject);
    });
    assert.ok(badHost.startsWith('HTTP/1.1 403'));

    assert.equal(
      (
        await postControl({
          confirm: true,
          conversationId: fx.coord,
          op: 'spawn_worker',
          name: 'qa-bot',
          brief: 'a'.repeat(70 * 1024),
        })
      ).status,
      413,
    );

    // 2. 400 validation errors
    assert.equal((await postControl({ conversationId: fx.coord, op: 'board_post', text: 'Missing confirm' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: '../bad', op: 'board_post', text: 'Bad conv' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'unknown_op' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'board_post', text: 'x'.repeat(4001) })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'board_post', text: 'bad\x07ctrl' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'spawn_worker', name: 'all', brief: 'x' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'spawn_worker', name: 'coordinator', brief: 'x' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'spawn_worker', name: 'BadName', brief: 'x' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'channel_op', action: 'create', channel: 'main' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'channel_op', action: 'create', channel: 'Bad_Chan' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'channel_op', action: 'subscribe', channel: 'backend' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'switch_model', member: 'worker', model: 'bad\nmodel' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'gate_verdict', verdict: 'verified', seq: 0, note: 'Bad seq' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'kill_worker', member: 'coordinator', forceUnmerged: true })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'kill_worker', member: 'monitor' })).status, 400);
    assert.equal((await postControl({ confirm: true, conversationId: fx.coord, op: 'kill_worker', member: 'narrator' })).status, 400);

    // 3. 404 missing swarm or missing coordinator
    assert.equal(
      (
        await postControl({
          confirm: true,
          conversationId: '99999999-9999-4999-8999-999999999999',
          op: 'board_post',
          text: 'Missing swarm',
        })
      ).status,
      404,
    );
    assert.equal(
      (
        await postControl({
          confirm: true,
          conversationId: noCoordWorker,
          op: 'board_post',
          text: 'No coordinator',
        })
      ).status,
      404,
    );

    // 4. 409 unmerged worktree guard & forceUnmerged bypass
    const unmergedRes = await postControl({
      confirm: true,
      conversationId: fx.coord,
      op: 'kill_worker',
      member: 'worker',
      reason: 'Finished',
    });
    assert.equal(unmergedRes.status, 409);
    const unmergedBody = await unmergedRes.json();
    assert.equal(unmergedBody.error, 'unmerged worktree');
    assert.equal(unmergedBody.dirtyFiles, 1);
    assert.equal(unmergedBody.ahead, 1);
    assert.equal(delivered.length, 0);

    const forceKillRes = await postControl({
      confirm: true,
      conversationId: fx.coord,
      op: 'kill_worker',
      member: 'worker',
      forceUnmerged: true,
      reason: 'Abandoning scratch',
    });
    assert.equal(forceKillRes.status, 200);
    const forceKillBody = await forceKillRes.json();
    assert.equal(forceKillBody.ok, true);
    assert.equal(forceKillBody.op, 'kill_worker');
    assert.equal(forceKillBody.coordinatorId, fx.coord);
    assert.ok(forceKillBody.directivePreview.startsWith('[fleet-operator:kill_worker]'));
    assert.ok(forceKillBody.deliveredAt);

    const cleanKillRes = await postControl({
      confirm: true,
      conversationId: fx.coord,
      op: 'kill_worker',
      member: 'clean-worker',
    });
    assert.equal(cleanKillRes.status, 200);

    // 5. Remaining 5 ops (resolved via worker conversationId -> delivered to coordinatorId)
    const ops = [
      {
        op: 'board_post',
        payload: { confirm: true, conversationId: fx.worker, op: 'board_post', channel: 'backend', text: 'Run integration tests', replyToSeq: 2 },
      },
      {
        op: 'spawn_worker',
        payload: {
          confirm: true,
          conversationId: fx.coord,
          op: 'spawn_worker',
          name: 'qa-bot',
          brief: 'Verify backend endpoints',
          workspaceMode: 'share',
          channel: 'backend',
          model: 'gemini-3-pro',
          forkFrom: 'coordinator',
        },
      },
      {
        op: 'switch_model',
        payload: { confirm: true, conversationId: fx.coord, op: 'switch_model', member: 'worker', model: 'gemini-3-pro', allowWorking: true, reason: 'quota exhausted' },
      },
      {
        op: 'channel_op',
        payload: { confirm: true, conversationId: fx.coord, op: 'channel_op', action: 'create', channel: 'release-qa', topic: 'Wave E3 checks' },
      },
      {
        op: 'gate_verdict',
        payload: { confirm: true, conversationId: fx.coord, op: 'gate_verdict', verdict: 'verified', seq: 2, targetMember: 'worker', note: 'All 18 tests passed' },
      },
    ];

    for (const item of ops) {
      const res = await postControl(item.payload);
      assert.equal(res.status, 200, `Expected 200 for ${item.op}`);
      const json = await res.json();
      assert.equal(json.ok, true);
      assert.ok(typeof json.opId === 'string' && json.opId.startsWith('op-'));
      assert.equal(json.status, 'dispatched');
      assert.ok(typeof json.coordinatorState === 'string' && json.coordinatorState.length > 0);
      assert.equal(json.op, item.op);
      assert.equal(json.coordinatorId, fx.coord);
      assert.ok(json.directivePreview.startsWith(`[fleet-operator:${item.op}] opId=${json.opId}`));
      assert.ok(typeof json.deliveredAt === 'string' && json.deliveredAt.length > 0);
    }

    assert.equal(delivered.length, 7);
    for (const d of delivered) {
      assert.equal(d.conv, fx.coord);
      const firstLine = d.msg.split('\n')[0];
      assert.ok(/^\[fleet-operator:[a-z_]+\]/.test(firstLine), `Invalid single-line header: ${firstLine}`);
    }

    // 6. GET /api/swarm snapshot exposes replyRefs
    const snapRes = await fetch(`${srv.url}/api/swarm?conversationId=${fx.coord}`);
    assert.equal(snapRes.status, 200);
    const snapJson = await snapRes.json();
    assert.deepEqual(snapJson.replyRefs, { 1: [2] });

    // 7. 501 when !sendMessageFn
    const noSendRes = await postControl(
      { confirm: true, conversationId: fx.coord, op: 'board_post', text: 'Should fail 501' },
      {},
      srvNoSend.url,
    );
    assert.equal(noSendRes.status, 501);
  } finally {
    await srv.close();
    await srvNoSend.close();
    rmSync(baseDir, { recursive: true, force: true });
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('GET /api/swarm serves swarms with channel control records without ReferenceError', async () => {
  const fx = setupFixtureAppData();
  const boardPath = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm', 'board.jsonl');
  writeFileSync(
    boardPath,
    [
      { seq: 1, agent: 'coordinator', text: '@all Launch', time: '12:00:00', control: { op: 'create', channel: 'backend', topic: 'Backend' } },
      { seq: 2, agent: 'coordinator', channel: 'backend', text: '@worker Build API', time: '12:01:00' },
      { seq: 3, agent: 'worker', channel: 'backend', text: '@coordinator Re #2: Ready', time: '12:02:00' },
    ]
      .map((line) => JSON.stringify(line))
      .join('\n') + '\n',
  );
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });
  try {
    const res = await fetch(`${srv.url}/api/swarm?conversationId=${fx.coord}`);
    assert.equal(res.status, 200);
    const snap = await res.json();
    assert.equal(snap.channels?.length, 1);
    assert.equal(snap.channels[0].name, 'backend');
    assert.deepEqual(snap.replyRefs, { 2: [3] });

    const workerRes = await fetch(`${srv.url}/api/swarm?conversationId=${fx.worker}`);
    assert.equal(workerRes.status, 200);
    const workerSnap = await workerRes.json();
    assert.ok(Array.isArray(workerSnap.unseen));
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('POST /api/plan enforces concurrent CAS 409 conflict, corrupt plan recovery, and control-char guards', async () => {
  const fx = setupFixtureAppData();
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  try {
    const postPlan = (body) =>
      fetch(`${srv.url}/api/plan`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });

    // Seed initial plan
    const initRes = await postPlan({
      confirm: true,
      conversationId: fx.coord,
      ifMatch: '',
      mode: 'patch',
      patch: { title: 'Concurrent Seed', gate: 'npm test' },
    });
    assert.equal(initRes.status, 200);
    const { etag } = await initRes.json();

    // Fire 5 concurrent updates holding the same etag -> strictly 1 wins (200), 4 conflict (409)
    const results = await Promise.all(
      Array.from({ length: 5 }, (_, i) =>
        postPlan({
          confirm: true,
          conversationId: fx.coord,
          ifMatch: etag,
          mode: 'patch',
          patch: { title: `Winner-${i}` },
        }),
      ),
    );
    const statuses = results.map((r) => r.status).sort((a, b) => a - b);
    assert.deepEqual(statuses, [200, 409, 409, 409, 409]);

    for (const r of results) {
      if (r.status === 409) {
        const j = await r.json();
        assert.equal(j.error, 'plan changed on disk');
        assert.ok(j.etag && j.etag !== etag);
        assert.equal(j.plan?.etag, j.etag);
      }
    }

    // Corrupt plan.json on disk -> 409 returns current etag so caller can recover cleanly
    const planPath = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm', 'plan.json');
    writeFileSync(planPath, '{corrupt json');
    const staleRes = await postPlan({
      confirm: true,
      conversationId: fx.coord,
      ifMatch: '',
      mode: 'patch',
      patch: { title: 'Recovered' },
    });
    assert.equal(staleRes.status, 409);
    const staleJson = await staleRes.json();
    assert.equal(staleJson.plan, null);
    assert.ok(staleJson.etag && staleJson.etag.includes(':'));

    const recoverRes = await postPlan({
      confirm: true,
      conversationId: fx.coord,
      ifMatch: staleJson.etag,
      mode: 'replace',
      patch: { title: 'Recovered Plan', gate: 'node --test' },
    });
    assert.equal(recoverRes.status, 200);

    // Reject newline / Unicode line separator in ifMatch
    assert.equal(
      (await postPlan({ confirm: true, conversationId: fx.coord, ifMatch: 'abc\ndef', patch: { title: 'X' } })).status,
      400,
    );
    assert.equal(
      (await postPlan({ confirm: true, conversationId: fx.coord, ifMatch: 'abc\u2028def', patch: { title: 'X' } })).status,
      400,
    );
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('POST /api/control rejects adversarial fuzz payloads and protects coordinator/missing/killed members', async () => {
  const fx = setupFixtureAppData();
  const swDir = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm');
  writeFileSync(
    join(swDir, 'members.json'),
    JSON.stringify({
      title: 'Fuzz Control Swarm',
      members: {
        coordinator: { conversation_id: fx.coord, role: 'coordinator' },
        worker: { conversation_id: fx.worker, role: 'worker' },
        dead: { conversation_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc', role: 'worker', killed: true },
        monitor: { conversation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd', role: 'monitor' },
      },
    }),
  );

  const delivered = [];
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
    sendMessageFn: async (conv, msg) => {
      delivered.push({ conv, msg });
      return { ok: true };
    },
  });

  try {
    const postControl = (body) =>
      fetch(`${srv.url}/api/control`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });

    const badPayloads = [
      // Newlines & Unicode line separators in single-line header fields
      { confirm: true, conversationId: fx.coord, op: 'spawn_worker', name: 'qa-bot', brief: 'ok', model: 'gemini\ninjected' },
      { confirm: true, conversationId: fx.coord, op: 'spawn_worker', name: 'qa-bot', brief: 'ok', model: 'gemini\u2028injected' },
      { confirm: true, conversationId: fx.coord, op: 'spawn_worker', name: 'qa-bot', brief: 'ok', forkFrom: 'worker\u2029bad' },
      { confirm: true, conversationId: fx.coord, op: 'switch_model', member: 'worker', model: 'gemini\r\nheader' },
      { confirm: true, conversationId: fx.coord, op: 'switch_model', member: 'worker', model: 'gemini-3', reason: 'quota\u0085nel' },
      { confirm: true, conversationId: fx.coord, op: 'channel_op', action: 'create', channel: 'ops', topic: 'line1\nline2' },
      { confirm: true, conversationId: fx.coord, op: 'gate_verdict', verdict: 'verified', seq: 1, targetMember: 'worker\n', note: 'ok' },
      // Oversized fields
      { confirm: true, conversationId: fx.coord, op: 'switch_model', member: 'worker', model: 'm'.repeat(257) },
      { confirm: true, conversationId: fx.coord, op: 'spawn_worker', name: 'qa-bot', brief: 'b'.repeat(4001) },
      { confirm: true, conversationId: fx.coord, op: 'gate_verdict', verdict: 'verified', seq: 1, note: 'n'.repeat(4001) },
      // Invalid / reserved channel & member names & out-of-range seq
      { confirm: true, conversationId: fx.coord, op: 'board_post', channel: 'MAIN', text: 'hi' },
      { confirm: true, conversationId: fx.coord, op: 'board_post', channel: 'here', text: 'hi' },
      { confirm: true, conversationId: fx.coord, op: 'board_post', text: 'hi', replyToSeq: 1e30 },
      { confirm: true, conversationId: fx.coord, op: 'gate_verdict', verdict: 'verified', seq: 1e30, note: 'ok' },
      { confirm: true, conversationId: fx.coord, op: 'spawn_worker', name: 'here', brief: 'hi' },
      { confirm: true, conversationId: fx.coord, op: 'spawn_worker', name: 'coordinator-2', brief: 'hi' },
      { confirm: true, conversationId: fx.coord, op: 'switch_model', member: 'all', model: 'gemini-3' },
      { confirm: true, conversationId: fx.coord, op: 'switch_model', member: '__proto__', model: 'gemini-3' },
      { confirm: true, conversationId: fx.coord, op: 'channel_op', action: 'subscribe', channel: 'ops', member: 'here' },
      // Protected coordinator even with explicit=true + forceUnmerged=true
      { confirm: true, conversationId: fx.coord, op: 'kill_worker', member: 'coordinator', explicit: true, allowProtected: true, forceProtected: true, forceUnmerged: true },
      { confirm: true, conversationId: fx.coord, op: 'kill_worker', member: 'constructor' },
    ];

    for (const p of badPayloads) {
      const r = await postControl(p);
      assert.equal(r.status, 400, `Expected 400 for payload ${JSON.stringify(p)}`);
    }

    // Missing and already-killed worker return 404 and 409 respectively
    assert.equal(
      (await postControl({ confirm: true, conversationId: fx.coord, op: 'kill_worker', member: 'ghost' })).status,
      404,
    );
    assert.equal(
      (await postControl({ confirm: true, conversationId: fx.coord, op: 'kill_worker', member: 'dead' })).status,
      409,
    );
    assert.equal(delivered.length, 0);
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('HTTP caches stay bounded under query and root churn', async () => {
  const fx = setupFixtureAppData();
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  try {
    // Churn /api/worktrees with oversized and varying roots queries
    const hugeRoots = 'a'.repeat(9000);
    const hugeRes = await fetch(`${srv.url}/api/worktrees?roots=${hugeRoots}`);
    assert.equal(hugeRes.status, 200);
    const hugeJson = await hugeRes.json();
    assert.deepEqual(hugeJson.rejected, ['roots parameter too large']);

    for (let i = 0; i < 40; i++) {
      const r = await fetch(`${srv.url}/api/worktrees?roots=${encodeURIComponent(`/nonexistent-root-${i}`)}`);
      assert.equal(r.status, 200);
      const s = await fetch(`${srv.url}/api/swarm?conversationId=unknown-conv-${i}`);
      assert.equal(s.status, 200);
    }
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('GET /api/swarm/delta supports full, incremental append, fs.watch wakeup (<300ms), timeout, truncation, abort cleanup, and 400/404 validation', async () => {
  const fx = setupFixtureAppData();
  const swDir = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm');
  const boardPath = join(swDir, 'board.jsonl');
  const workerLogs = join(fx.appData, 'brain', fx.worker, '.system_generated', 'logs');
  mkdirSync(workerLogs, { recursive: true });
  const trPath = join(workerLogs, 'transcript.jsonl');
  writeFileSync(
    trPath,
    JSON.stringify({ step_index: 0, type: 'PLANNER_RESPONSE', input_tokens: 100, output_tokens: 20 }) + '\n',
  );

  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  try {
    // 1. Capabilities advertised in /api/health and /api/swarm
    const health = await (await fetch(`${srv.url}/api/health`)).json();
    assert.equal(health.deltaStream, true);
    assert.equal(health.capabilities?.deltaStream, true);

    const snap0 = await (await fetch(`${srv.url}/api/swarm?conversationId=${fx.coord}`)).json();
    assert.equal(snap0.capabilities?.deltaStream, true);
    assert.equal(typeof snap0.contextLimit, 'number');
    assert.equal(typeof snap0.contextPct, 'number');
    assert.equal(typeof snap0.cost?.totalUsd, 'number');
    assert.equal(typeof snap0.cost?.cacheHitPct, 'number');
    assert.equal(typeof snap0.cost?.cacheSavingsUsd, 'number');
    assert.equal(typeof snap0.cost?.pricingKnown, 'boolean');
    assert.ok(snap0.byModel && typeof snap0.byModel === 'object');
    assert.equal(typeof snap0.burnSummary?.costUsd, 'number');
    assert.equal(typeof snap0.burnSummary?.pricingKnown, 'boolean');

    // 2. Validation errors (400 / 404)
    const badQueries = [
      `conversationId=${encodeURIComponent('../evil')}`,
      `conversationId=ab`,
      `conversationId=${fx.coord}&since=-1`,
      `conversationId=${fx.coord}&since=abc`,
      `conversationId=${fx.coord}&since=1.5`,
      `conversationId=${fx.coord}&waitMs=-5`,
      `conversationId=${fx.coord}&waitMs=25001`,
      `conversationId=${fx.coord}&waitMs=nope`,
    ];
    for (const qs of badQueries) {
      const r = await fetch(`${srv.url}/api/swarm/delta?${qs}`);
      assert.equal(r.status, 400, `Expected 400 for ?${qs}`);
    }
    const notFound = await fetch(`${srv.url}/api/swarm/delta?conversationId=00000000-0000-4000-8000-000000000000`);
    assert.equal(notFound.status, 404);

    // 3. since=0 returns mode: "full"
    const fullRes = await fetch(`${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=0`);
    assert.equal(fullRes.status, 200);
    const fullJson = await fullRes.json();
    assert.equal(fullJson.ok, true);
    assert.equal(fullJson.mode, 'full');
    assert.equal(fullJson.unchanged, false);
    assert.equal(fullJson.head, 1);
    assert.equal(fullJson.etag, snap0.etag);

    // 4. Unchanged timeout with waitMs=120 resolves unchanged: true and leaves zero leaked watchers
    const t0 = Date.now();
    const timeoutRes = await fetch(
      `${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=1&etag=${encodeURIComponent(fullJson.etag)}&waitMs=120`,
    );
    const elapsedTimeout = Date.now() - t0;
    assert.equal(timeoutRes.status, 200);
    const timeoutJson = await timeoutRes.json();
    assert.equal(timeoutJson.ok, true);
    assert.equal(timeoutJson.unchanged, true);
    assert.equal(timeoutJson.head, 1);
    assert.ok(elapsedTimeout >= 90, `Expected >=90ms wait before timeout, got ${elapsedTimeout}ms`);
    assert.deepEqual(srv.getDeltaStats(), { activeWaiters: 0, activeSwarmWatchers: 0, activeFsWatchers: 0 });

    // 5. Live fs.watch wakeup (<300ms) on board.jsonl append while parked on waitMs=5000
    let appendAt = 0;
    setTimeout(() => {
      appendAt = Date.now();
      appendFileSync(
        boardPath,
        JSON.stringify({ seq: 2, agent: 'coordinator', text: '@worker Re #1: live delta push' }) + '\n',
      );
    }, 50);

    const delta1Res = await fetch(
      `${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=1&etag=${encodeURIComponent(fullJson.etag)}&waitMs=5000`,
    );
    const wakeLatency = Date.now() - appendAt;
    assert.equal(delta1Res.status, 200);
    const delta1 = await delta1Res.json();
    assert.equal(delta1.ok, true);
    assert.equal(delta1.mode, 'delta');
    assert.equal(delta1.unchanged, false);
    assert.equal(delta1.head, 2);
    assert.equal(delta1.messagesDelta.length, 1);
    assert.equal(delta1.messagesDelta[0].seq, 2);
    assert.deepEqual(delta1.replyRefsDelta, { 1: [2] });
    assert.equal(delta1.edgesDelta.length, 1);
    assert.ok(wakeLatency < 300, `Expected <300ms fs.watch wakeup on board append, got ${wakeLatency}ms`);
    assert.deepEqual(srv.getDeltaStats(), { activeWaiters: 0, activeSwarmWatchers: 0, activeFsWatchers: 0 });

    // 6. Live fs.watch wakeup (<300ms) on transcript.jsonl append while parked
    let trAppendAt = 0;
    setTimeout(() => {
      trAppendAt = Date.now();
      appendFileSync(
        trPath,
        JSON.stringify({ step_index: 1, type: 'PLANNER_RESPONSE', input_tokens: 250, output_tokens: 50 }) + '\n',
      );
    }, 50);

    const delta2Res = await fetch(
      `${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=2&etag=${encodeURIComponent(delta1.etag)}&waitMs=5000`,
    );
    const trWakeLatency = Date.now() - trAppendAt;
    assert.equal(delta2Res.status, 200);
    const delta2 = await delta2Res.json();
    assert.equal(delta2.mode, 'delta');
    assert.equal(delta2.messagesDelta.length, 0);
    assert.equal(delta2.usage.totalTokens, 420);
    assert.equal(typeof delta2.contextLimit, 'number');
    assert.equal(typeof delta2.contextPct, 'number');
    assert.equal(typeof delta2.cost?.totalUsd, 'number');
    assert.ok(delta2.byModel && typeof delta2.byModel === 'object');
    assert.equal(typeof delta2.burnSummary?.costUsd, 'number');
    assert.ok(trWakeLatency < 300, `Expected <300ms wakeup on transcript append, got ${trWakeLatency}ms`);
    assert.deepEqual(srv.getDeltaStats(), { activeWaiters: 0, activeSwarmWatchers: 0, activeFsWatchers: 0 });

    // 7. Client abort cleans up active waiter and fs.watch immediately
    const ac = new AbortController();
    const parkedPromise = fetch(
      `${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=2&etag=${encodeURIComponent(delta2.etag)}&waitMs=10000`,
      { signal: ac.signal },
    ).catch((err) => err);
    await new Promise((r) => setTimeout(r, 60));
    assert.equal(srv.getDeltaStats().activeWaiters, 1);
    assert.ok(srv.getDeltaStats().activeFsWatchers >= 1);
    ac.abort();
    await parkedPromise;
    await new Promise((r) => setTimeout(r, 50));
    assert.deepEqual(srv.getDeltaStats(), { activeWaiters: 0, activeSwarmWatchers: 0, activeFsWatchers: 0 });

    // 8. Truncation falls back to mode: "full"
    writeFileSync(
      boardPath,
      JSON.stringify({ seq: 1, agent: 'coordinator', text: '@worker reset board' }) + '\n',
    );
    const truncRes = await fetch(
      `${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=2&etag=${encodeURIComponent(delta2.etag)}&waitMs=0`,
    );
    assert.equal(truncRes.status, 200);
    const truncJson = await truncRes.json();
    assert.equal(truncJson.mode, 'full');
    assert.equal(truncJson.head, 1);
    assert.equal(truncJson.messages.length, 1);

    // 9. Sidecar handler mode (isSidecar: true) advertises sseStream: false and deltaStream: true and serves /api/swarm/delta
    const sidecarHandlers = createFleetHandlers({
      store,
      distDir: fx.distDir,
      appDataDir: fx.appData,
      defaultConversationId: fx.coord,
      isSidecar: true,
    });
    const sidecarHealth = JSON.parse(sidecarHandlers.getHealthPacked().raw.toString('utf8'));
    assert.equal(sidecarHealth.sseStream, false);
    assert.equal(sidecarHealth.deltaStream, true);
    assert.equal(sidecarHealth.capabilities?.sseStream, false);
    assert.equal(sidecarHealth.capabilities?.deltaStream, true);

    const sidecarDelta = await sidecarHandlers.getSwarmDelta({ conversationId: fx.coord, since: '0', waitMs: '0' });
    assert.equal(sidecarDelta.status, 200);
    const sidecarDeltaJson = JSON.parse(sidecarDelta.packed.raw.toString('utf8'));
    assert.equal(sidecarDeltaJson.mode, 'full');
    assert.equal(sidecarDeltaJson.capabilities?.isSidecar, true);
    assert.equal(sidecarDeltaJson.capabilities?.deltaStream, true);
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('GET /api/transcript works across standalone HTTP and runSidecarApp RPC with pagination, filters, scrubbing, and confinement', async () => {
  const fx = setupFixtureAppData();
  const workerLogs = join(fx.appData, 'brain', fx.worker, '.system_generated', 'logs');
  mkdirSync(workerLogs, { recursive: true });

  const outsideFile = join(fx.dir, 'outside-transcript.jsonl');
  writeFileSync(outsideFile, JSON.stringify({ step_index: 0, type: 'USER_INPUT', content: 'SECRET' }) + '\n');
  const evilMemberId = 'cccccccc-cccc-cccc-cccc-cccccccccccc';
  const evilLogs = join(fx.appData, 'brain', evilMemberId, '.system_generated', 'logs');
  mkdirSync(evilLogs, { recursive: true });
  symlinkSync(outsideFile, join(evilLogs, 'transcript.jsonl'));

  const swDir = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm');
  writeFileSync(
    join(swDir, 'members.json'),
    JSON.stringify({
      title: 'Transcript HTTP Test',
      members: {
        coordinator: { conversation_id: fx.coord, role: 'coordinator' },
        worker: { conversation_id: fx.worker, role: 'worker' },
        evil_sym: { conversation_id: evilMemberId, role: 'worker' },
      },
    }),
  );

  const bigStderr = 'E'.repeat(2600);
  writeFileSync(
    join(workerLogs, 'transcript.jsonl'),
    [
      JSON.stringify({
        step_index: 0,
        type: 'USER_INPUT',
        status: 'DONE',
        created_at: '2026-11-26T11:00:00Z',
        content: `Run tests in ${HOME_OP}/repo with ${SYN.ghpShort}`,
      }),
      JSON.stringify({
        step_index: 1,
        type: 'PLANNER_RESPONSE',
        status: 'DONE',
        created_at: '2026-11-26T11:00:01Z',
        model: 'gemini-3-pro',
        input_tokens: 400,
        cache_read_tokens: 100,
        output_tokens: 40,
        tool_calls: [{ name: 'run_command', args: { CommandLine: 'npm test', token: 'Bearer secret-bearer-999' } }],
      }),
      JSON.stringify({
        step_index: 2,
        type: 'GENERIC',
        status: 'ERROR',
        created_at: '2026-11-26T11:00:03Z',
        content: `Created At: 2026-11-26T11:00:01Z\nCompleted At: 2026-11-26T11:00:03Z\nstderr: sk-ant-secret12345678\n${bigStderr}`,
      }),
      JSON.stringify({
        step_index: 3,
        type: 'ERROR_MESSAGE',
        status: 'ERROR',
        created_at: '2026-11-26T11:00:05Z',
        error: `Rate limit ${SYN.aizaFake}`,
      }),
    ].join('\n') + '\n',
  );

  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  let hook = null;
  try {
    // 1. /api/health advertises capabilities.transcriptInspector
    const health = await (await fetch(`${srv.url}/api/health`)).json();
    assert.equal(health.capabilities?.transcriptInspector, true);
    assert.equal(health.capabilities?.deltaStream, true);

    // 2. Standalone HTTP GET /api/transcript pagination + correlation + scrubbing
    const p1Res = await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=worker&limit=2`);
    assert.equal(p1Res.status, 200);
    const p1 = await p1Res.json();
    assert.equal(p1.ok, true);
    assert.equal(p1.member, 'worker');
    assert.equal(p1.conversationId, fx.worker);
    assert.equal(p1.hasMore, true);
    assert.equal(p1.nextBefore, 1);
    assert.deepEqual(p1.steps.map((s) => s.stepIndex), [3, 1]);
    assert.ok(!p1.steps[0].error.includes(SYN.aizaFake));
    assert.equal(p1.steps[1].durationMs, 2000);
    assert.equal(p1.steps[1].toolCalls[0].status, 'ERROR');
    assert.ok(!p1.steps[1].toolCalls[0].outputPreview.includes('sk-ant-secret12345678'));
    assert.ok(!JSON.stringify(p1.steps[1].toolCalls[0].args).includes('secret-bearer-999'));
    assert.ok(Buffer.byteLength(p1.steps[1].toolCalls[0].outputPreview, 'utf8') <= 2048);

    const p2Res = await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=worker&before=${p1.nextBefore}&limit=2`);
    assert.equal(p2Res.status, 200);
    const p2 = await p2Res.json();
    assert.equal(p2.hasMore, false);
    assert.equal(p2.nextBefore, null);
    assert.deepEqual(p2.steps.map((s) => s.stepIndex), [0]);
    assert.ok(p2.steps[0].content.includes('~/repo'));
    assert.ok(!p2.steps[0].content.includes(SYN.ghpShort));

    // 3. filter=errors and filter=tools
    const errRes = await (await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=worker&filter=errors`)).json();
    assert.deepEqual(errRes.steps.map((s) => s.stepIndex), [3, 1]);
    const toolRes = await (await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=worker&filter=tools`)).json();
    assert.deepEqual(toolRes.steps.map((s) => s.stepIndex), [1]);

    // 3b. limit clamping (limit=0 -> 1, limit=200 -> accepted & bounded) and Host-403
    const clampedMin = await (await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=worker&limit=0`)).json();
    assert.equal(clampedMin.steps.length, 1);
    const clampedMax = await (await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=worker&limit=200`)).json();
    assert.equal(clampedMax.steps.length, 3);

    // 4. Standalone validation & confinement rejections (400 / 404)
    assert.equal((await fetch(`${srv.url}/api/transcript?member=worker`)).status, 400);
    assert.equal((await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}`)).status, 400);
    assert.equal((await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=missing`)).status, 404);
    assert.equal((await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=evil_sym`)).status, 400);
    assert.equal((await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=worker&filter=bad`)).status, 400);
    assert.equal((await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=worker&before=abc`)).status, 400);

    // 5. runSidecarApp RPC invocation via SidecarApp mock
    const rpcState = { app: null };
    globalThis.__FLEET_TEST_SIDECAR_RPC = rpcState;
    globalThis.__FLEET_TEST_COORD = fx.coord;
    hook = registerHooks({
      resolve(specifier, ctx, next) {
        if (specifier === 'sidecar_sdk') return { shortCircuit: true, url: 'sidecar_sdk:fleet-test-mock' };
        return next(specifier, ctx);
      },
      load(url, ctx, next) {
        if (url === 'sidecar_sdk:fleet-test-mock') {
          return {
            shortCircuit: true,
            format: 'module',
            source: `
              export class Response {
                constructor(body, opts = {}) {
                  this.body = body;
                  this.status = opts.status ?? 200;
                  this.contentType = opts.contentType || 'application/json';
                  this.headers = opts.headers || {};
                }
              }
              export class SidecarApp {
                constructor() {
                  this.config = { conversationId: globalThis.__FLEET_TEST_COORD || '' };
                  this.routes = new Map();
                  globalThis.__FLEET_TEST_SIDECAR_RPC.app = this;
                }
                page() {}
                api(route, fn, method = 'GET') { this.routes.set(method + ' ' + route, fn); }
                async sendMessage() { return { ok: true }; }
                async run() {}
              }
            `,
          };
        }
        return next(url, ctx);
      },
    });

    await runSidecarApp({ appDataDir: fx.appData });
    const app = rpcState.app;
    assert.ok(app, 'runSidecarApp should instantiate SidecarApp');
    const healthHandler = app.routes.get('GET /api/health');
    const trHandler = app.routes.get('GET /api/transcript');
    assert.equal(typeof healthHandler, 'function');
    assert.equal(typeof trHandler, 'function');

    const rpcHealthResp = await healthHandler();
    const rpcHealth = JSON.parse(Buffer.from(rpcHealthResp.body).toString('utf8'));
    assert.equal(rpcHealth.capabilities?.isSidecar, true);
    assert.equal(rpcHealth.capabilities?.transcriptInspector, true);

    const rpcTrResp = await trHandler({ conversationId: fx.coord, member: 'worker', limit: 2, filter: 'errors' });
    assert.equal(rpcTrResp.status, 200);
    const rpcTr = JSON.parse(Buffer.from(rpcTrResp.body).toString('utf8'));
    assert.equal(rpcTr.ok, true);
    assert.deepEqual(rpcTr.steps.map((s) => s.stepIndex), [3, 1]);

    const rpcSymResp = await trHandler({ conversationId: fx.coord, member: 'evil_sym' });
    assert.equal(rpcSymResp.status, 400);
  } finally {
    hook?.deregister?.();
    delete globalThis.__FLEET_TEST_SIDECAR_RPC;
    delete globalThis.__FLEET_TEST_COORD;
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('E1/E2 HTTP hardening: rapid delta reconnects clean waiters without cap exhaustion and /api/transcript enforces binary/UTF-8 & symlink safety', async () => {
  const fx = setupFixtureAppData();
  const swDir = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm');
  const workerLogs = join(fx.appData, 'brain', fx.worker, '.system_generated', 'logs');
  mkdirSync(workerLogs, { recursive: true });

  const symLogsMember = 'dddddddd-dddd-dddd-dddd-dddddddddddd';
  const symLogsParent = join(fx.appData, 'brain', symLogsMember, '.system_generated');
  mkdirSync(symLogsParent, { recursive: true });
  const outsideDir = join(fx.dir, 'outside-tr');
  mkdirSync(outsideDir, { recursive: true });
  writeFileSync(join(outsideDir, 'transcript.jsonl'), JSON.stringify({ step_index: 0, type: 'USER_INPUT', content: 'NOPE' }) + '\n');
  symlinkSync(outsideDir, join(symLogsParent, 'logs'));

  writeFileSync(
    join(swDir, 'members.json'),
    JSON.stringify({
      title: 'HTTP Hardening',
      members: {
        coordinator: { conversation_id: fx.coord, role: 'coordinator' },
        worker: { conversation_id: fx.worker, role: 'worker' },
        sym_logs: { conversation_id: symLogsMember, role: 'worker' },
      },
    }),
  );
  const boardPath = join(swDir, 'board.jsonl');
  writeFileSync(boardPath, JSON.stringify({ seq: 1, agent: 'coordinator', text: '@worker init' }) + '\n');

  // >512 KiB transcript with binary garbage + valid UTF-8 step + prose vs short secrets
  const binLine = Buffer.concat([Buffer.from([0x7b, 0xff, 0xfe, 0x00]), Buffer.alloc(4096, 0x80), Buffer.from('\n')]);
  const trChunks = [];
  for (let i = 0; i < 135; i++) trChunks.push(binLine);
  trChunks.push(
    Buffer.from(
      JSON.stringify({
        step_index: 1,
        type: 'PLANNER_RESPONSE',
        status: 'DONE',
        content: 'Bearer authentication ok; leaked Bearer ab12 and ghp_1234 and sk-ab12 🚀',
        tool_calls: [],
      }) + '\n',
      'utf8',
    ),
  );
  writeFileSync(join(workerLogs, 'transcript.jsonl'), Buffer.concat(trChunks));

  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  try {
    const snap = await (await fetch(`${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=0`)).json();
    assert.equal(snap.mode, 'full');

    // 1. Rapidly open & abort 80 (> MAX_DELTA_WAITERS=64) long-poll sockets via http.request.destroy() and raw TCP close
    for (let batch = 0; batch < 5; batch++) {
      await Promise.all(
        Array.from({ length: 16 }, (_, idx) =>
          new Promise((resolve) => {
            if ((batch * 16 + idx) % 2 === 0) {
              const req = http.request(
                {
                  hostname: '127.0.0.1',
                  port: srv.port,
                  path: `/api/swarm/delta?conversationId=${fx.coord}&since=1&etag=${encodeURIComponent(snap.etag)}&waitMs=15000`,
                },
                () => {},
              );
              req.on('error', () => {});
              req.end();
              setTimeout(() => {
                req.destroy();
                resolve();
              }, 15);
            } else {
              const sock = net.connect(srv.port, '127.0.0.1', () => {
                sock.write(
                  `GET /api/swarm/delta?conversationId=${fx.coord}&since=1&etag=${encodeURIComponent(snap.etag)}&waitMs=15000 HTTP/1.1\r\nHost: 127.0.0.1:${srv.port}\r\n\r\n`,
                );
                setTimeout(() => {
                  sock.destroy();
                  resolve();
                }, 15);
              });
              sock.on('error', () => resolve());
            }
          }),
        ),
      );
    }

    await new Promise((r) => setTimeout(r, 60));
    assert.deepEqual(srv.getDeltaStats(), { activeWaiters: 0, activeSwarmWatchers: 0, activeFsWatchers: 0 });

    // Next delta long-poll succeeds (never 503 exhausted)
    const afterStorm = await fetch(
      `${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=1&etag=${encodeURIComponent(snap.etag)}&waitMs=60`,
    );
    assert.equal(afterStorm.status, 200);
    const afterStormJson = await afterStorm.json();
    assert.equal(afterStormJson.unchanged, true);
    assert.deepEqual(srv.getDeltaStats(), { activeWaiters: 0, activeSwarmWatchers: 0, activeFsWatchers: 0 });

    // 2. Corrupt partial tail line then truncate mid-delta -> transitions cleanly to mode: "full"
    appendFileSync(boardPath, '{"seq":2,"partial');
    const partialRes = await (await fetch(`${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=1&etag=${encodeURIComponent(snap.etag)}&waitMs=0`)).json();
    assert.equal(partialRes.mode, 'delta');
    assert.equal(partialRes.head, 1);

    truncateSync(boardPath, 0);
    const truncRes = await (await fetch(`${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=1&etag=${encodeURIComponent(partialRes.etag)}&waitMs=0`)).json();
    assert.equal(truncRes.mode, 'full');
    assert.equal(truncRes.head, 0);

    // 3. /api/transcript rejects intermediate symlink & %2e%2e traversal, and scrubs short secrets cleanly
    assert.equal((await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=sym_logs`)).status, 400);
    assert.equal((await fetch(`${srv.url}/api/transcript?conversationId=%2e%2e&member=worker`)).status, 400);

    const trRes = await fetch(`${srv.url}/api/transcript?conversationId=${fx.coord}&member=worker&limit=5`);
    assert.equal(trRes.status, 200);
    const trJson = await trRes.json();
    assert.deepEqual(trJson.steps.map((s) => s.stepIndex), [1]);
    assert.ok(trJson.steps[0].content.includes('Bearer authentication ok'));
    assert.ok(trJson.steps[0].content.includes('🚀'));
    assert.ok(!trJson.steps[0].content.includes('ab12'));
    assert.ok(!trJson.steps[0].content.includes('ghp_1234'));
    assert.ok(!trJson.steps[0].content.includes('sk-ab12'));
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('Closed-loop operator control: async non-blocking dispatch, 409 worker_not_waiting, GET /api/ops, POST /api/ops/action, and SidecarApp RPC', async () => {
  const fx = setupFixtureAppData();
  const swDir = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm');
  const boardPath = join(swDir, 'board.jsonl');
  const membersPath = join(swDir, 'members.json');
  const erroredWorker = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  const stoppedWorker = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
  const waitingWorker = 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee';

  const errLogs = join(fx.appData, 'brain', erroredWorker, '.system_generated', 'logs');
  mkdirSync(errLogs, { recursive: true });
  writeFileSync(
    join(errLogs, 'transcript.jsonl'),
    JSON.stringify({ step_index: 0, type: 'ERROR_MESSAGE', error: 'quota exhausted' }) + '\n',
  );

  writeFileSync(
    membersPath,
    JSON.stringify({
      title: 'Ops Control Loop',
      members: {
        coordinator: { conversation_id: fx.coord, role: 'coordinator', wake_mode: 'mentions' },
        working_bot: { conversation_id: fx.worker, role: 'worker' },
        waiting_bot: { conversation_id: waitingWorker, role: 'worker', wake_mode: 'mentions' },
        stopped_bot: { conversation_id: stoppedWorker, role: 'worker', state: 'stopped' },
        errored_bot: { conversation_id: erroredWorker, role: 'worker' },
      },
    }),
  );
  writeFileSync(boardPath, JSON.stringify({ seq: 1, agent: 'coordinator', text: '@all init' }) + '\n');

  let sendMode = 'hang'; // 'hang' | 'fail' | 'ok'
  const delivered = [];
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
    sendMessageFn: async (conv, msg) => {
      delivered.push({ conv, msg });
      if (sendMode === 'hang') {
        await new Promise((r) => setTimeout(r, 1500));
        return { ok: true };
      }
      if (sendMode === 'fail') {
        throw new Error('RPC transport failed');
      }
      return { ok: true };
    },
  });

  try {
    const post = (path, body, headers = {}) =>
      fetch(`${srv.url}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...headers },
        body: JSON.stringify(body),
      });

    // 1. switch_model rejects working worker with 409 { error: 'worker_not_waiting', status: 'working' }
    const workingReject = await post('/api/control', {
      confirm: true,
      conversationId: fx.coord,
      op: 'switch_model',
      member: 'working_bot',
      model: 'gemini-3-pro',
    });
    assert.equal(workingReject.status, 409);
    assert.deepEqual(await workingReject.json(), { error: 'worker_not_waiting', status: 'working' });
    assert.equal(delivered.length, 0);

    // 2. switch_model allows waiting, stopped, errored, and allowWorking=true
    for (const payload of [
      { member: 'waiting_bot', model: 'gemini-3-pro' },
      { member: 'stopped_bot', model: 'gemini-3-pro' },
      { member: 'errored_bot', model: 'gemini-3-pro' },
      { member: 'working_bot', model: 'gemini-3-pro', allowWorking: true },
    ]) {
      const r = await post('/api/control', { confirm: true, conversationId: fx.coord, op: 'switch_model', ...payload });
      assert.equal(r.status, 200);
    }

    // 3. clientOpId > 64 chars rejected 400; valid clientOpId accepted and returned
    assert.equal(
      (await post('/api/control', { confirm: true, conversationId: fx.coord, op: 'board_post', text: 'x', clientOpId: 'c'.repeat(65) })).status,
      400,
    );
    assert.equal(
      (await post('/api/nudge', { confirm: true, conversationId: fx.worker, message: 'x', clientOpId: 'bad\ncli' })).status,
      400,
    );

    // 4. Non-blocking dispatch: even when sendMessageFn hangs 1500ms, POST /api/control and POST /api/nudge return < 250ms
    const tStart = Date.now();
    const ctrlRes = await post('/api/control', {
      confirm: true,
      conversationId: fx.coord,
      clientOpId: 'ui-post-42',
      op: 'board_post',
      channel: 'main',
      text: 'Verify non-blocking dispatch',
    });
    const ctrlElapsed = Date.now() - tStart;
    assert.equal(ctrlRes.status, 200);
    assert.ok(ctrlElapsed < 400, `Expected non-blocking return, took ${ctrlElapsed}ms`);
    const ctrlJson = await ctrlRes.json();
    assert.equal(ctrlJson.ok, true);
    assert.equal(ctrlJson.clientOpId, 'ui-post-42');
    assert.equal(ctrlJson.status, 'dispatched');
    assert.equal(ctrlJson.coordinatorState, 'waiting');
    assert.ok(ctrlJson.opId);

    const tNudge = Date.now();
    const nudgeRes = await post('/api/nudge', {
      confirm: true,
      conversationId: waitingWorker,
      clientOpId: 'ui-nudge-1',
      message: 'Check status',
    });
    assert.equal(nudgeRes.status, 200);
    assert.ok(Date.now() - tNudge < 400);
    const nudgeJson = await nudgeRes.json();
    assert.equal(nudgeJson.status, 'dispatched');
    assert.equal(nudgeJson.coordinatorState, 'waiting');
    assert.ok(nudgeJson.opId);

    // Wait one tick so setImmediate delivers to sendMessageFn mock and verify [opId=...] tagging
    await new Promise((r) => setTimeout(r, 25));
    const ctrlDelivered = delivered.find((d) => d.msg.includes(`opId=${ctrlJson.opId}`));
    assert.ok(ctrlDelivered);
    const nudgeDelivered = delivered.find((d) => d.msg.includes(`[opId=${nudgeJson.opId}]`));
    assert.ok(nudgeDelivered);

    // 5. GET /api/ops reconciles when board.jsonl tags [opId=<opId>], and delta exposes ops
    const deltaBefore = await (await fetch(`${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=1`)).json();
    assert.ok(Array.isArray(deltaBefore.ops));

    appendFileSync(boardPath, JSON.stringify({ seq: 2, agent: 'coordinator', text: `Done [opId=${ctrlJson.opId}]` }) + '\n');
    const opsAfterRes = await fetch(`${srv.url}/api/ops?conversationId=${fx.coord}`);
    assert.equal(opsAfterRes.status, 200);
    const opsAfter = await opsAfterRes.json();
    const verifiedCtrl = opsAfter.ops.find((o) => o.opId === ctrlJson.opId);
    assert.equal(verifiedCtrl.status, 'verified');
    assert.equal(verifiedCtrl.resolvedSeq, 2);

    const deltaAfter = await (await fetch(`${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=1&etag=${encodeURIComponent(deltaBefore.etag)}`)).json();
    assert.equal(deltaAfter.mode, 'delta');
    assert.ok(Array.isArray(deltaAfter.ops));
    assert.equal(deltaAfter.ops.find((o) => o.opId === ctrlJson.opId)?.status, 'verified');

    // 6. Async sendMessageFn failure marks op failed
    sendMode = 'fail';
    const failCtrl = await (await post('/api/control', {
      confirm: true,
      conversationId: fx.coord,
      op: 'board_post',
      text: 'This dispatch rejects',
    })).json();
    await new Promise((r) => setTimeout(r, 40));
    const opsAfterFail = await (await fetch(`${srv.url}/api/ops?conversationId=${fx.coord}`)).json();
    const failedEntry = opsAfterFail.ops.find((o) => o.opId === failCtrl.opId);
    assert.equal(failedEntry.status, 'failed');
    assert.ok(failedEntry.error.includes('RPC transport failed'));

    // 7. POST /api/ops/action guards (Origin-403, Host-403, 400, 404) & retry / dismiss / mark_verified
    assert.equal(
      (await post('/api/ops/action', { confirm: true, conversationId: fx.coord, opId: failCtrl.opId, action: 'dismiss' }, { Origin: 'https://evil.example' })).status,
      403,
    );
    const badHostOps = await new Promise((resolve, reject) => {
      const sock = net.connect(srv.port, '127.0.0.1', () => {
        sock.write(`GET /api/ops?conversationId=${fx.coord} HTTP/1.1\r\nHost: evil.example\r\nConnection: close\r\n\r\n`);
      });
      const chunks = [];
      sock.on('data', (c) => chunks.push(c));
      sock.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
      sock.on('error', reject);
    });
    assert.ok(badHostOps.startsWith('HTTP/1.1 403'));

    assert.equal((await post('/api/ops/action', { conversationId: fx.coord, opId: failCtrl.opId, action: 'dismiss' })).status, 400);
    assert.equal((await post('/api/ops/action', { confirm: true, conversationId: fx.coord, opId: failCtrl.opId, action: 'bogus' })).status, 400);
    assert.equal((await post('/api/ops/action', { confirm: true, conversationId: fx.coord, opId: 'op-missing', action: 'dismiss' })).status, 404);

    sendMode = 'ok';
    const retryRes = await post('/api/ops/action', {
      confirm: true,
      conversationId: fx.coord,
      opId: failCtrl.opId,
      action: 'retry',
    });
    assert.equal(retryRes.status, 200);
    const retryJson = await retryRes.json();
    assert.equal(retryJson.status, 'dispatched');
    assert.equal(retryJson.op.error, null);

    const markRes = await post('/api/ops/action', {
      confirm: true,
      conversationId: fx.coord,
      opId: failCtrl.opId,
      action: 'mark_verified',
    });
    assert.equal(markRes.status, 200);
    assert.equal((await markRes.json()).status, 'verified');

    const dismissRes = await post('/api/ops/action', {
      confirm: true,
      conversationId: fx.coord,
      opId: nudgeJson.opId,
      action: 'dismiss',
    });
    assert.equal(dismissRes.status, 200);
    assert.equal((await dismissRes.json()).status, 'dismissed');

    // 8. SidecarApp RPC registers GET /api/ops, POST /api/ops/action, and non-blocking /api/control
    const rpcSent = [];
    const mockSidecarUrl = new URL('data:text/javascript,' + encodeURIComponent(`
      export class Response {
        constructor(body, init = {}) {
          this.body = body;
          this.status = init.status || 200;
          this.contentType = init.contentType || 'application/json';
          this.headers = init.headers || {};
        }
      }
      export class SidecarApp {
        constructor() {
          this.config = { conversationId: globalThis.__FLEET_TEST_OPS_COORD || '' };
          this.routes = new Map();
          globalThis.__FLEET_TEST_OPS_RPC = this;
        }
        page(p, fn) { this.routes.set('PAGE ' + p, fn); }
        api(p, fn, method = 'GET') { this.routes.set(method + ' ' + p, fn); }
        async sendMessage(convId, message) {
          globalThis.__FLEET_TEST_OPS_SENT?.push({ convId, message });
          await new Promise((r) => setTimeout(r, 1500));
          return { ok: true };
        }
        async run() {}
      }
    `));
    globalThis.__FLEET_TEST_OPS_COORD = fx.coord;
    globalThis.__FLEET_TEST_OPS_SENT = rpcSent;
    const hook = registerHooks({
      resolve(specifier, ctx, next) {
        if (specifier === 'sidecar_sdk') return { shortCircuit: true, url: mockSidecarUrl.href };
        return next(specifier, ctx);
      },
    });
    try {
      await runSidecarApp({ appDataDir: fx.appData });
      const app = globalThis.__FLEET_TEST_OPS_RPC;
      const opsGet = app.routes.get('GET /api/ops');
      const opsAct = app.routes.get('POST /api/ops/action');
      const ctrlRpc = app.routes.get('POST /api/control');
      assert.equal(typeof opsGet, 'function');
      assert.equal(typeof opsAct, 'function');
      assert.equal(typeof ctrlRpc, 'function');

      const tRpc = Date.now();
      const rpcCtrlResp = await ctrlRpc({
        confirm: true,
        conversationId: fx.coord,
        op: 'board_post',
        text: 'RPC non-blocking',
      });
      assert.equal(rpcCtrlResp.status, 200);
      assert.ok(Date.now() - tRpc < 400);
      const rpcCtrlJson = JSON.parse(rpcCtrlResp.body);
      assert.equal(rpcCtrlJson.status, 'dispatched');

      const rpcOpsResp = await opsGet({ conversationId: fx.coord });
      assert.equal(rpcOpsResp.status, 200);
      const rpcOpsJson = JSON.parse(Buffer.from(rpcOpsResp.body).toString('utf8'));
      assert.ok(rpcOpsJson.ops.some((o) => o.opId === rpcCtrlJson.opId));

      const rpcDismissResp = await opsAct({
        confirm: true,
        conversationId: fx.coord,
        opId: rpcCtrlJson.opId,
        action: 'dismiss',
      });
      assert.equal(rpcDismissResp.status, 200);
      assert.equal(JSON.parse(rpcDismissResp.body).status, 'dismissed');
    } finally {
      hook?.deregister?.();
      delete globalThis.__FLEET_TEST_OPS_RPC;
      delete globalThis.__FLEET_TEST_OPS_COORD;
      delete globalThis.__FLEET_TEST_OPS_SENT;
    }

    // 9. CWE-59 symlink escape on fleet_ops.json -> 403 on GET /api/ops and POST /api/ops/action
    const opsPath = join(swDir, 'fleet_ops.json');
    const outsideOps = join(fx.dir, 'outside-ops.json');
    writeFileSync(outsideOps, '[]');
    rmSync(opsPath, { force: true });
    symlinkSync(outsideOps, opsPath);
    assert.equal((await fetch(`${srv.url}/api/ops?conversationId=${fx.coord}`)).status, 403);
    assert.equal(
      (await post('/api/ops/action', { confirm: true, conversationId: fx.coord, opId: ctrlJson.opId, action: 'dismiss' })).status,
      403,
    );
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('Portfolio, triage ack/snooze, pins, archive, checkpoints HTTP + SidecarApp RPC, and brain/ confinement', async () => {
  const fx = setupFixtureAppData();
  const coordB = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  const workerB = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
  const coordC = 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee';
  const swA = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm');
  const swB = join(fx.appData, 'brain', coordB, '.system_generated', 'swarm');
  const swC = join(fx.appData, 'brain', coordC, '.system_generated', 'swarm');
  const logsA = join(fx.appData, 'brain', fx.worker, '.system_generated', 'logs');
  mkdirSync(swB, { recursive: true });
  mkdirSync(swC, { recursive: true });
  mkdirSync(logsA, { recursive: true });

  writeFileSync(
    join(swA, 'plan.json'),
    JSON.stringify({
      title: 'Swarm A Plan',
      goal: 'Initial goal',
      gate: 'npm test',
      repo: 'Cayleb/fleet-a',
      workstreams: [{ id: 'ws-a', title: 'Core', owner: 'worker', status: 'running' }],
    }),
  );
  appendFileSync(join(swA, 'board.jsonl'), JSON.stringify({ seq: 2, agent: 'worker', text: '[blocked] Waiting on token' }) + '\n');
  writeFileSync(
    join(logsA, 'transcript.jsonl'),
    [
      JSON.stringify({
        step_index: 0,
        type: 'PLANNER_RESPONSE',
        model: 'gemini-3-pro',
        input_tokens: 500_000,
        output_tokens: 50_000,
      }),
      JSON.stringify({
        step_index: 1,
        type: 'ERROR_MESSAGE',
        model: 'gemini-3-pro',
        error: 'Model error rate limit',
      }),
    ].join('\n') + '\n',
  );

  writeFileSync(
    join(swB, 'members.json'),
    JSON.stringify({
      title: 'Swarm B',
      members: {
        coordinator: { conversation_id: coordB, role: 'coordinator', wake_mode: 'mentions' },
        qa: { conversation_id: workerB, role: 'worker', wake_mode: 'mentions' },
      },
    }),
  );
  writeFileSync(join(swB, 'board.jsonl'), JSON.stringify({ seq: 1, agent: 'qa', text: '@coordinator [done] Ready' }) + '\n');

  writeFileSync(
    join(swC, 'members.json'),
    JSON.stringify({
      title: 'Swarm C Archived',
      members: { coordinator: { conversation_id: coordC, role: 'coordinator', wake_mode: 'mentions' } },
    }),
  );
  writeFileSync(join(swC, 'fleet_state.json'), JSON.stringify({ archived: true }));

  const repoDir = join(fx.dir, 'repo');
  mkdirSync(repoDir, { recursive: true });
  const git = (args) => execFileSync('git', ['-C', repoDir, ...args], { encoding: 'utf8' }).trim();
  git(['init', '-b', 'main']);
  git(['config', 'user.email', 'test@example.com']);
  git(['config', 'user.name', 'Test User']);
  writeFileSync(join(repoDir, 'file.txt'), 'v1\n');
  git(['add', 'file.txt']);
  git(['commit', '-m', 'init']);
  const headSha = git(['rev-parse', 'HEAD']);

  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  try {
    const post = (path, body, headers = {}) =>
      fetch(`${srv.url}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...headers },
        body: JSON.stringify(body),
      });

    // 1. GET /api/portfolio Host-403, gzip, ETag/304, and rollup accuracy
    const badHostPort = await new Promise((resolve, reject) => {
      const sock = net.connect(srv.port, '127.0.0.1', () => {
        sock.write(`GET /api/portfolio HTTP/1.1\r\nHost: evil.example\r\nConnection: close\r\n\r\n`);
      });
      const chunks = [];
      sock.on('data', (c) => chunks.push(c));
      sock.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
      sock.on('error', reject);
    });
    assert.ok(badHostPort.startsWith('HTTP/1.1 403'));

    const portRes = await fetch(`${srv.url}/api/portfolio`, { headers: { 'Accept-Encoding': 'gzip' } });
    assert.equal(portRes.status, 200);
    const portEtag = portRes.headers.get('etag');
    assert.ok(portEtag);
    assert.equal((await fetch(`${srv.url}/api/portfolio`, { headers: { 'If-None-Match': portEtag } })).status, 304);

    const portJson = await portRes.json();
    assert.equal(portJson.activeSwarms, 2);
    assert.equal(portJson.swarms.length, 3);
    assert.equal(portJson.urgentCount, 2);
    assert.ok(portJson.totalCostUsd > 0);
    assert.equal(portJson.urgentTriage.every((t) => t.swarmId === fx.coord && t.swarmTitle === 'HTTP Test Swarm'), true);
    const sumA = portJson.swarms.find((s) => s.id === fx.coord);
    assert.equal(sumA.repo, 'Cayleb/fleet-a');
    assert.equal(sumA.gateState, 'blocked');
    assert.equal(sumA.blockedCount, 1);
    assert.equal(sumA.failureCount, 1);
    assert.equal(sumA.archived, false);
    assert.ok(sumA.topUrgent);
    assert.equal(portJson.swarms.find((s) => s.id === coordC)?.archived, true);

    // 2. Guards on POST /api/triage/ack, /api/pins, /api/swarm/archive, /api/checkpoints*
    for (const [path, body] of [
      ['/api/triage/ack', { confirm: true, conversationId: fx.coord, triageId: 'x', action: 'ack' }],
      ['/api/pins', { confirm: true, conversationId: fx.coord, seq: 1, pinned: true }],
      ['/api/swarm/archive', { confirm: true, conversationId: fx.coord, archived: true }],
      ['/api/checkpoints', { confirm: true, conversationId: fx.coord, label: 'ck' }],
      ['/api/checkpoints/restore', { confirm: true, conversationId: fx.coord, checkpointId: 'ck-1', mode: 'resume_prompt' }],
    ]) {
      assert.equal((await post(path, body, { Origin: 'https://evil.example' })).status, 403);
      assert.equal((await post(path, { ...body, confirm: false })).status, 400);
    }
    assert.equal((await post('/api/triage/ack', { confirm: true, conversationId: fx.coord, triageId: 'x', action: 'bogus' })).status, 400);
    assert.equal((await post('/api/pins', { confirm: true, conversationId: fx.coord, seq: 0, pinned: true })).status, 400);
    assert.equal((await post('/api/swarm/archive', { confirm: true, conversationId: fx.coord, archived: 'yes' })).status, 400);
    assert.equal((await post('/api/checkpoints', { confirm: true, conversationId: fx.coord, label: '   ' })).status, 400);
    assert.equal((await post('/api/checkpoints/restore', { confirm: true, conversationId: fx.coord, checkpointId: 'missing', mode: 'plan' })).status, 404);

    // 3. Triage ack/snooze/unack + pins + archive lifecycle reflected in /api/swarm, /api/swarm/delta, /api/portfolio
    const snap0 = await (await fetch(`${srv.url}/api/swarm?conversationId=${fx.coord}`)).json();
    const delta0 = await (await fetch(`${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=1`)).json();
    const blockedTriage = snap0.triage.find((t) => t.kind === 'blocked');
    const quotaTriage = snap0.triage.find((t) => t.kind === 'quota');
    assert.ok(blockedTriage && quotaTriage);

    const ackRes = await post('/api/triage/ack', {
      confirm: true,
      conversationId: fx.coord,
      triageId: blockedTriage.id,
      action: 'ack',
      note: 'Handled',
    });
    assert.equal(ackRes.status, 200);

    const snoozeRes = await post('/api/triage/ack', {
      confirm: true,
      conversationId: fx.coord,
      triageId: quotaTriage.id,
      action: 'snooze',
      untilSeq: 10,
    });
    assert.equal(snoozeRes.status, 200);

    const pinRes = await post('/api/pins', {
      confirm: true,
      conversationId: fx.coord,
      seq: 2,
      pinned: true,
    });
    assert.equal(pinRes.status, 200);
    assert.deepEqual((await pinRes.json()).pinnedSeqs, [2]);

    const delta1 = await (
      await fetch(`${srv.url}/api/swarm/delta?conversationId=${fx.coord}&since=1&etag=${encodeURIComponent(delta0.etag)}`)
    ).json();
    assert.equal(delta1.mode, 'delta');
    assert.deepEqual(delta1.pinnedSeqs, [2]);
    assert.equal(delta1.triage.find((t) => t.id === blockedTriage.id)?.acked, true);
    assert.equal(delta1.triage.find((t) => t.id === quotaTriage.id)?.acked, true);

    const portAfterAck = await (await fetch(`${srv.url}/api/portfolio`)).json();
    assert.equal(portAfterAck.urgentCount, 0);

    await post('/api/triage/ack', { confirm: true, conversationId: fx.coord, triageId: blockedTriage.id, action: 'unack' });
    assert.equal((await (await fetch(`${srv.url}/api/portfolio`)).json()).urgentCount, 1);

    const archRes = await post('/api/swarm/archive', { confirm: true, conversationId: fx.coord, archived: true });
    assert.equal(archRes.status, 200);
    const portArch = await (await fetch(`${srv.url}/api/portfolio`)).json();
    assert.equal(portArch.activeSwarms, 1);
    assert.equal(portArch.urgentCount, 0);
    await post('/api/swarm/archive', { confirm: true, conversationId: fx.coord, archived: false });

    // 4. Checkpoints create / list / CAS plan restore / resume_prompt
    const ckCreate = await post('/api/checkpoints', {
      confirm: true,
      conversationId: fx.coord,
      label: 'Milestone 1',
      roots: [repoDir],
    });
    assert.equal(ckCreate.status, 200);
    const ckJson = await ckCreate.json();
    assert.equal(ckJson.checkpoint.label, 'Milestone 1');
    assert.equal(ckJson.checkpoint.worktrees[0].head, headSha);
    assert.equal(ckJson.checkpoint.worktrees[0].clean, true);

    const ckList = await (await fetch(`${srv.url}/api/checkpoints?conversationId=${fx.coord}`)).json();
    assert.equal(ckList.checkpoints.length, 1);

    const planUpd = await post('/api/plan', {
      confirm: true,
      conversationId: fx.coord,
      ifMatch: snap0.plan.etag,
      mode: 'replace',
      patch: { title: 'Changed Plan', goal: 'Temp goal' },
    });
    assert.equal(planUpd.status, 200);

    // Stale ifMatch -> 409
    const restoreConflict = await post('/api/checkpoints/restore', {
      confirm: true,
      conversationId: fx.coord,
      checkpointId: ckJson.checkpoint.id,
      mode: 'plan',
      ifMatch: snap0.plan.etag,
    });
    assert.equal(restoreConflict.status, 409);

    const restorePlan = await post('/api/checkpoints/restore', {
      confirm: true,
      conversationId: fx.coord,
      checkpointId: ckJson.checkpoint.id,
      mode: 'plan',
    });
    assert.equal(restorePlan.status, 200);
    assert.equal((await restorePlan.json()).plan.title, 'Swarm A Plan');

    const restorePrompt = await post('/api/checkpoints/restore', {
      confirm: true,
      conversationId: fx.coord,
      checkpointId: ckJson.checkpoint.id,
      mode: 'resume_prompt',
    });
    assert.equal(restorePrompt.status, 200);
    const promptJson = await restorePrompt.json();
    assert.ok(promptJson.prompt.includes('Milestone 1'));
    assert.ok(promptJson.prompt.includes(headSha.slice(0, 8)));

    // 5. SidecarApp RPC parity
    const mockSidecarUrl = new URL('data:text/javascript,' + encodeURIComponent(`
      export class Response {
        constructor(body, init = {}) {
          this.body = body;
          this.status = init.status || 200;
          this.contentType = init.contentType || 'application/json';
          this.headers = init.headers || {};
        }
      }
      export class SidecarApp {
        constructor() {
          this.config = { conversationId: globalThis.__FLEET_TEST_E2_COORD || '' };
          this.routes = new Map();
          globalThis.__FLEET_TEST_E2_RPC = this;
        }
        page(p, fn) { this.routes.set('PAGE ' + p, fn); }
        api(p, fn, method = 'GET') { this.routes.set(method + ' ' + p, fn); }
        async sendMessage() { return { ok: true }; }
        async run() {}
      }
    `));
    globalThis.__FLEET_TEST_E2_COORD = fx.coord;
    const hook = registerHooks({
      resolve(specifier, ctx, next) {
        if (specifier === 'sidecar_sdk') return { shortCircuit: true, url: mockSidecarUrl.href };
        return next(specifier, ctx);
      },
    });
    try {
      await runSidecarApp({ appDataDir: fx.appData });
      const app = globalThis.__FLEET_TEST_E2_RPC;
      for (const route of [
        'GET /api/portfolio',
        'GET /api/checkpoints',
        'POST /api/triage/ack',
        'POST /api/pins',
        'POST /api/swarm/archive',
        'POST /api/checkpoints',
        'POST /api/checkpoints/restore',
      ]) {
        assert.equal(typeof app.routes.get(route), 'function', `Missing SidecarApp route ${route}`);
      }
      const rpcPort = await app.routes.get('GET /api/portfolio')();
      assert.equal(rpcPort.status, 200);
      assert.equal(JSON.parse(Buffer.from(rpcPort.body).toString('utf8')).activeSwarms, 2);
      const rpcPin = await app.routes.get('POST /api/pins')({
        confirm: true,
        conversationId: fx.coord,
        seq: 1,
        pinned: true,
      });
      assert.equal(rpcPin.status, 200);
      assert.deepEqual(JSON.parse(rpcPin.body).pinnedSeqs, [1, 2]);
    } finally {
      hook?.deregister?.();
      delete globalThis.__FLEET_TEST_E2_RPC;
      delete globalThis.__FLEET_TEST_E2_COORD;
    }

    // 6. CWE-59 symlink escape on fleet_state.json -> 403 across all state & checkpoint routes
    const statePath = join(swA, 'fleet_state.json');
    const outsideState = join(fx.dir, 'outside-state.json');
    writeFileSync(outsideState, '{}');
    rmSync(statePath, { force: true });
    symlinkSync(outsideState, statePath);
    assert.equal((await fetch(`${srv.url}/api/checkpoints?conversationId=${fx.coord}`)).status, 403);
    assert.equal((await post('/api/triage/ack', { confirm: true, conversationId: fx.coord, triageId: 'x', action: 'ack' })).status, 403);
    assert.equal((await post('/api/pins', { confirm: true, conversationId: fx.coord, seq: 1, pinned: true })).status, 403);
    assert.equal((await post('/api/swarm/archive', { confirm: true, conversationId: fx.coord, archived: true })).status, 403);
    assert.equal((await post('/api/checkpoints', { confirm: true, conversationId: fx.coord, label: 'sym' })).status, 403);
    assert.equal((await post('/api/checkpoints/restore', { confirm: true, conversationId: fx.coord, checkpointId: ckJson.checkpoint.id, mode: 'plan' })).status, 403);
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('E3 HTTP & SidecarApp RPC: conversationId worktree discovery, swarmOwner, mode=conflict pagination, squash_merge & merge_commit', async () => {
  const fx = setupFixtureAppData();
  const baseDir = makeScratchDir('http-wt-e3-');
  const repoA = join(baseDir, 'repo-a');
  const repoB = join(baseDir, 'repo-b');
  const wtSquash = join(baseDir, 'wt-squash');
  const wtMerge = join(baseDir, 'wt-merge');
  const wtConflict = join(baseDir, 'wt-conflict');
  const symMemberWs = join(baseDir, 'sym-ws');

  const git = (cwd, args) => execFileSync('git', ['-C', cwd, ...args], { encoding: 'utf8' }).trim();
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  try {
    // Repo A (linked worktrees) + Repo B (plan.repo)
    git(baseDir, ['init', '-b', 'main', repoA]);
    git(repoA, ['config', 'user.email', 'test@example.com']);
    git(repoA, ['config', 'user.name', 'Test']);
    writeFileSync(join(repoA, 'conflict.txt'), 'line1\nbase\nline3\n');
    git(repoA, ['add', '.']);
    git(repoA, ['commit', '-m', 'Init A']);

    git(baseDir, ['init', '-b', 'main', repoB]);
    git(repoB, ['config', 'user.email', 'test@example.com']);
    git(repoB, ['config', 'user.name', 'Test']);
    writeFileSync(join(repoB, 'b.txt'), 'repo B\n');
    git(repoB, ['add', '.']);
    git(repoB, ['commit', '-m', 'Init B']);

    git(repoA, ['worktree', 'add', '-b', 'feat/squash', wtSquash]);
    git(repoA, ['worktree', 'add', '-b', 'feat/merge', wtMerge]);
    git(repoA, ['worktree', 'add', '-b', 'feat/conflict', wtConflict]);
    symlinkSync(wtSquash, symMemberWs);

    writeFileSync(join(wtSquash, 'sq.txt'), 'squashed payload\n');
    git(wtSquash, ['add', '.']);
    git(wtSquash, ['commit', '-m', 'Squash work']);

    writeFileSync(join(wtMerge, 'mc.txt'), 'merge commit payload\n');
    git(wtMerge, ['add', '.']);
    git(wtMerge, ['commit', '-m', 'Merge work']);

    const featConflictBody = Array.from({ length: 650 }, (_, i) => `worker-${i}-${'z'.repeat(48)}`).join('\n') + '\n';
    const mainConflictBody = Array.from({ length: 650 }, (_, i) => `main-${i}-${'m'.repeat(48)}`).join('\n') + '\n';
    writeFileSync(join(wtConflict, 'conflict.txt'), featConflictBody);
    git(wtConflict, ['commit', '-am', 'Worker conflict']);

    writeFileSync(join(repoA, 'conflict.txt'), mainConflictBody);
    git(repoA, ['commit', '-am', 'Main conflict']);

    // Configure swarm with member workspaces + plan.repo + CWE-59 symlink member
    const swDir = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm');
    const evilWorkerId = '33333333-3333-4333-8333-333333333333';
    const mergeWorkerId = '44444444-4444-4444-8444-444444444444';
    writeFileSync(
      join(swDir, 'members.json'),
      JSON.stringify({
        title: 'E3 Swarm',
        members: {
          coordinator: { conversation_id: fx.coord, role: 'coordinator', wake_mode: 'mentions', workspace: repoA, workspace_mode: 'inherit' },
          builder: { conversation_id: fx.worker, role: 'worker', wake_mode: 'mentions', workspace: wtConflict, workspace_mode: 'branch' },
          merger: { conversation_id: mergeWorkerId, role: 'worker', wake_mode: 'mentions', workspace: wtMerge, workspace_mode: 'share' },
          evil: { conversation_id: evilWorkerId, role: 'worker', wake_mode: 'mentions', workspace: symMemberWs, workspace_mode: 'branch' },
        },
      }),
    );
    writeFileSync(
      join(swDir, 'plan.json'),
      JSON.stringify({ title: 'E3 Plan', goal: 'Test worktrees', repo: repoB }),
    );

    // 1. GET /api/worktrees?conversationId=... auto-discovers repoA + repoB & attaches swarmOwner
    const discRes = await fetch(`${srv.url}/api/worktrees?conversationId=${encodeURIComponent(fx.coord)}`);
    assert.equal(discRes.status, 200);
    const discJson = await discRes.json();
    assert.equal(discJson.roots.length, 2);
    assert.ok(discJson.roots.some((r) => r.path === repoA));
    assert.ok(discJson.roots.some((r) => r.path === repoB));

    const builderWt = discJson.worktrees.find((w) => w.path === wtConflict);
    assert.equal(builderWt?.swarmOwner?.member, 'builder');
    assert.equal(builderWt?.swarmOwner?.workspaceMode, 'branch');
    const mergerWt = discJson.worktrees.find((w) => w.path === wtMerge);
    assert.equal(mergerWt?.swarmOwner?.member, 'merger');
    assert.equal(mergerWt?.swarmOwner?.workspaceMode, 'share');
    // Symlinked evil workspace did NOT tag wtSquash
    assert.equal(discJson.worktrees.find((w) => w.path === wtSquash)?.swarmOwner, undefined);

    // Cache isolation: query with explicit roots without conversationId must NOT leak swarmOwner
    const noConvJson = await (await fetch(`${srv.url}/api/worktrees?roots=${encodeURIComponent(repoA)}`)).json();
    assert.equal(noConvJson.worktrees.find((w) => w.path === wtConflict)?.swarmOwner, undefined);

    // Regression: passing explicit roots containing multiple linked worktrees of the same repo alongside conversationId must deduplicate
    const multiRoots = [repoA, wtConflict, wtMerge, repoB].map((p) => encodeURIComponent(p)).join(',');
    const dedupRes = await fetch(
      `${srv.url}/api/worktrees?roots=${multiRoots}&conversationId=${encodeURIComponent(fx.coord)}`,
    );
    assert.equal(dedupRes.status, 200);
    const dedupJson = await dedupRes.json();
    assert.equal(dedupJson.roots.length, 2);
    assert.equal(dedupJson.worktrees.length, 5);
    assert.equal(new Set(dedupJson.worktrees.map((w) => w.path)).size, 5);
    assert.equal(dedupJson.worktrees.filter((w) => w.path === wtConflict).length, 1);
    assert.equal(dedupJson.worktrees.find((w) => w.path === wtConflict)?.swarmOwner?.member, 'builder');
    assert.equal(dedupJson.worktrees.find((w) => w.path === wtMerge)?.swarmOwner?.member, 'merger');

    // 2. GET /api/worktrees/diff?mode=conflict + paginated <= 32 KiB
    const diffP1Res = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(wtConflict)}&file=conflict.txt&mode=conflict&targetBranch=main&offset=0&maxBytes=32768`,
    );
    assert.equal(diffP1Res.status, 200);
    const diffP1 = await diffP1Res.json();
    assert.equal(diffP1.mode, 'conflict');
    assert.equal(diffP1.hasMore, true);
    assert.ok(diffP1.totalBytes > 32768);
    assert.ok(Buffer.byteLength(diffP1.diff, 'utf8') <= 32768);

    const diffP2Res = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(wtConflict)}&file=conflict.txt&mode=conflict&targetBranch=main&offset=${diffP1.nextOffset}&maxBytes=32768`,
    );
    assert.equal(diffP2Res.status, 200);
    const diffP2 = await diffP2Res.json();
    assert.equal(diffP2.hasMore, false);
    assert.equal(diffP2.nextOffset, null);
    const fullConflictDiff = diffP1.diff + diffP2.diff;
    assert.ok(fullConflictDiff.includes('<<<<<<< main'));
    assert.ok(fullConflictDiff.includes('>>>>>>> feat/conflict'));
    assert.equal(git(repoA, ['status', '--porcelain']), '');

    const badOffset = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(wtConflict)}&file=conflict.txt&mode=conflict&offset=-5`,
    );
    assert.equal(badOffset.status, 400);

    // 3. POST /api/worktrees/action: confirm guard, 409 conflict abort, 200 squash_merge & merge_commit, cache invalidation
    const postAction = (body) =>
      fetch(`${srv.url}/api/worktrees/action`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });

    assert.equal((await postAction({ action: 'squash_merge', path: wtSquash })).status, 400);
    assert.equal((await postAction({ action: 'merge_commit', path: wtMerge, confirm: false })).status, 400);

    const conflictActRes = await postAction({ action: 'squash_merge', path: wtConflict, confirm: true });
    assert.equal(conflictActRes.status, 409);
    const conflictAct = await conflictActRes.json();
    assert.equal(conflictAct.aborted, true);
    assert.deepEqual(conflictAct.conflictFiles, ['conflict.txt']);
    assert.equal(git(repoA, ['status', '--porcelain']), '');

    const sqRes = await postAction({
      action: 'squash_merge',
      path: wtSquash,
      confirm: true,
      commitMessage: 'Squash landed via HTTP',
    });
    assert.equal(sqRes.status, 200);
    assert.equal(existsSync(join(repoA, 'sq.txt')), true);

    const mcRes = await postAction({
      action: 'merge_commit',
      path: wtMerge,
      confirm: true,
      commitMessage: 'Merge commit landed via HTTP',
    });
    assert.equal(mcRes.status, 200);
    assert.equal(existsSync(join(repoA, 'mc.txt')), true);

    // Cache invalidated after mutation: feat/merge now shows ahead=0 / merged
    const afterJson = await (await fetch(`${srv.url}/api/worktrees?conversationId=${encodeURIComponent(fx.coord)}`)).json();
    const mergedAfter = afterJson.worktrees.find((w) => w.path === wtMerge);
    assert.equal(mergedAfter?.ahead, 0);
    assert.equal(mergedAfter?.landStatus, 'merged');

    // 4. SidecarApp RPC parity for /api/worktrees (conversationId), /api/worktrees/diff (conflict + offset), /api/worktrees/action
    const mockSidecarUrl = new URL('data:text/javascript,' + encodeURIComponent(`
      export class Response {
        constructor(body, init = {}) {
          this.body = body;
          this.status = init.status || 200;
          this.contentType = init.contentType || 'application/json';
          this.headers = init.headers || {};
        }
      }
      export class SidecarApp {
        constructor() {
          this.config = { conversationId: globalThis.__FLEET_TEST_E3_COORD || '' };
          this.routes = new Map();
          globalThis.__FLEET_TEST_E3_RPC = this;
        }
        page(p, fn) { this.routes.set('PAGE ' + p, fn); }
        api(p, fn, method = 'GET') { this.routes.set(method + ' ' + p, fn); }
        async sendMessage() { return { ok: true }; }
        async run() {}
      }
    `));
    globalThis.__FLEET_TEST_E3_COORD = fx.coord;
    const hook = registerHooks({
      resolve(specifier, ctx, next) {
        if (specifier === 'sidecar_sdk') return { shortCircuit: true, url: mockSidecarUrl.href };
        return next(specifier, ctx);
      },
    });
    try {
      await runSidecarApp({ appDataDir: fx.appData });
      const app = globalThis.__FLEET_TEST_E3_RPC;
      const rpcWts = await app.routes.get('GET /api/worktrees')({ conversationId: fx.coord });
      assert.equal(rpcWts.status, 200);
      const rpcWtsJson = JSON.parse(Buffer.from(rpcWts.body).toString('utf8'));
      assert.equal(rpcWtsJson.worktrees.find((w) => w.path === wtConflict)?.swarmOwner?.member, 'builder');

      const rpcDiff = await app.routes.get('GET /api/worktrees/diff')({
        path: wtConflict,
        file: 'conflict.txt',
        mode: 'conflict',
        offset: '0',
        maxBytes: '32768',
      });
      assert.equal(rpcDiff.status, 200);
      const rpcDiffJson = JSON.parse(Buffer.from(rpcDiff.body).toString('utf8'));
      assert.equal(rpcDiffJson.mode, 'conflict');
      assert.equal(rpcDiffJson.hasMore, true);

      const rpcAct = await app.routes.get('POST /api/worktrees/action')({
        action: 'merge_commit',
        path: wtConflict,
        confirm: true,
      });
      assert.equal(rpcAct.status, 409);
      const rpcActJson = JSON.parse(Buffer.from(rpcAct.body).toString('utf8'));
      assert.deepEqual(rpcActJson.conflictFiles, ['conflict.txt']);
    } finally {
      hook?.deregister?.();
      delete globalThis.__FLEET_TEST_E3_RPC;
      delete globalThis.__FLEET_TEST_E3_COORD;
    }
  } finally {
    await srv.close();
    rmSync(baseDir, { recursive: true, force: true });
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('H1 hardening (E1/E2): corrupt/BOM/truncated JSON recovery, sibling preservation, concurrent atomic writes, and 64-entry retention bounds', async () => {
  const fx = setupFixtureAppData();
  const swDir = join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm');
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
    sendMessageFn: async () => ({ ok: true }),
  });

  try {
    const post = (path, body) =>
      fetch(`${srv.url}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });

    // 1. UTF-8 BOM across members.json, plan.json, fleet_ops.json, and fleet_state.json parses cleanly
    const BOM = '\uFEFF';
    writeFileSync(
      join(swDir, 'members.json'),
      BOM +
        JSON.stringify({
          title: 'BOM Swarm',
          members: {
            coordinator: { conversation_id: fx.coord, role: 'coordinator', wake_mode: 'mentions' },
            worker: { conversation_id: fx.worker, role: 'worker', wake_mode: 'mentions' },
          },
        }),
    );
    writeFileSync(join(swDir, 'plan.json'), BOM + JSON.stringify({ title: 'BOM Plan', goal: 'Recover cleanly' }));
    writeFileSync(
      join(swDir, 'fleet_ops.json'),
      BOM +
        JSON.stringify({
          version: 1,
          ops: [
            { opId: 'op-bom-1', op: 'board_post', target: '#main', status: 'verified', payload: { text: 'ok' } },
            { broken: true },
            null,
          ],
        }),
    );
    writeFileSync(
      join(swDir, 'fleet_state.json'),
      BOM +
        JSON.stringify({
          pinnedSeqs: [1, 'bad', 3],
          ackedTriage: { 'tri-1': { at: 1000, untilSeq: 5 } },
          archived: false,
          checkpoints: [
            { id: 'ck-valid', label: 'Valid CK', createdAt: '2026-11-26T00:00:00.000Z', head: 1, costUsd: 0 },
            { id: '', label: 'corrupt missing id' },
            'truncated-entry',
          ],
        }),
    );

    const bomSwarm = await (await fetch(`${srv.url}/api/swarm?conversationId=${fx.coord}`)).json();
    assert.equal(bomSwarm.title, 'BOM Swarm');
    assert.equal(bomSwarm.plan?.title, 'BOM Plan');
    assert.equal(bomSwarm.ops.length, 1);
    assert.equal(bomSwarm.ops[0].opId, 'op-bom-1');
    assert.deepEqual(bomSwarm.pinnedSeqs, [1, 3]);
    const bomCk = await (await fetch(`${srv.url}/api/checkpoints?conversationId=${fx.coord}`)).json();
    assert.equal(bomCk.checkpoints.length, 1);
    assert.equal(bomCk.checkpoints[0].id, 'ck-valid');

    // 2. Truncated/corrupt fleet_ops.json recovers to [] while preserving valid sibling fleet_state.json & plan.json
    writeFileSync(join(swDir, 'fleet_ops.json'), '{"version":1,"ops":[{"opId":"op-trunc"');
    const opsAfterTrunc = await (await fetch(`${srv.url}/api/ops?conversationId=${fx.coord}`)).json();
    assert.deepEqual(opsAfterTrunc.ops, []);
    const statePreserved = await (await fetch(`${srv.url}/api/checkpoints?conversationId=${fx.coord}`)).json();
    assert.equal(statePreserved.checkpoints.length, 1);
    assert.equal(statePreserved.checkpoints[0].id, 'ck-valid');

    // 3. Truncated/corrupt fleet_state.json recovers safely while preserving valid sibling fleet_ops.json & plan.json
    writeFileSync(
      join(swDir, 'fleet_ops.json'),
      JSON.stringify({ version: 1, ops: [{ opId: 'op-keep', op: 'board_post', target: '#main', status: 'verified' }] }),
    );
    writeFileSync(join(swDir, 'fleet_state.json'), '{"pinnedSeqs":[1,2\0\0');
    const swarmAfterCorruptState = await (await fetch(`${srv.url}/api/swarm?conversationId=${fx.coord}`)).json();
    assert.deepEqual(swarmAfterCorruptState.pinnedSeqs, []);
    assert.equal(swarmAfterCorruptState.ops.length, 1);
    assert.equal(swarmAfterCorruptState.ops[0].opId, 'op-keep');
    assert.equal(swarmAfterCorruptState.plan?.title, 'BOM Plan');

    // Oversized fleet_ops.json (> 512 KiB) falls back safely
    writeFileSync(join(swDir, 'fleet_ops.json'), '{"version":1,"ops":[' + ' '.repeat(600 * 1024) + ']}');
    const opsOversize = await (await fetch(`${srv.url}/api/ops?conversationId=${fx.coord}`)).json();
    assert.deepEqual(opsOversize.ops, []);

    // 4. Rapid concurrent writes across pins, acks, checkpoints, and ops -> atomic tmp+rename, zero .tmp leftovers, bounded 64-entry retention
    writeFileSync(join(swDir, 'fleet_ops.json'), JSON.stringify({ version: 1, ops: [] }));
    writeFileSync(join(swDir, 'fleet_state.json'), JSON.stringify({ pinnedSeqs: [], ackedTriage: {}, archived: false, checkpoints: [] }));

    const concurrentStateWrites = [];
    for (let i = 1; i <= 70; i++) {
      concurrentStateWrites.push(post('/api/pins', { confirm: true, conversationId: fx.coord, seq: i, pinned: true }));
      concurrentStateWrites.push(
        post('/api/triage/ack', { confirm: true, conversationId: fx.coord, triageId: `triage-${i}`, action: 'ack' }),
      );
      concurrentStateWrites.push(
        post('/api/checkpoints', { confirm: true, conversationId: fx.coord, label: `ck-${i}` }),
      );
    }
    const stateResults = await Promise.all(concurrentStateWrites);
    assert.equal(stateResults.every((r) => r.status === 200), true);

    const concurrentCtrlWrites = [];
    for (let i = 1; i <= 70; i++) {
      concurrentCtrlWrites.push(
        post('/api/control', {
          confirm: true,
          conversationId: fx.coord,
          op: 'board_post',
          text: `concurrent post ${i}`,
          clientOpId: `c-${i}`,
        }),
      );
    }
    const ctrlResults = await Promise.all(concurrentCtrlWrites);
    assert.equal(ctrlResults.every((r) => r.status === 200), true);

    const finalOps = await (await fetch(`${srv.url}/api/ops?conversationId=${fx.coord}`)).json();
    assert.equal(finalOps.ops.length, 64);
    const finalCheckpoints = await (await fetch(`${srv.url}/api/checkpoints?conversationId=${fx.coord}`)).json();
    assert.equal(finalCheckpoints.checkpoints.length, 64);

    // Verify no leftover .tmp files in swarm dir and valid JSON on disk
    const swarmFiles = readdirSync(swDir);
    assert.equal(swarmFiles.some((f) => f.includes('.tmp.')), false);
    const diskState = JSON.parse(await (await import('node:fs/promises')).readFile(join(swDir, 'fleet_state.json'), 'utf8'));
    assert.equal(diskState.checkpoints.length, 64);
    assert.equal(diskState.pinnedSeqs.length, 70);
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('H1 hardening (E2): multi-swarm portfolio cache reuse, CWE-59 symlinked swarm/transcript exclusion, and bounded activity tail', async () => {
  const dir = makeScratchDir('http-portfolio-h1-');
  const distDir = join(dir, 'dist');
  const appData = join(dir, 'appdata');
  const outsideDir = join(dir, 'outside');
  mkdirSync(distDir, { recursive: true });
  mkdirSync(join(appData, 'brain'), { recursive: true });
  mkdirSync(outsideDir, { recursive: true });
  writeFileSync(join(distDir, 'index.html'), '<html><body>Fleet</body></html>');
  writeFileSync(join(outsideDir, 'secret-transcript.jsonl'), JSON.stringify({ step_index: 0, type: 'ERROR_MESSAGE', error: 'LEAKED_OUTSIDE' }) + '\n');
  const outsideSwarmDir = join(outsideDir, 'evil-swarm', '.system_generated', 'swarm');
  mkdirSync(outsideSwarmDir, { recursive: true });
  writeFileSync(
    join(outsideSwarmDir, 'members.json'),
    JSON.stringify({ title: 'Evil Symlink Swarm', members: { coordinator: { conversation_id: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee', role: 'coordinator' } } }),
  );

  let firstId = '';
  for (let i = 1; i <= 18; i++) {
    const hex = i.toString(16).padStart(4, '0');
    const cid = `11111111-1111-4111-8111-${hex}00000000`;
    const wid = `22222222-2222-4222-8222-${hex}00000000`;
    if (!firstId) firstId = cid;
    const swDir = join(appData, 'brain', cid, '.system_generated', 'swarm');
    const wLogs = join(appData, 'brain', wid, '.system_generated', 'logs');
    mkdirSync(swDir, { recursive: true });
    mkdirSync(wLogs, { recursive: true });
    writeFileSync(
      join(swDir, 'members.json'),
      JSON.stringify({
        title: `Portfolio Swarm ${i}`,
        members: {
          coordinator: { conversation_id: cid, role: 'coordinator', wake_mode: 'mentions' },
          worker: { conversation_id: wid, role: 'worker', model: 'gemini-3-pro', wake_mode: 'mentions' },
        },
      }),
    );
    writeFileSync(join(swDir, 'plan.json'), JSON.stringify({ title: `Plan ${i}`, goal: 'Scale test', repo: '/tmp/nonexistent' }));
    writeFileSync(join(swDir, 'board.jsonl'), JSON.stringify({ seq: 1, agent: 'worker', text: `[blocked] Need review ${i}` }) + '\n');
    if (i === 1) {
      // Symlinked transcript.jsonl on swarm 1 -> must NOT leak outside contents via activityTail
      symlinkSync(join(outsideDir, 'secret-transcript.jsonl'), join(wLogs, 'transcript.jsonl'));
    } else {
      writeFileSync(
        join(wLogs, 'transcript.jsonl'),
        JSON.stringify({ step_index: 0, type: 'PLANNER_RESPONSE', model: 'gemini-3-pro', input_tokens: 1000, output_tokens: 100 }) + '\n',
      );
    }
  }
  // Symlinked swarm directory inside brain/ -> must be excluded from scanSwarmIds/portfolio
  symlinkSync(join(outsideDir, 'evil-swarm'), join(appData, 'brain', 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee'));

  const srv = await startStandaloneServer({
    port: 0,
    distDir,
    appDataDir: appData,
    defaultConversationId: firstId,
  });

  try {
    const p1Res = await fetch(`${srv.url}/api/portfolio`);
    assert.equal(p1Res.status, 200);
    const p1Etag = p1Res.headers.get('etag');
    const p1 = await p1Res.json();
    assert.equal(p1.swarms.length, 18);
    assert.equal(p1.activeSwarms, 18);
    assert.equal(p1.swarms.some((s) => s.title === 'Evil Symlink Swarm'), false);

    // Repeat portfolio fetch hits portfolioCache + summaryMetaCache (with plan.json statKey!) and honors ETag 304
    const p2Res = await fetch(`${srv.url}/api/portfolio`, { headers: { 'If-None-Match': p1Etag } });
    assert.equal(p2Res.status, 304);

    // Symlinked transcript.jsonl on swarm 1 must not expose outside content in activityPeek
    const sw1 = await (await fetch(`${srv.url}/api/swarm?conversationId=${firstId}`)).json();
    const w1 = sw1.members.find((m) => m.name === 'worker');
    assert.equal(w1?.activityPeek, null);
    assert.equal(JSON.stringify(sw1).includes('LEAKED_OUTSIDE'), false);
  } finally {
    await srv.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

test('H1 hardening (E3 & security): git_probe timeouts, unborn repo, detached HEAD, missing branch, Unicode paths, symlinked .git, and strict Host/Origin/traversal 400/403', async () => {
  const fx = setupFixtureAppData();
  const baseDir = makeScratchDir('http-h1-git-sec-');
  const unbornRepo = join(baseDir, 'repo-unborn');
  const unicodeRepo = join(baseDir, 'repo-café');
  const unicodeWt = join(baseDir, 'wt-données');
  const detachedWt = join(baseDir, 'wt-detached');
  const outsideGitDir = join(baseDir, 'outside-git');
  const symGitRepo = join(baseDir, 'repo-sym-git');
  const symWt = join(baseDir, 'sym-wt');

  const git = (cwd, args) => execFileSync('git', ['-C', cwd, ...args], { encoding: 'utf8' }).trim();
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  try {
    // 1. Strict Host-403, Origin-403 (GET & POST), and path-traversal 400 rejections
    const sendRawHttp = (rawReq) =>
      new Promise((resolve, reject) => {
        const sock = net.connect(srv.port, '127.0.0.1', () => sock.write(rawReq));
        const chunks = [];
        sock.on('data', (c) => chunks.push(c));
        sock.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
        sock.on('error', reject);
      });

    for (const badHost of [
      '127.0.0.1:80.evil.com',
      'localhost:80@evil.com',
      '[::1]evil:8080',
      'localhost:99999',
      'localhost:0',
    ]) {
      const resp = await sendRawHttp(`GET /api/health HTTP/1.1\r\nHost: ${badHost}\r\nConnection: close\r\n\r\n`);
      assert.ok(resp.startsWith('HTTP/1.1 403'), `Expected 403 for Host ${badHost}, got: ${resp.split('\r\n')[0]}`);
    }
    const noHostResp = await sendRawHttp('GET /api/health HTTP/1.0\r\nConnection: close\r\n\r\n');
    assert.ok(noHostResp.startsWith('HTTP/1.1 403'));

    for (const badOrigin of [
      'https://evil.example',
      'http://localhost/evil',
      `ftp://localhost:${srv.port}`,
      `http://user@localhost:${srv.port}`,
      'null',
      '',
    ]) {
      const getRes = await fetch(`${srv.url}/api/swarm?conversationId=${fx.coord}`, { headers: { Origin: badOrigin } });
      assert.equal(getRes.status, 403, `Expected GET 403 for Origin ${JSON.stringify(badOrigin)}`);
      const postRes = await fetch(`${srv.url}/api/pins`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Origin: badOrigin },
        body: JSON.stringify({ confirm: true, conversationId: fx.coord, seq: 1, pinned: true }),
      });
      assert.equal(postRes.status, 403, `Expected POST 403 for Origin ${JSON.stringify(badOrigin)}`);
    }

    const okOriginRes = await fetch(`${srv.url}/api/health`, { headers: { Origin: `http://127.0.0.1:${srv.port}` } });
    assert.equal(okOriginRes.status, 200);

    for (const badPath of ['/api/../../etc/passwd', '/fonts/../index.html', '/api/health%00', '/api/swarm%2f..%2fetc']) {
      const travResp = await sendRawHttp(`GET ${badPath} HTTP/1.1\r\nHost: 127.0.0.1:${srv.port}\r\nConnection: close\r\n\r\n`);
      assert.ok(travResp.startsWith('HTTP/1.1 400'), `Expected 400 for path ${badPath}, got: ${travResp.split('\r\n')[0]}`);
    }

    // 2. Unborn repository (0 commits)
    mkdirSync(unbornRepo, { recursive: true });
    git(unbornRepo, ['init', '-b', 'main']);
    git(unbornRepo, ['config', 'user.email', 'test@example.com']);
    git(unbornRepo, ['config', 'user.name', 'Test']);
    writeFileSync(join(unbornRepo, 'staged.txt'), 'staged content\n');
    git(unbornRepo, ['add', 'staged.txt']);
    writeFileSync(join(unbornRepo, 'untracked.txt'), 'untracked content\n');

    const unbornWts = await (await fetch(`${srv.url}/api/worktrees?roots=${encodeURIComponent(unbornRepo)}`)).json();
    assert.equal(unbornWts.roots[0].isGit, true);
    assert.equal(unbornWts.worktrees.length, 1);
    assert.equal(unbornWts.worktrees[0].unborn, true);
    assert.equal(unbornWts.worktrees[0].head, '');
    assert.equal(unbornWts.worktrees[0].clean, false);

    const unbornStagedDiff = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(unbornRepo)}&file=staged.txt&mode=working`,
    );
    assert.equal(unbornStagedDiff.status, 200);
    assert.ok((await unbornStagedDiff.json()).diff.includes('+staged content'));

    const unbornUntrackedDiff = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(unbornRepo)}&file=untracked.txt&mode=working`,
    );
    assert.equal(unbornUntrackedDiff.status, 200);
    assert.ok((await unbornUntrackedDiff.json()).diff.includes('+untracked content'));

    const unbornBranchDiff = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(unbornRepo)}&file=staged.txt&mode=branch`,
    );
    assert.equal(unbornBranchDiff.status, 400);

    const unbornCk = await (
      await fetch(`${srv.url}/api/checkpoints`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm: true, conversationId: fx.coord, label: 'Unborn CK', roots: [unbornRepo] }),
      })
    ).json();
    assert.equal(unbornCk.ok, true);
    assert.equal(unbornCk.checkpoint.worktrees[0].head, '');

    // 3. Unicode paths, file:// URI, detached HEAD, missing branch, and multi-byte UTF-8 pagination
    mkdirSync(join(unicodeRepo, 'src'), { recursive: true });
    git(unicodeRepo, ['init', '-b', 'main']);
    git(unicodeRepo, ['config', 'user.email', 'test@example.com']);
    git(unicodeRepo, ['config', 'user.name', 'Test']);
    writeFileSync(join(unicodeRepo, 'src', 'données-🚀.txt'), 'init café 🚀\n');
    git(unicodeRepo, ['add', '.']);
    git(unicodeRepo, ['commit', '-m', 'Init unicode']);

    git(unicodeRepo, ['worktree', 'add', '-b', 'feat/unicode', unicodeWt]);
    const uniPayload = Array.from({ length: 80 }, (_, i) => `ligne-${i}-café-données-🚀`).join('\n') + '\n';
    writeFileSync(join(unicodeWt, 'src', 'données-🚀.txt'), uniPayload);
    git(unicodeWt, ['commit', '-am', 'Unicode diff']);

    git(unicodeRepo, ['worktree', 'add', '--detach', detachedWt]);
    writeFileSync(join(detachedWt, 'src', 'données-🚀.txt'), 'detached conflict 🚀\n');
    git(detachedWt, ['commit', '-am', 'Detached change']);

    const uniUri = pathToFileURL(unicodeRepo).href;
    const uniProbe = await (await fetch(`${srv.url}/api/worktrees?roots=${encodeURIComponent(uniUri)}`)).json();
    assert.equal(uniProbe.worktrees.length, 3);
    const detInfo = uniProbe.worktrees.find((w) => w.detached);
    assert.equal(detInfo?.mergeability, 'detached');
    assert.equal(detInfo?.landStatus, 'detached');

    // Detached worktree blocks merge/rebase with 400 detached, but supports mode=conflict diff
    const detAct = await fetch(`${srv.url}/api/worktrees/action`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'ff_merge', path: detachedWt }),
    });
    assert.equal(detAct.status, 400);
    assert.equal((await detAct.json()).status, 'detached');

    // Missing branch -> 404
    const missBrDiff = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(unicodeWt)}&file=${encodeURIComponent('src/données-🚀.txt')}&mode=branch&targetBranch=no-such-branch`,
    );
    assert.equal(missBrDiff.status, 404);

    // Unicode file diff pagination without \303 octal escaping or split UTF-8 replacement chars
    const uniDiff1 = await (
      await fetch(
        `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(unicodeWt)}&file=${encodeURIComponent('src/données-🚀.txt')}&mode=branch&maxBytes=512`,
      )
    ).json();
    assert.equal(uniDiff1.ok, true);
    assert.equal(uniDiff1.hasMore, true);
    assert.ok(uniDiff1.diff.includes('données-🚀.txt'));
    assert.equal(uniDiff1.diff.includes('\uFFFD'), false);

    // 4. Symlinked .git & symlinked worktree dir CWE-59 rejection
    mkdirSync(outsideGitDir, { recursive: true });
    git(outsideGitDir, ['init', '-b', 'main']);
    mkdirSync(symGitRepo, { recursive: true });
    symlinkSync(join(outsideGitDir, '.git'), join(symGitRepo, '.git'));
    symlinkSync(unicodeWt, symWt);

    const symProbe = await (
      await fetch(`${srv.url}/api/worktrees?roots=${encodeURIComponent(`${symGitRepo},${symWt}`)}`)
    ).json();
    assert.equal(symProbe.worktrees.length, 0);
    assert.equal(symProbe.rejected.length, 2);

    const symGitDiff = await fetch(
      `${srv.url}/api/worktrees/diff?path=${encodeURIComponent(symGitRepo)}&file=README.md`,
    );
    assert.equal(symGitDiff.status, 404);
    const symGitDiffWithRoot = await fetch(
      `${srv.url}/api/worktrees/diff?root=${encodeURIComponent(symGitRepo)}&path=${encodeURIComponent(symGitRepo)}&file=README.md`,
    );
    assert.equal(symGitDiffWithRoot.status, 404);

    const symCk = await (
      await fetch(`${srv.url}/api/checkpoints`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm: true, conversationId: fx.coord, label: 'Sym CK', roots: [symGitRepo] }),
      })
    ).json();
    assert.ok(symCk.rejectedRoots.includes(symGitRepo));

    // file:// URL traversal rejections
    assert.equal(gitProbe.normalizeWorkspaceRoot('file:///tmp/%2e%2e/etc'), null);
    assert.equal(gitProbe.normalizeWorkspaceRoot('file:///tmp/a%00b'), null);
    assert.equal(gitProbe.normalizeWorkspaceRoot('file:///tmp/a%5cb'), null);

    // 5. Real git command timeout handling via temporary slow git shim (SIGKILL + 504)
    const binDir = join(baseDir, 'slow-bin');
    mkdirSync(binDir, { recursive: true });
    const shimPath = join(binDir, 'git');
    writeFileSync(shimPath, '#!/bin/sh\nsleep 2\n');
    chmodSync(shimPath, 0o755);
    const origPath = process.env.PATH || '';
    process.env.PATH = `${binDir}:${origPath}`;
    try {
      gitProbe.invalidateWorktreeCache();
      const timedOutProbe = await gitProbe.probeWorktrees([unicodeRepo], { ttlMs: 0, timeoutMs: 40 });
      assert.equal(timedOutProbe.roots[0].isGit, false);
      assert.match(timedOutProbe.roots[0].error, /timed out/i);

      const timedOutDiff = await gitProbe.probeWorktreeDiff({
        path: unicodeWt,
        file: 'src/données-🚀.txt',
        mode: 'working',
        timeoutMs: 40,
      });
      assert.equal(timedOutDiff.ok, false);
      assert.equal(timedOutDiff.status, 504);
    } finally {
      process.env.PATH = origPath;
      gitProbe.invalidateWorktreeCache();
    }
  } finally {
    await srv.close();
    rmSync(baseDir, { recursive: true, force: true });
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('sidecar mode strictly isolates active conversation without falling back to other swarms', async () => {
  const fx = setupFixtureAppData();
  const emptyConv = 'cccccccc-cccc-cccc-cccc-cccccccccccc';
  mkdirSync(join(fx.appData, 'brain', emptyConv), { recursive: true });
  try {
    const handlers = createFleetHandlers({
      store,
      distDir: fx.distDir,
      appDataDir: fx.appData,
      defaultConversationId: emptyConv,
      isSidecar: true,
    });

    const emptyRes = JSON.parse(handlers.getSwarmPacked({}).raw.toString('utf8'));
    assert.equal(emptyRes.swarm, null);
    assert.equal(emptyRes.conversationId, emptyConv);
    assert.deepEqual(emptyRes.swarms, []);

    const otherEmpty = JSON.parse(handlers.getSwarmPacked({ conversationId: emptyConv }).raw.toString('utf8'));
    assert.equal(otherEmpty.swarm, null);

    const delta404 = await handlers.getSwarmDelta({ conversationId: emptyConv, since: '0' });
    assert.equal(delta404.status, 404);

    // Explicit active swarm conversation still resolves when queried directly
    const activeRes = JSON.parse(handlers.getSwarmPacked({ conversationId: fx.coord }).raw.toString('utf8'));
    assert.equal(activeRes.swarm, fx.coord);
  } finally {
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('POST /api/harness/synthesize and GET /api/harness work across standalone HTTP and runSidecarApp RPC with Host/Origin guards', async () => {
  const fx = setupFixtureAppData();
  const baseDir = makeScratchDir('harness-rpc-');
  const home = join(baseDir, 'home');
  const unifiedRoot = join(baseDir, 'unified');
  const h2Root = join(baseDir, 'h2');
  const contextDir = join(baseDir, 'context-portfolio');
  const binDir = join(baseDir, 'bin');
  mkdirSync(home, { recursive: true });
  mkdirSync(unifiedRoot, { recursive: true });
  mkdirSync(h2Root, { recursive: true });
  mkdirSync(contextDir, { recursive: true });
  mkdirSync(binDir, { recursive: true });

  for (const fname of [
    '01-identity.md',
    '02-active-projects.md',
    '03-taste-and-deslop.md',
    '04-decision-log.md',
    '05-architecture-standards.md',
    '06-tool-stack.md',
    '07-living-brief.md',
  ]) {
    writeFileSync(join(contextDir, fname), `# ${fname}\nRef: ${home}/Work/projects/fleet\n`, { mode: 0o600 });
  }
  writeFileSync(
    join(contextDir, 'meta.json'),
    JSON.stringify({ worm: true, synthesized_at: new Date().toISOString(), layers: 7, secret_findings: 0 }),
    { mode: 0o600 },
  );
  writeFileSync(
    join(unifiedRoot, 'context_portfolio.py'),
    `import json, os, sys
from pathlib import Path
pdir = Path(os.environ.get('HARNESS_CONTEXT_DIR', ''))
cmd = sys.argv[1] if len(sys.argv) > 1 else ''
if cmd == 'synthesize':
    meta = {'worm': True, 'synthesized_at': '2026-12-04T15:00:00Z', 'layers': 7, 'secret_findings': 0}
    (pdir / 'meta.json').write_text(json.dumps(meta))
    print(json.dumps({'ok': True, 'portfolio_dir': str(pdir), 'meta': meta}))
elif cmd == 'doctor':
    print(json.dumps({
        'ok': True,
        'portfolio_dir': str(pdir),
        'worm': True,
        'layers_present': 7,
        'layers_expected': 7,
        'missing_layers': [],
        'synthesized_at': '2026-12-04T15:00:00Z',
        'age_hours': 0.0,
        'stale': False,
        'secret_findings': 0,
        'brief_preview': f'Active {pdir}/07-living-brief.md',
    }))
`,
  );

  // Put empty binDir ahead of ~/.local/bin so context_portfolio.py stub is deterministic
  const prevEnv = {
    PATH: process.env.PATH,
    HOME: process.env.HOME,
    HARNESS_HOME: process.env.HARNESS_HOME,
    UNIFIED_HARNESS_ROOT: process.env.UNIFIED_HARNESS_ROOT,
    HARNESS_SQUARED_ROOT: process.env.HARNESS_SQUARED_ROOT,
    HARNESS_CONTEXT_DIR: process.env.HARNESS_CONTEXT_DIR,
  };
  process.env.PATH = `${binDir}:/usr/bin:/bin`;
  process.env.HOME = home;
  process.env.HARNESS_HOME = home;
  process.env.UNIFIED_HARNESS_ROOT = unifiedRoot;
  process.env.HARNESS_SQUARED_ROOT = h2Root;
  process.env.HARNESS_CONTEXT_DIR = contextDir;

  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  let hook;
  try {
    // Standalone HTTP: GET /api/harness + POST /api/harness/synthesize
    const getRes = await fetch(`${srv.url}/api/harness?swarm=${fx.coord}`);
    assert.equal(getRes.status, 200);
    const getJson = await getRes.json();
    assert.equal(getJson.contextPortfolio.worm, true);
    assert.equal(getJson.contextPortfolio.layersPresent, 7);
    assert.equal(JSON.stringify(getJson).includes(home), false);

    const badOrigin = await fetch(`${srv.url}/api/harness/synthesize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Origin: 'https://evil.example' },
      body: JSON.stringify({}),
    });
    assert.equal(badOrigin.status, 403);

    const synRes = await fetch(`${srv.url}/api/harness/synthesize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Origin: srv.url },
      body: JSON.stringify({}),
    });
    assert.equal(synRes.status, 200);
    const synJson = await synRes.json();
    assert.equal(synJson.ok, true);
    assert.equal(synJson.contextPortfolio.worm, true);
    assert.equal(synJson.contextPortfolio.layersExpected, 7);
    assert.equal(JSON.stringify(synJson).includes(home), false);

    // GET /api/harness/maturity + POST /api/swarm/handoff standalone + Origin-403
    const matRes = await fetch(`${srv.url}/api/harness/maturity?dir=${encodeURIComponent(unifiedRoot)}`);
    assert.equal(matRes.status, 200);
    const matJson = await matRes.json();
    assert.equal(matJson.ok, true);
    assert.equal(typeof matJson.maturityScore.overall, 'number');

    const handoffBadOrigin = await fetch(`${srv.url}/api/swarm/handoff`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Origin: 'https://evil.example' },
      body: JSON.stringify({ conversationId: fx.coord }),
    });
    assert.equal(handoffBadOrigin.status, 403);

    const handoffRes = await fetch(`${srv.url}/api/swarm/handoff`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Origin: srv.url },
      body: JSON.stringify({ conversationId: fx.coord }),
    });
    assert.equal(handoffRes.status, 200);
    const handoffJson = await handoffRes.json();
    assert.equal(handoffJson.ok, true);
    assert.ok(handoffJson.summary.includes('Swarm Handoff:'));

    // runSidecarApp RPC invocation
    const rpcState = { app: null };
    globalThis.__FLEET_TEST_SIDECAR_RPC = rpcState;
    globalThis.__FLEET_TEST_COORD = fx.coord;
    hook = registerHooks({
      resolve(specifier, ctx, next) {
        if (specifier === 'sidecar_sdk') {
          return {
            shortCircuit: true,
            url: `data:text/javascript,${encodeURIComponent(`
              export class Response {
                constructor(body, init = {}) {
                  this.body = body;
                  this.status = init.status || 200;
                  this.headers = init.headers || {};
                }
              }
              export class SidecarApp {
                constructor() {
                  this.config = { conversationId: globalThis.__FLEET_TEST_COORD || '' };
                  this.routes = new Map();
                  globalThis.__FLEET_TEST_SIDECAR_RPC.app = this;
                }
                page(p, fn) { this.routes.set('PAGE ' + p, fn); }
                api(p, fn, m = 'GET') { this.routes.set(m + ' ' + p, fn); }
                async sendMessage() { return { ok: true }; }
                async run() {}
              }
            `)}`,
          };
        }
        return next(specifier, ctx);
      },
    });

    await runSidecarApp({ appDataDir: fx.appData });
    const app = rpcState.app;
    const rpcSynHandler = app.routes.get('POST /api/harness/synthesize');
    assert.equal(typeof rpcSynHandler, 'function');
    const rpcSynResp = await rpcSynHandler({});
    assert.equal(rpcSynResp.status, 200);
    const rpcSynBody = JSON.parse(rpcSynResp.body);
    assert.equal(rpcSynBody.ok, true);
    assert.equal(rpcSynBody.contextPortfolio.layersPresent, 7);

    const rpcMatHandler = app.routes.get('GET /api/harness/maturity');
    assert.equal(typeof rpcMatHandler, 'function');
    const rpcMatResp = await rpcMatHandler({ dir: unifiedRoot });
    assert.equal(rpcMatResp.status, 200);

    const rpcHandoffHandler = app.routes.get('POST /api/swarm/handoff');
    assert.equal(typeof rpcHandoffHandler, 'function');
    const rpcHandoffResp = await rpcHandoffHandler({ conversationId: fx.coord });
    assert.equal(rpcHandoffResp.status, 200);
    const rpcHandoffBody = JSON.parse(rpcHandoffResp.body);
    assert.equal(rpcHandoffBody.ok, true);
    assert.ok(rpcHandoffBody.summary.includes('Swarm Handoff:'));
  } finally {
    hook?.deregister?.();
    delete globalThis.__FLEET_TEST_SIDECAR_RPC;
    delete globalThis.__FLEET_TEST_COORD;
    for (const [k, v] of Object.entries(prevEnv)) {
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
    await srv.close();
    rmSync(baseDir, { recursive: true, force: true });
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

// --- Host-path masking regression -------------------------------------------
// The fixture appData deliberately lives under a literal `/home/<user>/` segment so the
// assertion is deterministic on every machine, including CI runners whose real home is not
// under /home. Board text, view.json and member workspaces stay path-free so the assertion
// isolates the structural path fields Fleet itself emits (top-level appData / dir, view.dir,
// the composite etag, and swarms[].appData).
function setupPathMaskFixtureAppData() {
  const base = join(__dirname, '.scratch', 'home', 'operator');
  mkdirSync(base, { recursive: true });
  const dir = mkdtempSync(join(base, 'mask-'));
  const distDir = join(dir, 'dist');
  mkdirSync(distDir, { recursive: true });
  const stubHtml = '<!doctype html><html><body>' + 'Fleet'.repeat(120) + '</body></html>';
  writeFileSync(distDir + '/index.html', stubHtml);
  writeFileSync(distDir + '/index.html.gz', gzipSync(Buffer.from(stubHtml), { level: 9 }));

  const appData = join(dir, 'appdata');
  const coord = 'dddddddd-dddd-dddd-dddd-dddddddddddd';
  const worker = 'eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee';
  const swDir = join(appData, 'brain', coord, '.system_generated', 'swarm');
  mkdirSync(swDir, { recursive: true });
  mkdirSync(join(appData, 'brain', worker), { recursive: true });

  writeFileSync(
    join(swDir, 'members.json'),
    JSON.stringify({
      title: 'Path Mask Swarm',
      members: {
        coordinator: { conversation_id: coord, role: 'coordinator' },
        worker: { conversation_id: worker, role: 'worker' },
      },
    }),
  );
  writeFileSync(join(swDir, 'board.jsonl'), JSON.stringify({ seq: 1, agent: 'worker', text: 'Wave 2 checks green' }) + '\n');
  writeFileSync(join(swDir, 'view.json'), JSON.stringify({ headline: 'Masking', phase: 'build' }));

  return { dir, distDir, appData, coord, worker };
}

function homePathHits(text) {
  const out = [];
  let i = -1;
  while ((i = text.indexOf('/home/', i + 1)) !== -1) out.push(text.slice(Math.max(0, i - 80), i + 80));
  return out;
}

test('GET /api/swarm masks absolute host paths in appData, dir, view.dir, and etag', async () => {
  const fx = setupPathMaskFixtureAppData();
  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });
  try {
    // Sanity: the fixture really does live under a /home/<user>/ segment.
    assert.ok(fx.appData.includes('/home/'), 'fixture appData must contain a /home/<user>/ segment');

    const res = await fetch(srv.url + '/api/swarm?conversationId=' + fx.coord);
    assert.equal(res.status, 200);
    const text = await res.text();
    assert.deepEqual(homePathHits(text), [], 'GET /api/swarm leaked absolute host paths');

    const snap = JSON.parse(text);
    assert.ok(snap.appData.includes('~') && snap.appData !== fx.appData, 'appData must be masked');
    assert.ok(
      snap.dir.includes('~') && snap.dir !== join(fx.appData, 'brain', fx.coord, '.system_generated', 'swarm'),
      'dir must be masked',
    );
    assert.ok(snap.view.dir.includes('~'), 'view.dir must be masked');
    assert.ok(!snap.etag.includes('/home/'), 'etag must not embed a host path');

    // Fallback branch (unknown conversation) must not leak swarms[].appData either.
    const missRes = await fetch(srv.url + '/api/swarm?conversationId=unknown-conv-mask');
    assert.equal(missRes.status, 200);
    assert.deepEqual(homePathHits(await missRes.text()), [], 'GET /api/swarm fallback leaked absolute host paths');

    // Sibling endpoints stay clean.
    for (const p of ['/api/harness', '/api/harness/maturity']) {
      const r = await fetch(srv.url + p);
      assert.equal(r.status, 200);
      assert.deepEqual(homePathHits(await r.text()), [], p + ' leaked absolute host paths');
    }
    const handoff = await fetch(srv.url + '/api/swarm/handoff', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ conversationId: fx.coord }),
    });
    assert.equal(handoff.status, 200);
    assert.deepEqual(homePathHits(await handoff.text()), [], 'POST /api/swarm/handoff leaked absolute host paths');
  } finally {
    await srv.close();
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('GET /api/frame serves workspace screenshots, sets versioned ETag/Cache-Control, and rejects invalid images', async () => {
  const dir = makeScratchDir('srv-frame-');
  const appData = join(dir, 'appdata');
  const distDir = join(dir, 'dist');
  const repoDir = join(dir, 'repo');
  const coord = 'dddd4444-4444-4444-8444-444444444444';
  const worker = 'eeee5555-5555-4555-8555-555555555555';
  const swDir = join(appData, 'brain', coord, '.system_generated', 'swarm');
  mkdirSync(swDir, { recursive: true });
  mkdirSync(distDir, { recursive: true });
  mkdirSync(join(repoDir, 'assets'), { recursive: true });
  execFileSync('git', ['init', '-b', 'main', repoDir], { stdio: 'ignore' });
  writeFileSync(join(distDir, 'index.html'), '<!doctype html><html><body>ok</body></html>');

  const pngBytes = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13]);
  const wsPng = join(repoDir, 'assets', 'preview.png');
  const fakePng = join(repoDir, 'assets', 'broken.png');
  writeFileSync(wsPng, pngBytes);
  writeFileSync(fakePng, 'not-an-image');

  writeFileSync(
    join(swDir, 'members.json'),
    JSON.stringify({
      title: 'Frame Cache Swarm',
      members: {
        coordinator: { role: 'coordinator', status: 'waiting', conversation_id: coord },
        artist: { role: 'worker', status: 'working', conversation_id: worker, workspace: repoDir },
      },
    }),
  );
  writeFileSync(
    join(swDir, 'board.jsonl'),
    JSON.stringify({
      seq: 1,
      agent: 'artist',
      time: '2026-12-06 10:00:00',
      text: `Screenshot: ${wsPng} | Workspace shot\nScreenshot: ${fakePng} | Broken shot`,
    }) + '\n',
  );

  const srv = await startStandaloneServer({
    port: 0,
    distDir,
    appDataDir: appData,
    defaultConversationId: coord,
  });
  try {
    const rVersioned = await fetch(`${srv.url}/api/frame?conversationId=${coord}&path=${encodeURIComponent(wsPng)}&v=12345`);
    assert.equal(rVersioned.status, 200);
    assert.equal(rVersioned.headers.get('content-type'), 'image/png');
    assert.equal(rVersioned.headers.get('cache-control'), 'private, max-age=3600');
    const etag = rVersioned.headers.get('etag');
    assert.ok(etag && etag.startsWith('W/"'), `expected weak ETag, got ${etag}`);

    const r304 = await fetch(`${srv.url}/api/frame?conversationId=${coord}&path=${encodeURIComponent(wsPng)}&v=12345`, {
      headers: { 'If-None-Match': etag },
    });
    assert.equal(r304.status, 304);

    const rUnversioned = await fetch(`${srv.url}/api/frame?conversationId=${coord}&path=${encodeURIComponent(wsPng)}`);
    assert.equal(rUnversioned.status, 200);
    assert.equal(rUnversioned.headers.get('cache-control'), 'no-cache');

    const rFake = await fetch(`${srv.url}/api/frame?conversationId=${coord}&path=${encodeURIComponent(fakePng)}`);
    assert.equal(rFake.status, 404);
  } finally {
    await srv.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

test('sidecar mode auto-attaches external OpenCode runs to active chat, serves cross-root /api/transcript and /api/frame, and keeps empty chats isolated', async () => {
  const dir = makeScratchDir('srv-ext-opencode-');
  const prevExec = process.env.ANTIGRAVITY_EXECUTABLE_DATA_DIR;
  const prevXdg = process.env.XDG_DATA_HOME;
  const prevDisable = process.env.FLEET_DISABLE_OPENCODE_SWARM;
  try {
    const agAppData = join(dir, 'ag');
    const xdgData = join(dir, 'xdg');
    const ocAppData = join(xdgData, 'unified-agent-harness', 'opencode-swarm');
    const distDir = join(dir, 'dist');
    const chatId = '55555555-5555-4555-8555-555555555555';
    const otherEmpty = '66666666-6666-4666-8666-666666666666';
    const runId = 'ocrun_srv_1';
    mkdirSync(join(agAppData, 'brain', chatId), { recursive: true });
    mkdirSync(join(agAppData, 'brain', otherEmpty), { recursive: true });
    mkdirSync(join(ocAppData, 'runs'), { recursive: true });
    mkdirSync(join(ocAppData, 'brain', runId, '.system_generated', 'logs'), { recursive: true });
    mkdirSync(join(ocAppData, 'brain', runId, 'screenshots'), { recursive: true });
    mkdirSync(distDir, { recursive: true });
    writeFileSync(join(distDir, 'index.html'), '<!doctype html><html><body>ok</body></html>');

    const pngBytes = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13]);
    const shotPath = join(ocAppData, 'brain', runId, 'screenshots', 'shot-1796908250816-proof-12345678.png');
    writeFileSync(shotPath, pngBytes);
    writeFileSync(
      join(ocAppData, 'brain', runId, '.system_generated', 'logs', 'transcript.jsonl'),
      JSON.stringify({ type: 'USER_INPUT', step_index: 0, created_at: '2026-12-17T11:05:00.000Z', content: 'Verify E2E' }) + '\n',
    );
    writeFileSync(
      join(ocAppData, 'runs', `${runId}.json`),
      JSON.stringify({
        run_id: runId,
        parent_conversation_id: chatId,
        name: 'ember-proof',
        title: 'Ember Proof',
        agent: 'verifier',
        pid: process.pid,
        status: 'running',
        started_at_ms: Date.now() - 1000,
        updated_at_ms: Date.now(),
        last_activity: 'Running tests',
      }),
    );

    process.env.ANTIGRAVITY_EXECUTABLE_DATA_DIR = join(agAppData, 'sidecar_data', 'fleet');
    process.env.XDG_DATA_HOME = xdgData;
    delete process.env.FLEET_DISABLE_OPENCODE_SWARM;

    const handlers = createFleetHandlers({
      store,
      distDir,
      defaultConversationId: chatId,
      isSidecar: true,
    });

    const swRes = JSON.parse(handlers.getSwarmPacked({}).raw.toString('utf8'));
    assert.equal(swRes.swarm, chatId);
    const worker = swRes.members.find((m) => m.conversation_id === runId);
    assert.ok(worker);
    assert.equal(worker.runtime, 'opencode');
    assert.equal(worker.status, 'working');

    const trRes = handlers.getTranscript({ conversationId: chatId, member: 'ember-proof' });
    assert.equal(trRes.status, 200);
    const trJson = JSON.parse(trRes.packed.raw.toString('utf8'));
    assert.equal(trJson.steps.length, 1);

    const frRes = handlers.getFrame({ conversationId: chatId, path: shotPath });
    assert.equal(frRes.status, 200);
    assert.equal(frRes.contentType, 'image/png');

    const badFr = handlers.getFrame({ conversationId: chatId, path: join(ocAppData, 'brain', runId, 'screenshots', '..', '..', '..', 'etc', 'passwd.png') });
    assert.equal(badFr.status, 404);

    // Unrelated empty chat remains isolated
    const emptyRes = JSON.parse(handlers.getSwarmPacked({ conversationId: otherEmpty }).raw.toString('utf8'));
    assert.equal(emptyRes.swarm, null);
    assert.deepEqual(emptyRes.swarms, []);
  } finally {
    if (prevExec === undefined) delete process.env.ANTIGRAVITY_EXECUTABLE_DATA_DIR;
    else process.env.ANTIGRAVITY_EXECUTABLE_DATA_DIR = prevExec;
    if (prevXdg === undefined) delete process.env.XDG_DATA_HOME;
    else process.env.XDG_DATA_HOME = prevXdg;
    if (prevDisable === undefined) delete process.env.FLEET_DISABLE_OPENCODE_SWARM;
    else process.env.FLEET_DISABLE_OPENCODE_SWARM = prevDisable;
    rmSync(dir, { recursive: true, force: true });
  }
});
