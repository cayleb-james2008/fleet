import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, lstatSync, mkdirSync, mkdtempSync, readlinkSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { startStandaloneServer } from '../main.mjs';
import { clearHarnessCaches } from '../harness_store.mjs';

const __dirname = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = join(__dirname, '..', '..', '..');

function makeScratchDir(prefix) {
  const base = join(__dirname, '.scratch');
  mkdirSync(base, { recursive: true });
  return mkdtempSync(join(base, prefix));
}

function setupHarnessFixture() {
  const dir = makeScratchDir('harness-');
  const distDir = join(dir, 'dist');
  mkdirSync(distDir, { recursive: true });
  writeFileSync(join(distDir, 'index.html'), '<!doctype html><html><body>Fleet</body></html>');

  const home = join(dir, 'home');
  const unifiedRoot = join(dir, 'unified-harness');
  const h2Root = join(dir, 'harness-squared');
  const appData = join(dir, 'appdata');

  for (const rel of ['.gemini/config/skills', '.config/opencode/skills', '.claude/skills', '.codex/skills', '.agents/skills']) {
    mkdirSync(join(home, rel, 'minimal-diff'), { recursive: true });
    writeFileSync(join(home, rel, 'minimal-diff', 'SKILL.md'), '---\nname: minimal-diff\ndescription: Small focused diffs\n---\n');
  }
  writeFileSync(join(home, '.gemini', 'config', 'AGENTS.md'), '# AGY\n');
  writeFileSync(join(home, '.config', 'opencode', 'AGENTS.md'), '# OC\n');
  writeFileSync(join(home, '.claude', 'CLAUDE.md'), '# CC\n');
  writeFileSync(join(home, '.codex', 'AGENTS.md'), '# Codex\n');

  mkdirSync(unifiedRoot, { recursive: true });
  writeFileSync(
    join(unifiedRoot, 'radar.json'),
    JSON.stringify({
      schema_version: 1,
      generated_at: '2026-12-01T12:00:00+00:00',
      domains: {
        'frontier-labs': {
          label: 'Google & Anthropic Frontier Harnesses / Skills',
          refreshed_at: '2026-12-01T12:00:00+00:00',
          repos: [
            {
              full_name: 'anthropics/skills',
              html_url: 'https://github.com/anthropics/skills',
              stars: 201736,
              pushed_at: '2026-11-16T14:22:50Z',
              language: 'Python',
              description: 'Public repository for Agent Skills',
            },
          ],
        },
      },
      tracked: [
        {
          repo: 'google-research/harness2',
          kind: 'harness',
          local_exists: true,
          upstream_pushed_at: '2026-11-02T00:00:00Z',
          stars: 25502,
          stale: false,
        },
      ],
    }),
  );
  writeFileSync(
    join(unifiedRoot, 'SOTA-ARCHITECTURE.md'),
    [
      '# SOTA Agent Harness Architecture',
      '',
      'Synthesis of Anthropic (*Building Effective Agents*) and [Google DeepMind](https://example.com/deepmind) execution practices.',
      '',
      '## 1. Anthropic `Engineering` (*Architecture*)',
      '',
      '1. **Default-FAIL JSON Contracts (`radar.json`)**: Acceptance checks default to failing until `TRENDING-RADAR.md` passes.',
      '2. **Planner -> Builder -> Cold Evaluator**: Separate *planning*, implementation, and [verification](https://example.com/verify).',
      '',
      '## 2. Google DeepMind Architecture',
      '',
      '1. **Harness² Recursion**: Recall prior lessons before coding and reflect after Done Gate.',
    ].join('\n'),
  );
  writeFileSync(
    join(unifiedRoot, 'TRENDING-RADAR.md'),
    '# Trending Radar\n\nGenerated: `2026-12-01T12:00:00+00:00` via `harness-radar --refresh`.\n\n| `anthropics/skills` | reference | present | 2026-11-16 | 201736 | current |\n',
  );

  // Seed 7-layer WORM context portfolio and local canonical/pack skills
  const contextDir = join(dir, 'context-portfolio');
  mkdirSync(contextDir, { recursive: true });
  for (const fname of [
    '01-identity.md',
    '02-active-projects.md',
    '03-taste-and-deslop.md',
    '04-decision-log.md',
    '05-architecture-standards.md',
    '06-tool-stack.md',
    '07-living-brief.md',
  ]) {
    writeFileSync(
      join(contextDir, fname),
      fname === '07-living-brief.md'
        ? `# Living Brief\nActive repo: ${home}/Work/projects/fleet\n`
        : `# ${fname}\n`,
      { mode: 0o600 },
    );
  }
  writeFileSync(
    join(contextDir, 'meta.json'),
    JSON.stringify({ worm: true, synthesized_at: new Date().toISOString(), layers: 7, secret_findings: 0 }),
    { mode: 0o600 },
  );
  mkdirSync(join(home, '.skill-library', 'packs', 'fleet-ops', 'sidecar-guard'), { recursive: true });
  writeFileSync(
    join(home, '.skill-library', 'packs', 'fleet-ops', 'sidecar-guard', 'SKILL.md'),
    '---\nname: sidecar-guard\ndescription: Enforces loopback Host/Origin checks and memory caps for Node sidecars.\n---\n',
  );

  // Stub portable h2.py for deterministic recall testing
  mkdirSync(join(h2Root, 'library', 'coding', 'entries', '2026-11-30-sidecar-memory-cap'), { recursive: true });
  writeFileSync(
    join(h2Root, 'library', 'coding', 'entries', '2026-11-30-sidecar-memory-cap', 'EXPERIENCE.md'),
    [
      '# Sidecar V8 heap ceiling needs 64MB',
      '',
      '- date: 2026-11-30',
      'verdict: helped',
      '',
      '## Transferable lesson',
      '- **cue**: Node sidecar crashes on OOM when spawning child CLI checks under 16MB heap cap.',
      '- **lesson**: Set --max-old-space-size=64 in sidecar.json and stream large JSONL files.',
      '- **evidence**: Observed in isolated load test.',
      '- **confidence**: high',
    ].join('\n'),
  );
  writeFileSync(
    join(h2Root, 'PROPOSALS.md'),
    [
      '# Proposals',
      '',
      '## Keep sidecar heap at 64MB',
      '- **target**: `sidecars/fleet_pane/sidecar.json`',
      '- **exact change**: Bump `--max-old-space-size=16` to `64`.',
      '- **supporting entry**: `library/coding/entries/2026-11-30-sidecar-memory-cap/`',
      '- **status**: proposed',
    ].join('\n'),
  );
  writeFileSync(
    join(h2Root, 'h2.py'),
    `import json, sys
args = sys.argv[1:]
q = [a for a in args if a not in ('recall', '--json', '--top', '--') and not a.isdigit()][-1] if args else ''
print(json.dumps([{
  'domain': 'coding',
  'slug': '2026-11-30-sidecar-memory-cap',
  'path': 'library/coding/entries/2026-11-30-sidecar-memory-cap/EXPERIENCE.md',
  'score': 5.25,
  'cue': 'Node sidecar crashes on OOM when spawning child CLI checks under 16MB heap cap.',
  'lesson': 'Set --max-old-space-size=64 in sidecar.json and stream large JSONL files.',
  'confidence': 'high'
}] if 'sidecar' in q.lower() or 'oom' in q.lower() else []))
`,
  );

  // Seed swarm with Harness² Recall/Reflect trace on board and transcript
  const coord = '11111111-1111-1111-1111-111111111111';
  const builder = '22222222-2222-2222-2222-222222222222';
  const swDir = join(appData, 'brain', coord, '.system_generated', 'swarm');
  mkdirSync(swDir, { recursive: true });
  mkdirSync(join(appData, 'brain', builder, '.system_generated', 'logs'), { recursive: true });

  writeFileSync(
    join(swDir, 'members.json'),
    JSON.stringify({
      title: 'Harness Test Swarm',
      members: {
        coordinator: { conversation_id: coord, role: 'coordinator' },
        builder: { conversation_id: builder, role: 'worker' },
      },
    }),
  );
  writeFileSync(
    join(swDir, 'board.jsonl'),
    JSON.stringify({
      seq: 1,
      agent: 'builder',
      time: '2026-12-01 11:00:00',
      text: '@coordinator [done] Upgraded sidecar.\nHarness²: recalled 2026-11-30-sidecar-memory-cap; reflect: library/coding/entries/2026-11-30-sidecar-memory-cap/EXPERIENCE.md',
    }) + '\n',
  );
  writeFileSync(
    join(appData, 'brain', builder, '.system_generated', 'logs', 'transcript.jsonl'),
    JSON.stringify({
      step_index: 3,
      type: 'PLANNER_RESPONSE',
      content: 'Harness²: recalled 2026-11-30-sidecar-memory-cap; reflect: NO_ENTRY',
      created_at: '2026-12-01T11:01:00Z',
    }) + '\n',
  );

  return { dir, distDir, home, unifiedRoot, h2Root, appData, coord };
}

