// Fixture harness for Fleet v1.0 Antigravity Sidecar UI verification.
// Starts sidecars/fleet_pane/main.mjs against a realistic temporary <appData>/brain
// plus a real temporary git repo + worktree (off /tmp, inside frontend/e2e/.out).
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";

export const E2E = import.meta.dirname;
export const ROOT = path.resolve(E2E, "../..");
export const OUT = path.join(E2E, ".out");
function resolveChromeExecutable() {
  if (process.env.E2E_CHROME) return process.env.E2E_CHROME;
  const cacheDir = path.join(process.env.HOME || "", ".cache", "ms-playwright");
  if (fs.existsSync(cacheDir)) {
    for (const entry of fs.readdirSync(cacheDir).sort().reverse()) {
      if (!entry.startsWith("chromium")) continue;
      for (const rel of ["chrome-linux64/chrome", "chrome-linux/chrome", "chrome-headless-shell-linux64/chrome-headless-shell"]) {
        const candidate = path.join(cacheDir, entry, rel);
        if (fs.existsSync(candidate)) return candidate;
      }
    }
  }
  for (const sys of ["/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"]) {
    if (fs.existsSync(sys)) return sys;
  }
  return undefined;
}

export const CHROME = resolveChromeExecutable();
export const CHROME_LAUNCH_OPTS = {
  ...(CHROME ? { executablePath: CHROME } : {}),
  headless: true,
  args: [
    "--disable-gpu",
    "--disable-gpu-compositing",
    "--disable-gpu-sandbox",
    "--disable-accelerated-2d-canvas",
    "--disable-accelerated-video-decode",
    "--num-raster-threads=1",
  ],
  env: {
    ...process.env,
    LIBGL_ALWAYS_SOFTWARE: "1",
    VK_ICD_FILENAMES: "/dev/null",
  },
};

export let BASE = "";
export let REPO_DIR = "";
export const results = [];

let serverProc = null;
let appDataDir = "";

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, "127.0.0.1", () => {
      const p = srv.address().port;
      srv.close(() => resolve(p));
    });
    srv.on("error", reject);
  });
}

export function build() {
  execFileSync("npm", ["run", "build"], {
    cwd: path.join(ROOT, "frontend"),
    stdio: "inherit",
  });
}

function makePngBytes() {
  // Valid 1x1 PNG buffer
  return Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
    "base64",
  );
}

