// The lead of a piece of work gets one line about the last day's biggest loss. `fleet efficiency --line` writes it to a
// file beside the sessions, so nobody waits for it, and nothing runs unless a session starts.
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { FLEET_ROOT } from "./hook-runner.mjs";

const HOUR = 3600_000;
const FRESH = 6 * HOUR;
const USABLE = 72 * HOUR;

const file = () => join(process.env.HARNESS_HOME || join(process.env.XDG_DATA_HOME || join(homedir(), ".local", "share"), "unified-agent-harness"), "efficiency.json");

function refresh() {
  spawn("python3", ["-I", join(FLEET_ROOT, "scripts", "efficiency.py"), "--line"], { detached: true, stdio: "ignore" }).on("error", () => {}).unref();
}

/** @returns {{ line: string, age: number }} */
export function lastLine(path = file(), now = Date.now()) {
  try {
    const { at, line } = JSON.parse(readFileSync(path, "utf8"));
    return { line: String(line ?? ""), age: now - at * 1000 };
  } catch {
    return { line: "", age: Infinity };
  }
}

/** @param {any} session */
export function efficiencyLine(session, read = lastLine, update = refresh) {
  const told = new Set();
  let asked = 0;
  return async ({ sessionID }) => {
    if (told.has(sessionID)) return;
    if (told.size > 2000) told.clear();
    told.add(sessionID);
    if ((await session.get({ sessionID })).parentID) return; // for the one who decides, not for every helper
    const { line, age } = read();
    if (age > FRESH && Date.now() - asked > HOUR) {
      asked = Date.now();
      update();
    }
    if (line && age < USABLE) await session.instructions.entry.put({ sessionID, key: "fleet-efficiency", value: line });
  };
}