// Runs Fleet's Python hooks beside the server, never inside its loop: a synchronous spawn froze every open session for
// 50 to 145 ms each time one session started, was typed in or went idle.
import { spawn } from "node:child_process";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { realpathSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const FLEET_ROOT = dirname(dirname(dirname(realpathSync(fileURLToPath(import.meta.url)))));

/** A file in Fleet's own store, the folder harness_runtime/core.py calls state_dir. */
export const statePath = (name) =>
  join(process.env.HARNESS_HOME || join(process.env.XDG_DATA_HOME || join(homedir(), ".local", "share"), "unified-agent-harness"), name);

/**
 * @param {string} script file name under scripts/
 * @param {Record<string, unknown>} payload
 * @param {number} timeout
 * @returns {Promise<Record<string, any>>} the hook's JSON answer, or {} when it fails: a hook never breaks a session
 */
export function runHook(script, payload, timeout) {
  return new Promise((resolve) => {
    let out = "";
    try {
      const child = spawn("python3", ["-I", join(FLEET_ROOT, "scripts", script), "--format", "opencode"], { timeout, stdio: ["pipe", "pipe", "ignore"] });
      child.on("error", () => resolve({}));
      child.stdin.on("error", () => {});
      child.stdout.setEncoding("utf8");
      child.stdout.on("data", (chunk) => (out += chunk));
      child.on("close", (code) => {
        try {
          const answer = code === 0 ? JSON.parse(out) : {};
          resolve(answer && typeof answer === "object" ? answer : {});
        } catch {
          resolve({});
        }
      });
      child.stdin.end(JSON.stringify(payload));
    } catch {
      resolve({});
    }
  });
}

/** The vault's decisions and lessons for this folder; one run serves every session that asks within 15 seconds. */
export function sessionContext(cwd, ttl = 15_000, run = runHook) {
  let at = 0;
  let last = Promise.resolve("");
  return () => {
    if (Date.now() - at < ttl) return last;
    at = Date.now();
    last = run("decisions_hook.py", { cwd }, 3_000).then((answer) => {
      if (typeof answer.context === "string" && answer.context) return answer.context;
      at = 0; // a failed run is not remembered
      return "";
    });
    return last;
  };
}

/** The skills that fit what was just typed, or "". */
export const skillNote = async (cwd, prompt, sessionID) => {
  const answer = await runHook("skill_router.py", { cwd, prompts: [prompt], session_id: sessionID }, 8_000);
  return typeof answer.context === "string" ? answer.context : "";
};