export function seed({ fresh = true } = {}) {
  const scratch = path.join(OUT, "fixture-data");
  if (fresh) fs.rmSync(scratch, { recursive: true, force: true });
  fs.mkdirSync(scratch, { recursive: true });

  appDataDir = path.join(scratch, "appdata");
  const coordA = "11111111-1111-1111-1111-111111111111";
  const builderA = "22222222-2222-2222-2222-222222222222";
  const verifierA = "33333333-3333-3333-3333-333333333333";
  const killedA = "44444444-4444-4444-4444-444444444444";
  const coordB = "55555555-5555-5555-5555-555555555555";

  const swDirA = path.join(appDataDir, "brain", coordA, ".system_generated", "swarm");
  const swDirB = path.join(appDataDir, "brain", coordB, ".system_generated", "swarm");
  fs.mkdirSync(swDirA, { recursive: true });
  fs.mkdirSync(swDirB, { recursive: true });

  for (const id of [coordA, builderA, verifierA, killedA, coordB]) {
    fs.mkdirSync(path.join(appDataDir, "brain", id, ".system_generated", "logs"), { recursive: true });
  }

  const shotPath = path.join(appDataDir, "brain", builderA, "triage-shot.png");
  const liveShotDir = path.join(appDataDir, "brain", builderA, "screenshots");
  fs.mkdirSync(liveShotDir, { recursive: true });
  const liveShotPath = path.join(liveShotDir, "live-progress-step.png");
  fs.writeFileSync(shotPath, makePngBytes());
  fs.writeFileSync(liveShotPath, makePngBytes());

  fs.writeFileSync(
    path.join(swDirA, "members.json"),
    JSON.stringify({
      title: "Release 1.0 Sidebar",
      members: {
        coordinator: { conversation_id: coordA, role: "coordinator", model: "gemini-3-pro", wake_mode: "mentions", last_read_seq: 3 },
        builder: { conversation_id: builderA, role: "worker", model: "gemini-3-pro", wake_mode: "mentions", last_read_seq: 4, workspace_mode: "share" },
        verifier: { conversation_id: verifierA, role: "worker", model: "gemini-3-flash", wake_mode: "working", last_read_seq: 2 },
        "old-helper": { conversation_id: killedA, role: "worker", model: "gemini-3-flash", killed: true, last_read_seq: 1 },
      },
    }),
  );

  fs.writeFileSync(
    path.join(swDirA, "plan.json"),
    JSON.stringify({
      title: "Fleet v1.0",
      goal: "Verify Antigravity-native sidebar UX at 380px and 1440px",
      gate: "node --test && npm run check:ui",
      workstreams: [
        { id: "ws-1", title: "Sidecar Node store & routes", owner: "builder", status: "done" },
        { id: "ws-2", title: "Cold Playwright gate", owner: "verifier", status: "running" },
      ],
      milestones: [
        { title: "Backend Tests", status: "done" },
        { title: "UI Verification", status: "in_progress" },
      ],
    }),
  );

  fs.writeFileSync(
    path.join(swDirA, "board.jsonl"),
    [
      JSON.stringify({ seq: 1, agent: "coordinator", text: "@all Ship Fleet v1.0 sidecar plugin cleanly.", time: "2026-11-25 13:10:00" }),
      JSON.stringify({ seq: 2, agent: "builder", text: "@coordinator Built sidecar backend + CWE-22/59 frame confinement.", time: "2026-11-25 13:14:00" }),
      JSON.stringify({ seq: 3, agent: "coordinator", text: "@builder Confirm #2 gzip ETag behavior and hand off to @verifier.", time: "2026-11-25 13:16:00" }),
      JSON.stringify({
        seq: 4,
        agent: "builder",
        text: `@verifier [done] Sidecar ready for cold check.\nScreenshot: ${shotPath} | Aux pane shot`,
        time: "2026-11-25 13:19:00",
      }),
    ].join("\n") + "\n",
  );

  fs.writeFileSync(
    path.join(appDataDir, "brain", builderA, ".system_generated", "logs", "transcript.jsonl"),
    [
      JSON.stringify({
        step_index: 0,
        type: "PLANNER_RESPONSE",
        model: "gemini-3-pro",
        input_tokens: 12000,
        cache_read_tokens: 4500,
        output_tokens: 680,
        tool_calls: [{ name: "run_command", args: { toolSummary: '"Run sidecar security tests"' } }],
        created_at: "2026-11-25T13:15:00Z",
      }),
      JSON.stringify({ type: "GENERIC", status: "DONE", step_index: 1 }),
      JSON.stringify({
        step_index: 2,
        type: "PLANNER_RESPONSE",
        model: "gemini-3-pro",
        input_tokens: 4000,
        cache_read_tokens: 2000,
        output_tokens: 220,
        content: "All 7 backend checks pass. Should I tag release/1.0.0 now?",
        tool_calls: [],
        created_at: "2026-11-25T13:19:05Z",
      }),
    ].join("\n"),
  );

  fs.writeFileSync(
    path.join(appDataDir, "brain", verifierA, ".system_generated", "logs", "transcript.jsonl"),
    JSON.stringify({
      step_index: 0,
      type: "PLANNER_RESPONSE",
      model: "gemini-3-flash",
      input_tokens: 3200,
      cache_read_tokens: 800,
      output_tokens: 190,
      thinking: "**Auditing Host-403 and CWE-59 frame guard**",
      tool_calls: [{ name: "read_file", args: { AbsolutePath: "/home/demo/main.mjs" } }],
      created_at: "2026-11-25T13:20:00Z",
    }),
  );

  // Secondary swarm for switcher checks
  fs.writeFileSync(
    path.join(swDirB, "members.json"),
    JSON.stringify({
      title: "Docs & Changelog Polish",
      members: {
        coordinator: { conversation_id: coordB, role: "coordinator", wake_mode: "mentions", last_read_seq: 1 },
      },
    }),
  );
  fs.writeFileSync(
    path.join(swDirB, "board.jsonl"),
    JSON.stringify({ seq: 1, agent: "coordinator", text: "Updated README for v1.0.0 plugin.", time: "2026-11-25 12:00:00" }) + "\n",
  );

  // Real temporary git repo + 1 worktree for Worktrees tab verification
  REPO_DIR = path.join(scratch, "git-repo");
  const wtDir = path.join(scratch, "git-repo-wt");
  fs.mkdirSync(REPO_DIR, { recursive: true });
  execFileSync("git", ["init", "-b", "main", REPO_DIR], { stdio: "ignore" });
  execFileSync("git", ["-C", REPO_DIR, "config", "user.email", "test@fleet.local"], { stdio: "ignore" });
  execFileSync("git", ["-C", REPO_DIR, "config", "user.name", "Fleet Test"], { stdio: "ignore" });
  fs.writeFileSync(path.join(REPO_DIR, "README.md"), "# Fleet Repo\n");
  execFileSync("git", ["-C", REPO_DIR, "add", "."], { stdio: "ignore" });
  execFileSync("git", ["-C", REPO_DIR, "commit", "-m", "Initial fixture commit"], { stdio: "ignore" });
  execFileSync("git", ["-C", REPO_DIR, "worktree", "add", "-b", "lane/verify", wtDir], { stdio: "ignore" });
  fs.writeFileSync(path.join(wtDir, "untracked.txt"), "dirty\n");

  // Isolated cross-harness, SOTA research, and Harness² fixture roots (prevents host state leakage in CI/docs screenshots)
  const fixtureHome = path.join(scratch, "harness-home");
  const fixtureUnified = path.join(scratch, "unified-harness");
  const fixtureH2 = path.join(scratch, "harness-squared");
  const fixtureBin = path.join(scratch, "bin");
  for (const rel of [
    ".gemini/config/skills/fleet",
    ".config/opencode/skills/fleet",
    ".claude/skills/fleet",
    ".hermes/skills/fleet",
  ]) {
    fs.mkdirSync(path.join(fixtureHome, rel), { recursive: true });
    fs.writeFileSync(path.join(fixtureHome, rel, "SKILL.md"), "# Fleet\n");
  }
  fs.writeFileSync(path.join(fixtureHome, ".gemini/config/AGENTS.md"), "# Agent Rules\n");
  fs.writeFileSync(path.join(fixtureHome, ".config/opencode/AGENTS.md"), "# Agent Rules\n");
  fs.writeFileSync(path.join(fixtureHome, ".claude/CLAUDE.md"), "# Agent Rules\n");
  fs.writeFileSync(path.join(fixtureHome, ".hermes/SOUL.md"), "# Agent Rules\n");

  fs.mkdirSync(fixtureUnified, { recursive: true });
  fs.writeFileSync(
    path.join(fixtureUnified, "radar.json"),
    JSON.stringify({
      generated_at: "2026-12-01T10:00:00Z",
      domains: {
        "frontier-labs": {
          label: "Agent Harnesses & Skills",
          refreshed_at: "2026-12-01",
          repos: [
            {
              full_name: "anthropics/skills",
              html_url: "https://github.com/anthropics/skills",
              stars: 201736,
              pushed_at: "2026-12-01T00:00:00Z",
              language: "Python",
              description: "Public repository for composable Agent Skills and evaluation workflows.",
            },
            {
              full_name: "google/adk-python",
              html_url: "https://github.com/google/adk-python",
              stars: 16400,
              pushed_at: "2026-12-01T00:00:00Z",
              language: "Python",
              description: "Code-first toolkit for building, evaluating, and deploying multi-agent systems.",
            },
          ],
        },
      },
      tracked: [
        {
          repo: "anthropics/skills",
          kind: "skills",
          local_exists: true,
          upstream_pushed_at: "2026-12-01T00:00:00Z",
          stars: 201736,
          stale: false,
        },
      ],
    }),
  );
  fs.writeFileSync(
    path.join(fixtureUnified, "SOTA-ARCHITECTURE.md"),
    [
      "# SOTA Agent Harness Architecture",
      "",
      "Synthesis of modern planner, evaluator, context hygiene, and tool verification patterns.",
      "",
      "## 1. Planner, Builder & Cold Evaluator",
      "",
      "1. **Default-FAIL JSON Contracts**: Acceptance criteria remain failing until live artifacts pass independent verification.",
      "2. **Independent Verifier Loops**: Separate planning, implementation, and cold behavioral inspection before signoff.",
      "",
      "## 2. Context Hygiene & Progressive Disclosure",
      "",
      "1. **Bounded Instruction Budgets**: Keep global rules concise and activate specialized skills only on demand.",
      "2. **Event-Driven Swarm Coordination**: Replace polling loops with mention-triggered wakeups and isolated worktrees.",
    ].join("\n"),
  );
  fs.writeFileSync(
    path.join(fixtureUnified, "TRENDING-RADAR.md"),
    "# Trending Radar\n\nGenerated: `2026-12-01T10:00:00Z`.\n\n| `anthropics/skills` | reference | present | 2026-12-01 | 201736 | current |\n",
  );

  fs.mkdirSync(path.join(fixtureH2, "library/coding/entries/2026-11-30-sidecar-memory-cap"), { recursive: true });
  fs.writeFileSync(
    path.join(fixtureH2, "library/coding/entries/2026-11-30-sidecar-memory-cap/EXPERIENCE.md"),
    [
      "# Sidecar heap ceiling needs 64MB",
      "",
      "- date: 2026-11-30",
      "verdict: helped",
      "",
      "## Transferable lesson",
      "- **cue**: Node sidecar crashes on OOM when spawning child checks under tight heap caps.",
      "- **lesson**: Bump --max-old-space-size=64 and stream large JSONL boards incrementally.",
      "- **confidence**: high",
    ].join("\n"),
  );
  fs.mkdirSync(path.join(fixtureH2, "library/security/entries/2026-11-29-loopback-origin-guard"), { recursive: true });
  fs.writeFileSync(
    path.join(fixtureH2, "library/security/entries/2026-11-29-loopback-origin-guard/EXPERIENCE.md"),
    [
      "# Mutating HTTP routes enforce loopback Host and Origin checks",
      "",
      "- date: 2026-11-29",
      "verdict: helped",
      "",
      "## Transferable lesson",
      "- **cue**: Local sidecars expose POST routes reachable by cross-origin pages if unchecked.",
      "- **lesson**: Validate Host and Origin against explicit loopback allowances on every POST route.",
      "- **confidence**: high",
    ].join("\n"),
  );
  fs.writeFileSync(
    path.join(fixtureH2, "PROPOSALS.md"),
    [
      "# Proposals",
      "",
      "## Enforce isolated worktrees for concurrent writers",
      "- **target**: `skills/fleet/SKILL.md`",
      "- **exact change**: Require share or branch workspace mode whenever two writers run in parallel.",
      "- **supporting entry**: `library/coding/entries/2026-11-30-sidecar-memory-cap/`",
      "- **status**: proposed",
    ].join("\n"),
  );

  fs.mkdirSync(fixtureBin, { recursive: true });
  fs.writeFileSync(
    path.join(fixtureBin, "harness-sync"),
    [
      "#!/usr/bin/env node",
      "const cmd = process.argv[2] || 'doctor';",
      "if (cmd === 'doctor') {",
      "  console.log(JSON.stringify({",
      "    ok: true,",
      "    canonical_skills_count: 14,",
      "    antigravity_budget: { ok: true, violations: [] },",
      "    skill_dirs: {",
      "      '.gemini/config/skills': { exists: true, symlink_count: 14, dir_count: 0, broken_symlinks: [], missing_canonical: [] },",
      "      '.config/opencode/skills': { exists: true, symlink_count: 14, dir_count: 0, broken_symlinks: [], missing_canonical: [] },",
      "      '.claude/skills': { exists: true, symlink_count: 14, dir_count: 0, broken_symlinks: [], missing_canonical: [] },",
      "      '.hermes/skills': { exists: true, symlink_count: 14, dir_count: 0, broken_symlinks: [], missing_canonical: [] },",
      "    },",
      "    adapters: {",
      "      '.gemini/config/AGENTS.md': { exists: true, in_sync: true },",
      "      '.config/opencode/AGENTS.md': { exists: true, in_sync: true },",
      "      '.claude/CLAUDE.md': { exists: true, in_sync: true },",
      "      '.hermes/SOUL.md': { exists: true, in_sync: true },",
      "    },",
      "  }));",
      "} else {",
      "  console.log(JSON.stringify({ ok: true, created: 0, updated: 1, adapters_updated: 4 }));",
      "}",
    ].join("\n"),
    { mode: 0o755 },
  );
  // The gate clicks "Check for updates", which runs harness-radar. Stub it so the
  // suite does not depend on that tool being installed on the host (CI has none).
  fs.writeFileSync(path.join(fixtureBin, "harness-radar"), "#!/usr/bin/env node\nconsole.log('radar refreshed');\n", { mode: 0o755 });
}

