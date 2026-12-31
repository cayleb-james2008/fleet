// Runs fleet/hooks.py beside the server, never inside its loop: OpenCode has one thread for every open chat.
import { spawn } from "node:child_process";
import { realpathSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export const ROOT = dirname(dirname(dirname(realpathSync(fileURLToPath(import.meta.url)))));

/** A file in Fleet's own store, the folder fleet/store.py calls state_dir. */
export const statePath = (name) =>
  join(process.env.HARNESS_HOME || join(process.env.XDG_DATA_HOME || join(homedir(), ".local", "share"), "unified-agent-harness"), name);

/**
 * @param {"prompt" | "cut"} event
 * @param {Record<string, unknown>} payload
 * @returns {Promise<string>} what the chat should be told, or "" when there is nothing or the hook failed
 */
export function ask(event, payload, timeout = 4000) {
  return new Promise((resolve) => {
    let out = "";
    try {
      const child = spawn("python3", ["-I", join(ROOT, "fleet", "hooks.py"), event, "--format", "opencode"], { timeout, stdio: ["pipe", "pipe", "ignore"] });
      child.on("error", () => resolve(""));
      child.stdin.on("error", () => {});
      child.stdout.setEncoding("utf8");
      child.stdout.on("data", (chunk) => (out += chunk));
      child.on("close", () => {
        try {
          resolve(String(JSON.parse(out).say ?? ""));
        } catch {
          resolve("");
        }
      });
      child.stdin.end(JSON.stringify(payload));
    } catch {
      resolve("");
    }
  });
}