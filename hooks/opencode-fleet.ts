// Fleet OpenCode plugin: injects SessionStart decisions/lessons/recall and enforces opt-in Stop contracts.
import { spawnSync } from "node:child_process";
import { realpathSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { recordEvent } from "./opencode-swarm.mjs";

const FLEET_ROOT = dirname(dirname(realpathSync(fileURLToPath(import.meta.url))));
const DECISIONS_HOOK = join(FLEET_ROOT, "scripts", "decisions_hook.py");
const STOP_GATE = join(FLEET_ROOT, "scripts", "stop_gate.py");

let cachedContext = "";
let cachedCwd = "";
let cachedAt = 0;
const CONTEXT_TTL_MS = 15_000;

function runHook(script: string, format: string, payload: Record<string, unknown>, timeoutMs: number): Record<string, unknown> {
  try {
    const res = spawnSync("python3", ["-I", script, "--format", format], {
      input: JSON.stringify(payload),
      encoding: "utf8",
      timeout: timeoutMs,
      stdio: ["pipe", "pipe", "ignore"],
    });
    if (res.status !== 0 || !res.stdout) return {};
    const parsed = JSON.parse(res.stdout.trim());
    return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

function getSessionContext(cwd: string): string {
  const now = Date.now();
  if (cachedContext && cachedCwd === cwd && now - cachedAt < CONTEXT_TTL_MS) {
    return cachedContext;
  }
  const out = runHook(DECISIONS_HOOK, "opencode", { cwd }, 3_000);
  const ctx = typeof out.context === "string" ? out.context : "";
  if (ctx) {
    cachedContext = ctx;
    cachedCwd = cwd;
    cachedAt = now;
  }
  return ctx;
}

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

const GLOBAL_KEY = "__fleetOpenCodePlugin";

export default {
  id: "fleet",
  async setup(ctx: any) {
    try {
      (globalThis as any)[GLOBAL_KEY]?.();
    } catch {
      // ignore stale cleanup errors
    }

    const cwd = typeof ctx?.directory === "string" && ctx.directory ? ctx.directory : process.cwd();

    if (ctx?.session?.hook) {
      await ctx.session.hook("context", (event: any) => {
        const text = getSessionContext(cwd);
        if (text && Array.isArray(event?.system)) {
          event.system.push({ type: "text", text });
        }
      });
    }

    const controller = new AbortController();
    if (ctx?.event?.subscribe) {
      void (async () => {
        for await (const event of ctx.event.subscribe({ signal: controller.signal })) {
          const kind = typeof event?.type === "string" ? event.type : "";
          try {
            recordEvent(event);
          } catch {
            // the ledger must never break a session
          }
          if (kind !== "session.idle" && kind !== "session.execution.succeeded") continue;
          const out = runHook(
            STOP_GATE,
            "opencode",
            { cwd, conversationId: sessionOf(event), terminationReason: "NO_TOOL_CALL" },
            22_000,
          );
          if (out.blocked === true && typeof out.reason === "string" && out.reason) {
            try {
              if (ctx?.client?.tui?.showToast) {
                await ctx.client.tui.showToast({ body: { message: out.reason, variant: "warning" } });
              } else {
                console.error(out.reason);
              }
            } catch {
              console.error(out.reason);
            }
          }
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
};