export async function start({ fresh = true } = {}) {
  await stop();
  seed({ fresh });
  const scratch = path.join(OUT, "fixture-data");
  const fixtureHome = path.join(scratch, "harness-home");
  const fixtureUnified = path.join(scratch, "unified-harness");
  const fixtureH2 = path.join(scratch, "harness-squared");
  const fixtureBin = path.join(scratch, "bin");
  const port = await freePort();
  serverProc = spawn(
    "node",
    [path.join(ROOT, "sidecars/fleet_pane/main.mjs"), "--port", String(port), "--app-data-dir", appDataDir],
    {
      cwd: path.join(ROOT, "sidecars/fleet_pane"),
      stdio: ["ignore", "pipe", "pipe"],
      env: {
        ...process.env,
        HARNESS_HOME: fixtureHome,
        UNIFIED_HARNESS_ROOT: fixtureUnified,
        HARNESS_SQUARED_ROOT: fixtureH2,
        PATH: `${fixtureBin}:${process.env.PATH || ""}`,
      },
    },
  );
  BASE = `http://127.0.0.1:${port}`;
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch(`${BASE}/api/health`);
      if (r.ok) return BASE;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("Timed out waiting for fleet_pane sidecar server");
}

export async function stop() {
  if (!serverProc) return;
  const proc = serverProc;
  serverProc = null;
  if (proc.exitCode === null) {
    proc.kill("SIGTERM");
    await new Promise((resolve) => {
      const t = setTimeout(() => {
        try {
          proc.kill("SIGKILL");
        } catch {}
        resolve();
      }, 1500);
      proc.once("exit", () => {
        clearTimeout(t);
        resolve();
      });
    });
  }
}

export async function runChecks(name, fn) {
  let pass = 0;
  let total = 0;
  const check = async (label, pred) => {
    total++;
    try {
      const ok = typeof pred === "function" ? await pred() : pred;
      if (ok) {
        pass++;
        console.log(`  ok  ${label}`);
      } else {
        console.error(`  FAIL ${label}`);
      }
    } catch (err) {
      console.error(`  FAIL ${label}: ${err?.message || err}`);
    }
  };
  await fn(check);
  results.push({ name, pass, total });
  return { pass, total };
}
