// One thread runs the whole OpenCode server, so one slow piece of plugin code holds every session. That was invisible:
// it looked like a slow model. This heartbeat notes each standstill and the call it came with; `fleet efficiency` lists them.
import { appendFileSync, mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { statePath } from "./hook-runner.mjs";

const BEAT = 1000;
const STILL = 3000;
const RUNNING = "__fleetHeartbeat";

let lastCall = ""; // shared by every project's copy of the plugin

const append = (row) => {
  const file = statePath("freezes.jsonl");
  mkdirSync(dirname(file), { recursive: true });
  appendFileSync(file, `${JSON.stringify(row)}\n`);
};

/** @returns {() => void} one beat: writes a row when the last one was much longer ago than it should be */
export function beat(write = append, clock = () => performance.now(), wall = Date.now) {
  let last = clock(); // does not run while the PC sleeps
  return () => {
    const late = clock() - last - BEAT;
    last = clock();
    if (late < STILL) return;
    try {
      write({ at: Math.round(wall() / 1000), seconds: Math.round(late / 100) / 10, call: lastCall });
    } catch {
      // a missed note must never break a session
    }
  };
}

/** @param {any} ctx */
export async function registerHeartbeat(ctx) {
  await ctx?.tool?.hook?.("execute.before", (call) => {
    lastCall = `${call?.tool} in ${call?.sessionID}`;
  });
  globalThis[RUNNING]?.(); // a newer copy of this file takes over
  const timer = setInterval(beat(), BEAT);
  timer.unref?.();
  globalThis[RUNNING] = () => clearInterval(timer);
}