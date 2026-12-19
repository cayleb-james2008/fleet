import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import http from 'node:http';
import { registerHooks } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gzipSync } from 'node:zlib';
import { startStandaloneServer } from '../main.mjs';
import { runSidecarApp } from '../server_core.mjs';
import { SECURITY_HEADERS } from '../security_headers.mjs';

const __dirname = dirname(fileURLToPath(import.meta.url));
const PANE_DIR = join(__dirname, '..');
const EXPECTED_CSP =
  "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-src 'none'; child-src 'none'; object-src 'none'; base-uri 'none'; form-action 'self'";

function headerValue(headers, name) {
  if (typeof headers.get === 'function') return headers.get(name);
  for (const [key, value] of Object.entries(headers)) {
    if (key.toLowerCase() === name.toLowerCase()) return value;
  }
  return undefined;
}

function securitySnapshot(headers) {
  return Object.fromEntries(Object.keys(SECURITY_HEADERS).map((name) => [name.toLowerCase(), headerValue(headers, name)]));
}

function expectedSnapshot() {
  return Object.fromEntries(Object.entries(SECURITY_HEADERS).map(([name, value]) => [name.toLowerCase(), value]));
}

function assertUnifiedHeaders(headers, label) {
  assert.deepEqual(securitySnapshot(headers), expectedSnapshot(), label + ' emitted divergent security headers');
}

function makeScratchDir(prefix) {
  const base = join(__dirname, '.scratch');
  mkdirSync(base, { recursive: true });
  return mkdtempSync(join(base, prefix));
}

test('security headers have one source of truth and the expected fail-closed CSP', () => {
  assert.deepEqual(SECURITY_HEADERS, {
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer',
    'Content-Security-Policy': EXPECTED_CSP,
  });
  assert.equal(Object.isFrozen(SECURITY_HEADERS), true);

  const cspDefiners = readdirSync(PANE_DIR)
    .filter((name) => name.endsWith('.mjs') && name !== 'security_headers.mjs')
    .filter((name) => {
      const source = readFileSync(join(PANE_DIR, name), 'utf8');
      return source.includes('Content-Security-Policy') || /const\s+SECURITY_HEADERS\s*=/.test(source);
    });
  assert.deepEqual(cspDefiners, [], 'CSP/security headers must only be defined in security_headers.mjs');

  for (const name of ['main.mjs', 'server_core.mjs']) {
    assert.match(readFileSync(join(PANE_DIR, name), 'utf8'), /from '\.\/security_headers\.mjs'/);
  }
});

test('standalone and SidecarApp entry points emit identical security headers on every response path', async () => {
  const tmp = makeScratchDir('csp-');
  const distDir = join(tmp, 'dist');
  const appDataDir = join(tmp, 'appdata');
  mkdirSync(distDir, { recursive: true });
  mkdirSync(join(distDir, 'fonts'), { recursive: true });
  mkdirSync(appDataDir, { recursive: true });
  const html = '<!doctype html><html><body>Fleet CSP fixture</body></html>';
  writeFileSync(join(distDir, 'index.html'), html);
  writeFileSync(join(distDir, 'index.html.gz'), gzipSync(Buffer.from(html), { level: 9 }));
  writeFileSync(join(distDir, 'fonts', 'fixture.woff2'), Buffer.from('wOF2fixture'));

  const srv = await startStandaloneServer({ port: 0, distDir, appDataDir });
  let hook = null;
  try {
    const page = await fetch(srv.url + '/', { headers: { 'Accept-Encoding': 'gzip' } });
    assert.equal(page.status, 200);
    assertUnifiedHeaders(page.headers, 'standalone GET /');
    const pageSnapshot = securitySnapshot(page.headers);

    const checks = [
      ['GET / (raw)', await fetch(srv.url + '/'), 200],
      ['GET /preload.js', await fetch(srv.url + '/preload.js'), 200],
      ['GET /fonts/fixture.woff2', await fetch(srv.url + '/fonts/fixture.woff2'), 200],
      ['GET /api/health', await fetch(srv.url + '/api/health'), 200],
      ['GET /api/missing', await fetch(srv.url + '/api/missing'), 404],
      ['GET /api/health%00', await fetch(srv.url + '/api/health%00'), 400],
      [
        'POST /api/plan forbidden origin',
        await fetch(srv.url + '/api/plan', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Origin: 'https://evil.example' },
          body: '{}',
        }),
        403,
      ],
    ];
    for (const [label, res, status] of checks) {
      assert.equal(res.status, status, label + ' status');
      assertUnifiedHeaders(res.headers, label);
      assert.deepEqual(securitySnapshot(res.headers), pageSnapshot, label + ' differs from page headers');
    }

    const forbiddenHost = await new Promise((resolve, reject) => {
      const req = http.request(
        { host: '127.0.0.1', port: srv.port, path: '/api/health', headers: { Host: 'evil.example' } },
        (res) => {
          res.resume();
          res.on('end', () => resolve(res));
        },
      );
      req.on('error', reject);
      req.end();
    });
    assert.equal(forbiddenHost.statusCode, 403);
    assertUnifiedHeaders(forbiddenHost.headers, 'GET /api/health forbidden host');

    const rpcState = { app: null };
    globalThis.__FLEET_CSP_TEST = rpcState;
    hook = registerHooks({
      resolve(specifier, ctx, next) {
        if (specifier === 'sidecar_sdk') return { shortCircuit: true, url: 'sidecar_sdk:fleet-csp-test' };
        return next(specifier, ctx);
      },
      load(url, ctx, next) {
        if (url !== 'sidecar_sdk:fleet-csp-test') return next(url, ctx);
        return {
          shortCircuit: true,
          format: 'module',
          source: `
            export class Response {
              constructor(body, init = {}) {
                this.body = body;
                this.status = init.status ?? 200;
                this.contentType = init.contentType || '';
                this.headers = init.headers || {};
              }
            }
            export class SidecarApp {
              constructor() {
                this.config = { conversationId: '' };
                this.pages = new Map();
                this.routes = new Map();
                globalThis.__FLEET_CSP_TEST.app = this;
              }
              page(path, fn) { this.pages.set(path, fn); }
              api(path, fn, method = 'GET') { this.routes.set(method + ' ' + path, fn); }
              async sendMessage() { return {}; }
              async run() {}
            }
          `,
        };
      },
    });

    await runSidecarApp({ appDataDir });
    const app = rpcState.app;
    assert.ok(app, 'runSidecarApp should instantiate SidecarApp');
    const rpcChecks = [
      ['SidecarApp page /', await app.pages.get('/')(), 200],
      ['SidecarApp GET /api/health', await app.routes.get('GET /api/health')(), 200],
      [
        'SidecarApp POST /api/plan invalid',
        await app.routes.get('POST /api/plan')({}),
        400,
      ],
    ];
    for (const [label, res, status] of rpcChecks) {
      assert.equal(res.status, status, label + ' status');
      assertUnifiedHeaders(res.headers, label);
      assert.deepEqual(securitySnapshot(res.headers), pageSnapshot, label + ' differs from standalone page headers');
    }
  } finally {
    hook?.deregister?.();
    delete globalThis.__FLEET_CSP_TEST;
    await srv.close();
    rmSync(tmp, { recursive: true, force: true });
  }
});
