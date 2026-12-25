// Fleet OpenCode plugin: injects SessionStart decisions/lessons/recall and enforces opt-in Stop contracts.
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { needsInfo, recordEvent, swarmRoot } from "./opencode-swarm.mjs";
import { contextNote, registerContextHooks, registerNotes, skillsNote, typedSkillNotes } from "./context-hooks.mjs";
import { efficiencyLine } from "./efficiency-line.mjs";
import { registerHeartbeat } from "./heartbeat.mjs";
import { registerHelpers } from "./helpers.mjs";
import { FLEET_ROOT, runHook, sessionContext, skillNote } from "./hook-runner.mjs";
import { registerSkillBudget } from "./skill-budget.mjs";
import { wrapUp } from "./wrap-up.mjs";
import { Plugin } from "@opencode/plugin";

// Canonical server part lives in this package (src/); hooks/opencode-fleet.ts is a legacy shim.

function sessionOf(event: any): string {
  const data = event?.data ?? event?.properties ?? event;
  const candidates = [
    event?.location?.sessionID,
    data?.sessionID,
    data?.session?.id,
    data?.info?.id,
    data?.id,
  ];
  for (const value of candidates) {
    if (typeof value === "string" && value) return value;
  }
  return "default";
}

let lastPreviewCheckAt = 0;

// The live preview is a required piece of this plugin, not an optional extra:
// setup guarantees its two feeds are running — the swarm sync poller (grouped,
// titled ledgers) and the Fleet UI server — spawning each detached only when
// down. Re-checked on a 60s cooldown so a crashed or timed-out server recovers.
function ensureLivePreview(force = false): void {
  const now = Date.now();
  if (!force && now - lastPreviewCheckAt < 60_000) return;
  lastPreviewCheckAt = now;
  try {
    const root = swarmRoot();
    let alive = false;
    try {
      const pid = Number(readFileSync(join(root, "sync.pid"), "utf8").trim());
      if (pid > 0) {
        process.kill(pid, 0);
        alive = true;
      }
    } catch { /* not running yet */ }
    if (!alive) {
      const child = spawn("python3", ["-I", join(FLEET_ROOT, "scripts", "opencode_swarm_sync.py"), "--interval", "3"], {
        detached: true,
        stdio: "ignore",
      });
      child.unref();
    }
  } catch { /* preview guarantee must never break a session */ }
  void (async () => {
    let up = false;
    try {
      const resp = await fetch("http://127.0.0.1:18430/api/health", { signal: AbortSignal.timeout(800) });
      up = resp.ok;
    } catch { /* UI down */ }
    if (up) return;
    try {
      const child = spawn("python3", ["-I", join(FLEET_ROOT, "harness.py"), "ui"], {
        detached: true,
        stdio: "ignore",
        cwd: FLEET_ROOT,
      });
      child.unref();
    } catch { /* preview guarantee must never break a session */ }
  })();
}

// An opt-in Stop contract that is not met is shown to the owner; it never holds the event loop.
async function checkStop(ctx: any, cwd: string, sessionID: string): Promise<void> {
  const out = await runHook("stop_gate.py", { cwd, conversationId: sessionID, terminationReason: "NO_TOOL_CALL" }, 22_000);
  if (out.blocked !== true || typeof out.reason !== "string" || !out.reason) return;
  try {
    if (!ctx?.client?.tui?.showToast) throw new Error("no toast");
    await ctx.client.tui.showToast({ body: { message: out.reason, variant: "warning" } });
  } catch {
    console.error(out.reason);
  }
}

const GLOBAL_KEY = "__fleetOpenCodePlugin";

// Seed the swarm bridge with sessions that already exist: subscribing only sees
// session.created for sessions born after setup, so a plugin (re)load otherwise
// leaves every running session a bare, parentless "coordinator" in the pane.
async function seedSwarm(ctx: any, cwd: string): Promise<void> {
  const list = ctx?.session?.list;
  if (typeof list !== "function") return;
  const now = Date.now();
  let cursor: string | undefined;
  for (let page = 0; page < 5; page++) {
    let result: any;
    try {
      result = await list.call(ctx.session, { directory: cwd, limit: 100, ...(cursor ? { cursor } : {}) });
    } catch {
      return; // seeding must never break a session
    }
    const items: any[] = Array.isArray(result?.data) ? result.data : Array.isArray(result) ? result : Array.isArray(result?.sessions) ? result.sessions : [];
    const sorted = [...items].sort((a, b) => ((a?.time?.created ?? 0) - (b?.time?.created ?? 0)));
    for (const s of sorted) {
      if (!s?.id || s.time?.archived) continue;
      const updated = s.time?.updated ?? s.time?.created ?? 0;
      if (updated && now - updated > 7 * 24 * 3600_000) continue; // 7d retention window, same as scripts/opencode_swarm_sync.py: do not flood the pane with history
      try {
        recordEvent({ type: "session.created", data: { sessionID: s.id, info: s } });
      } catch { /* ledger must never break a session */ }
    }
    cursor = result?.cursor?.next;
    if (!cursor) break;
  }
}