test('GET /api/harness and POST /api/harness/recall return SOTA baseline, Harness² entries, swarm trace, and enforce security guards', async () => {
  const fx = setupHarnessFixture();
  const prevEnv = {
    HOME: process.env.HOME,
    HARNESS_HOME: process.env.HARNESS_HOME,
    UNIFIED_HARNESS_ROOT: process.env.UNIFIED_HARNESS_ROOT,
    HARNESS_SQUARED_ROOT: process.env.HARNESS_SQUARED_ROOT,
    HARNESS_CONTEXT_DIR: process.env.HARNESS_CONTEXT_DIR,
  };
  process.env.HOME = fx.home;
  process.env.HARNESS_HOME = fx.home;
  process.env.UNIFIED_HARNESS_ROOT = fx.unifiedRoot;
  process.env.HARNESS_SQUARED_ROOT = fx.h2Root;
  process.env.HARNESS_CONTEXT_DIR = join(fx.dir, 'context-portfolio');
  clearHarnessCaches();

  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  try {
    const res = await fetch(`${srv.url}/api/harness?swarm=${fx.coord}`);
    assert.equal(res.status, 200);
    const data = await res.json();
    assert.equal(data.ok, true);
    assert.equal(data.sync.harnesses.length, 4);
    assert.ok(data.sync.harnesses.every((h) => h.installed === true));
    assert.ok(data.sync.harnesses.some((h) => h.id === 'codex' && h.label === 'Codex'));
    assert.ok(data.swarmUpstream && typeof data.swarmUpstream.summary === 'string');
    assert.equal(data.sota.present, true);
    assert.equal(data.sota.architecture.pillars.length, 2);
    assert.equal(
      data.sota.architecture.summary,
      'Synthesis of Anthropic (Building Effective Agents) and Google DeepMind execution practices.',
    );
    assert.equal(data.sota.architecture.pillars[0].title, 'Anthropic Engineering (Architecture)');
    assert.equal(data.sota.architecture.pillars[0].bullets[0].title, 'Default-FAIL JSON Contracts (radar.json)');
    assert.equal(
      data.sota.architecture.pillars[0].bullets[0].detail,
      'Acceptance checks default to failing until TRENDING-RADAR.md passes.',
    );
    assert.equal(
      data.sota.architecture.pillars[0].bullets[1].detail,
      'Separate planning, implementation, and verification.',
    );
    assert.equal(data.sota.radar.domains[0].repos[0].fullName, 'anthropics/skills');
    assert.equal(data.harnessSquared.totalEntries, 1);
    assert.equal(data.harnessSquared.recentEntries[0].slug, '2026-11-30-sidecar-memory-cap');
    assert.equal(data.harnessSquared.proposals.length, 1);
    assert.equal(data.harnessSquared.proposals[0].title, 'Keep sidecar heap at 64MB');
    assert.ok(data.harnessSquared.swarmTrace.lines.length >= 1);
    assert.ok(data.harnessSquared.swarmTrace.lines[0].recalled.includes('2026-11-30-sidecar-memory-cap'));
    assert.equal(data.contextPortfolio.worm, true);
    assert.equal(data.contextPortfolio.layersExpected, 7);
    assert.equal(data.contextPortfolio.layersPresent, 7);
    assert.equal(data.contextPortfolio.ok, true);
    assert.ok(data.contextPortfolio.briefPreview.includes('~/Work/projects/fleet'));
    assert.equal(data.contextPortfolio.briefPreview.includes(fx.home), false);
    assert.equal(data.promotionHealth.totalEntries, 1);
    assert.equal(data.promotionHealth.pendingProposals, 1);
    assert.ok(data.maturityScore);
    assert.equal(typeof data.maturityScore.overall, 'number');
    assert.equal(typeof data.maturityScore.dimensions.contextReadiness, 'number');
    assert.ok(Array.isArray(data.recommendedSkills));
    assert.ok(data.recommendedSkills.some((sk) => sk.name === 'sidecar-guard'));
    assert.equal(JSON.stringify(data).includes(fx.home), false);

    const matRes = await fetch(`${srv.url}/api/harness/maturity?dir=${encodeURIComponent(fx.unifiedRoot)}`);
    assert.equal(matRes.status, 200);
    const matJson = await matRes.json();
    assert.equal(matJson.ok, true);
    assert.equal(typeof matJson.maturityScore.overall, 'number');

    const badMat = await fetch(`${srv.url}/api/harness/maturity?dir=${encodeURIComponent('../escape')}`);
    assert.equal(badMat.status, 400);

    // Invalid swarm query param rejected cleanly
    const badSwarm = await fetch(`${srv.url}/api/harness?swarm=../escape`);
    assert.equal(badSwarm.status, 400);

    // Valid recall query
    const recallRes = await fetch(`${srv.url}/api/harness/recall`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: 'sidecar OOM', top: 4 }),
    });
    assert.equal(recallRes.status, 200);
    const recallJson = await recallRes.json();
    assert.equal(recallJson.ok, true);
    assert.equal(recallJson.source, 'h2.py');
    assert.equal(recallJson.results.length, 1);
    assert.equal(recallJson.results[0].slug, '2026-11-30-sidecar-memory-cap');

    // Recall input validation checks
    for (const badBody of [
      { query: '', top: 5 },
      { query: 'hello\x00world', top: 5 },
      { query: 'sidecar', top: 99 },
      { query: 'sidecar', top: 0 },
    ]) {
      const badRes = await fetch(`${srv.url}/api/harness/recall`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(badBody),
      });
      assert.equal(badRes.status, 400);
    }

    // Origin CSRF 403 checks across all mutating harness routes
    for (const [path, body] of [
      ['/api/harness/recall', { query: 'sidecar', top: 3 }],
      ['/api/harness/sync', {}],
      ['/api/harness/radar', { topic: 'coding' }],
      ['/api/harness/synthesize', {}],
    ]) {
      const csrfRes = await fetch(`${srv.url}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Origin: 'https://evil.example' },
        body: JSON.stringify(body),
      });
      assert.equal(csrfRes.status, 403);
    }

    // Invalid topic rejected with 400 before running any subprocess
    const badTopic = await fetch(`${srv.url}/api/harness/radar`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ topic: 'coding; rm -rf /' }),
    });
    assert.equal(badTopic.status, 400);
  } finally {
    await srv.close();
    clearHarnessCaches();
    for (const [k, v] of Object.entries(prevEnv)) {
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('GET /api/harness and POST /api/harness/recall fall back gracefully when harness roots are absent', async () => {
  const dir = makeScratchDir('harness-empty-');
  const distDir = join(dir, 'dist');
  mkdirSync(distDir, { recursive: true });
  writeFileSync(join(distDir, 'index.html'), '<!doctype html><html><body>Fleet</body></html>');
  const emptyHome = join(dir, 'empty-home');
  mkdirSync(emptyHome, { recursive: true });

  const prevEnv = {
    HOME: process.env.HOME,
    HARNESS_HOME: process.env.HARNESS_HOME,
    UNIFIED_HARNESS_ROOT: process.env.UNIFIED_HARNESS_ROOT,
    HARNESS_SQUARED_ROOT: process.env.HARNESS_SQUARED_ROOT,
  };
  process.env.HOME = emptyHome;
  process.env.HARNESS_HOME = emptyHome;
  process.env.UNIFIED_HARNESS_ROOT = join(dir, 'missing-unified');
  process.env.HARNESS_SQUARED_ROOT = join(dir, 'missing-h2');
  clearHarnessCaches();

  const srv = await startStandaloneServer({
    port: 0,
    distDir,
    appDataDir: join(dir, 'missing-appdata'),
  });

  try {
    const res = await fetch(`${srv.url}/api/harness`);
    assert.equal(res.status, 200);
    const data = await res.json();
    assert.equal(data.ok, true);
    assert.equal(data.sota.present, false);
    assert.equal(data.harnessSquared.totalEntries, 0);
    assert.deepEqual(data.harnessSquared.recentEntries, []);
    assert.ok(data.sync.harnesses.every((h) => h.installed === false));

    const recallRes = await fetch(`${srv.url}/api/harness/recall`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: 'anything', top: 3 }),
    });
    assert.equal(recallRes.status, 200);
    const recallJson = await recallRes.json();
    assert.equal(recallJson.ok, true);
    assert.equal(recallJson.source, 'fallback');
    assert.deepEqual(recallJson.results, []);
  } finally {
    await srv.close();
    clearHarnessCaches();
    for (const [k, v] of Object.entries(prevEnv)) {
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
    rmSync(dir, { recursive: true, force: true });
  }
});

test('install.sh --all-harnesses links skill across Antigravity/OpenCode/Claude/Hermes and writes fleet-ui launcher', () => {
  const dir = makeScratchDir('install-all-');
  const distDir = join(REPO_ROOT, 'sidecars', 'fleet_pane', 'dist');
  const hadDist = existsSync(join(distDir, 'index.html'));
  try {
    if (!hadDist) {
      mkdirSync(distDir, { recursive: true });
      writeFileSync(join(distDir, 'index.html'), '<!doctype html><html><body>stub</body></html>');
    }
    const home = join(dir, 'home');
    for (const rel of ['.agents/skills', '.config/opencode/skills', '.claude/skills', '.hermes/skills']) {
      mkdirSync(join(home, rel), { recursive: true });
    }
    const dest = join(home, '.gemini', 'config', 'plugins', 'fleet');
    const binDir = join(home, '.local', 'bin');

    execFileSync(join(REPO_ROOT, 'install.sh'), ['--all-harnesses', '--dest', dest, '--bin-dir', binDir], {
      env: { ...process.env, HOME: home },
      stdio: 'pipe',
    });

    assert.ok(existsSync(join(dest, 'sidecars', 'fleet_pane', 'harness_store.mjs')));
    assert.ok(existsSync(join(binDir, 'fleet-ui')));
    const helpOut = execFileSync(join(binDir, 'fleet-ui'), ['--help'], { encoding: 'utf8' });
    assert.ok(helpOut.includes('fleet-ui'));

    for (const rel of ['.agents/skills/fleet', '.config/opencode/skills/fleet', '.claude/skills/fleet', '.hermes/skills/fleet']) {
      const linkPath = join(home, rel);
      assert.ok(lstatSync(linkPath).isSymbolicLink());
      assert.equal(readlinkSync(linkPath), join(dest, 'skills', 'fleet'));
      assert.ok(existsSync(join(linkPath, 'SKILL.md')));
    }
  } finally {
    if (!hadDist) rmSync(distDir, { recursive: true, force: true });
    rmSync(dir, { recursive: true, force: true });
  }
});

test('GET /api/harness and POST /api/harness/radar track Swarm upstream drift via ANTIGRAVITY_BUILTIN_SWARM_DIR', async () => {
  const fx = setupHarnessFixture();
  const mockSwarm = join(fx.dir, 'builtin-swarm');
  mkdirSync(mockSwarm, { recursive: true });
  writeFileSync(
    join(mockSwarm, 'main.mjs'),
    "app.api('/api/swarm', () => {});\napp.api('/api/upstream-new-endpoint', () => {});\n",
  );
  const prevEnv = {
    HOME: process.env.HOME,
    HARNESS_HOME: process.env.HARNESS_HOME,
    UNIFIED_HARNESS_ROOT: process.env.UNIFIED_HARNESS_ROOT,
    HARNESS_SQUARED_ROOT: process.env.HARNESS_SQUARED_ROOT,
    HARNESS_CONTEXT_DIR: process.env.HARNESS_CONTEXT_DIR,
    ANTIGRAVITY_BUILTIN_SWARM_DIR: process.env.ANTIGRAVITY_BUILTIN_SWARM_DIR,
  };
  process.env.HOME = fx.home;
  process.env.HARNESS_HOME = fx.home;
  process.env.UNIFIED_HARNESS_ROOT = fx.unifiedRoot;
  process.env.HARNESS_SQUARED_ROOT = fx.h2Root;
  process.env.HARNESS_CONTEXT_DIR = join(fx.dir, 'context-portfolio');
  process.env.ANTIGRAVITY_BUILTIN_SWARM_DIR = mockSwarm;
  clearHarnessCaches();

  const srv = await startStandaloneServer({
    port: 0,
    distDir: fx.distDir,
    appDataDir: fx.appData,
    defaultConversationId: fx.coord,
  });

  try {
    const res = await fetch(`${srv.url}/api/harness?swarm=${fx.coord}`);
    assert.equal(res.status, 200);
    const data = await res.json();
    assert.equal(data.swarmUpstream.ok, true);
    assert.equal(data.swarmUpstream.status, 'drift');
    assert.equal(data.swarmUpstream.drifted, true);
    assert.ok(data.swarmUpstream.changedFiles.includes('main.mjs'));
    assert.ok(data.swarmUpstream.newRoutes.includes('/api/upstream-new-endpoint'));

    const radarRes = await fetch(`${srv.url}/api/harness/radar`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ topic: 'swarm' }),
    });
    assert.equal(radarRes.status, 200);
    const radarJson = await radarRes.json();
    assert.equal(radarJson.ok, true);
    assert.equal(radarJson.swarmUpstream.status, 'drift');
  } finally {
    await srv.close();
    clearHarnessCaches();
    for (const [k, v] of Object.entries(prevEnv)) {
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
    rmSync(fx.dir, { recursive: true, force: true });
  }
});