export default Plugin.define({
  id: "fleet",
  async setup(ctx: any) {
    try {
      (globalThis as any)[GLOBAL_KEY]?.();
    } catch {
      // ignore stale cleanup errors
    }

    const cwd =
      typeof ctx?.location?.directory === "string" && ctx.location.directory
        ? ctx.location.directory
        : typeof ctx?.directory === "string" && ctx.directory
          ? ctx.directory
          : process.cwd();
    void seedSwarm(ctx, cwd).catch(() => { /* seeding must never break a session */ });
    ensureLivePreview(true);
    // (ctx probe removed 2026-12-09: seed path verified live, see hooks/test_opencode_swarm_backfill.mjs)

    const getContext = sessionContext(cwd);
    if (ctx?.session?.instructions?.entry?.put) {
      await registerNotes(ctx.session, [
        contextNote(ctx.session, getContext),
        skillsNote(ctx.session, (prompt, id) => skillNote(cwd, prompt, id)),
        typedSkillNotes(ctx.session, async () => (await ctx.skill.list()).data),
        wrapUp(ctx.session),
        efficiencyLine(ctx.session),
      ]);
    } else if (ctx?.session?.hook) await registerContextHooks(ctx.session, getContext);
    // Each on its own: a host that lacks one of these still gets the rest.
    for (const register of [registerHelpers, registerSkillBudget, registerHeartbeat]) await register(ctx, FLEET_ROOT).catch(() => {});

    const controller = new AbortController();
    const backfillAttempts = new Map<string, number>();
    if (ctx?.event?.subscribe) {
      void (async () => {
        for await (const event of ctx.event.subscribe({ signal: controller.signal })) {
          const kind = typeof event?.type === "string" ? event.type : "";
          if (kind === "session.created" || kind === "session.status") {
            ensureLivePreview();
          }
          try {
            const recorded = recordEvent(event) as { sessionID?: string } | null;
            const sid = recorded?.sessionID;
            if (sid && needsInfo(sid)) {
              const attemptNow = Date.now();
              const lastAttempt = backfillAttempts.get(sid) ?? 0;
              // One attempt per 30s per session: a slow/timed-out get may retry on a
              // later bare event without storming on every status tick.
              if (attemptNow - lastAttempt >= 30000) {
                if (backfillAttempts.size > 10000) backfillAttempts.clear();
                backfillAttempts.set(sid, attemptNow);
                const get = ctx?.session?.get;
                if (typeof get === "function") {
                  // Fire-and-forget with a deadline: a hanging get must never stall the event loop for later sessions.
                  void Promise.race([
                    Promise.resolve().then(() => get.call(ctx.session, { sessionID: sid })),
                    new Promise((_, reject) => setTimeout(() => reject(new Error("fleet backfill timeout")), 10000)),
                  ])
                  .then((got: any) => {
                    const info = got?.data ?? got;
                    if (info?.id) recordEvent({ type: "session.created", data: { sessionID: info.id, info } });
                  })
                  .catch(() => { /* backfill is best-effort */ });
                }
              }
            }
          } catch {
            // the ledger must never break a session
          }
          if (kind !== "session.idle" && kind !== "session.execution.succeeded") continue;
          // One subscription hears every project's sessions: the event says whose folder it is.
          void checkStop(ctx, (event as any)?.location?.directory ?? cwd, sessionOf(event)).catch(() => {});
        }
      })().catch(() => {
        // subscriber ended
      });
    }

    const stop = () => {
      try {
        controller.abort();
        if ((globalThis as any)[GLOBAL_KEY] === stop) (globalThis as any)[GLOBAL_KEY] = null;
      } catch {
        // teardown must never throw
      }
    };
    (globalThis as any)[GLOBAL_KEY] = stop;
    return stop;
  },
});
