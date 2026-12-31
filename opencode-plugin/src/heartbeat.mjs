// One thread runs the whole OpenCode server, so one slow piece of code holds every session. That was invisible:
// it looked like a slow model. This heartbeat notes each standstill and what was going on, in freezes.jsonl.
import { appendFileSync, mkdirSync, readFileSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { Worker } from "node:worker_threads";
import { statePath } from "./run.mjs";

const BEAT = 1000;
const STILL = 3000;
const RUNNING = "__fleetHeartbeat";

// On globalThis: each project's copy of the plugin is its own module and only the newest one's timer runs, so a note
// kept in the module was empty for calls made elsewhere (233 of 283 freezes, Dec 25 to 30).
const seen = (globalThis.__fleetSeen ??= { call: "", open: new Map(), ended: [] });

export function callStarted(call, now = Date.now()) {
  seen.call = `${call?.tool} in ${call?.sessionID}`;
  if (seen.open.size > 200) seen.open.clear(); // calls that never reported an end
  seen.open.set(call?.id ?? call?.callID ?? seen.call, { call: seen.call, at: now });
}

export function callEnded(call, now = Date.now()) {
  seen.open.delete(call?.id ?? call?.callID ?? `${call?.tool} in ${call?.sessionID}`);
  seen.ended = [...seen.ended.slice(-2), { call: `${call?.tool} in ${call?.sessionID}`, at: now }];
}

const text = (file) => {
  try {
    return readFileSync(file, "utf8");
  } catch {
    return "";
  }
};
const megabytes = (file) => {
  try {
    return Math.round(statSync(file).size / 1e6);
  } catch {
    return 0;
  }
};
const stalled = (kind) => Number(/^some .*total=(\d+)/m.exec(text(`/proc/pressure/${kind}`))?.[1] ?? 0) / 1e6;
const database = () =>
  process.env.OPENCODE_DB || join(process.env.XDG_DATA_HOME || join(homedir(), ".local", "share"), "opencode", "opencode.db");

// Code Mode (OpenCode, not ours) keeps a script's top-level variables and saves them all after a call that changes
// them, on the server's one thread. 630 MB of them held it 8 to 19 s each call (measured 2026-12-31).
const sqlite = await import("bun:sqlite")
  .then((bun) => (file) => new bun.Database(file, { readonly: true }))
  .catch(() => import("node:sqlite").then((node) => (file) => new node.DatabaseSync(file, { readOnly: true })))
  .catch(() => null);

/** @returns {Record<string, number>} session -> MB of saved script variables, for those holding 20 MB or more */
export function savedState(sessions, file = database()) {
  if (!sqlite || !sessions.length) return {};
  let db;
  try {
    db = sqlite(file);
    const find = db.prepare("select bytes from codemode_repl_session where session_id = ?");
    return Object.fromEntries(sessions.map((id) => [id, Math.round((find.get(id)?.bytes ?? 0) / 1e6)]).filter(([, mb]) => mb >= 20));
  } catch {
    return {};
  } finally {
    db?.close();
  }
}

// A side thread forces one byte to disk every two seconds and keeps the slowest. It runs while the server's thread
// stands still, so the row says how the disk was doing just then (Dec 30: most stalls came with writes of 1 s or more).
const PROBE = `
const { workerData: { file, shared } } = require("node:worker_threads");
const fs = require("node:fs");
const worst = new Int32Array(shared);
fs.mkdirSync(require("node:path").dirname(file), { recursive: true });
setInterval(() => {
  const from = Date.now();
  try { const f = fs.openSync(file, "w"); fs.writeSync(f, "x"); fs.fdatasyncSync(f); fs.closeSync(f); } catch { return; }
  Atomics.store(worst, 0, Math.max(Atomics.load(worst, 0), Date.now() - from));
}, workerData.every);`;

/** @returns {{ take: () => number, stop: () => void }} take: slowest write since the last take, in ms */
export function diskProbe(file = statePath("disk-probe"), every = 2000) {
  const shared = new SharedArrayBuffer(4);
  const worst = new Int32Array(shared);
  try {
    const worker = new Worker(PROBE.replace("workerData.every", String(every)), { eval: true, workerData: { file, shared } });
    worker.on("error", () => {});
    worker.unref();
    return { take: () => Atomics.exchange(worst, 0, 0), stop: () => void worker.terminate() };
  } catch {
    return { take: () => 0, stop: () => {} };
  }
}

/** Counters that tell computing from waiting. A few small /proc reads, about 0.1 ms a second. */
export function sample() {
  const [run = 0, queued = 0] = text("/proc/thread-self/schedstat").split(" ").map(Number);
  const stat = text("/proc/thread-self/stat");
  const cpu = process.cpuUsage();
  return {
    main: run / 1e9, // this thread on a processor, seconds
    queued: queued / 1e9, // this thread ready but waiting for one
    cpu: (cpu.user + cpu.system) / 1e6, // every thread of the server
    faults: Number(stat.slice(stat.lastIndexOf(")") + 2).split(" ")[9] ?? 0), // pages read back from disk or swap
    io: stalled("io"), // the machine waiting on disk
    memory: stalled("memory"), // the machine waiting on memory
  };
}

/** One word for the likely cause, from what moved while the loop stood still. */
export function cause(seconds, moved, saved = {}) {
  // 20 MB is under a second; the biggest holder has to be large enough for this standstill
  if (moved.main >= seconds * 0.6 && Math.max(0, ...Object.values(saved)) >= seconds * 20) return "saved script data";
  if (moved.main >= seconds * 0.6) return "computing";
  if (moved.queued >= seconds * 0.5) return "processor busy";
  if (moved.memory >= seconds * 0.5 || moved.faults > 1000 * seconds) return "memory";
  if (moved.io >= seconds * 0.5 || moved.diskMs >= 1000) return "disk";
  return "waiting";
}

const round = (value) => Math.round(value * 10) / 10;

const sessionsAtWork = () => [...new Set([...seen.open.values(), ...seen.ended].map((c) => c.call.split(" in ")[1]))];

function context(now) {
  const age = (at) => round((now - at) / 1000);
  return {
    open: [...seen.open.values()].slice(-5).map((c) => `${c.call} ${age(c.at)}s`),
    ended: seen.ended.map((c) => `${c.call} ${age(c.at)}s ago`),
    rssMB: Math.round(process.memoryUsage.rss() / 1e6),
    dbMB: megabytes(database()),
    walMB: megabytes(`${database()}-wal`),
  };
}

const append = (row) => {
  const file = statePath("freezes.jsonl");
  mkdirSync(dirname(file), { recursive: true });
  appendFileSync(file, `${JSON.stringify(row)}\n`);
};

/** @returns {() => void} one beat: writes a row when the last one was much longer ago than it should be */
export function beat(write = append, clock = () => performance.now(), wall = Date.now, read = sample, held = savedState, disk = () => 0) {
  let last = clock(); // does not run while the PC sleeps
  let before = read();
  return () => {
    const late = clock() - last - BEAT;
    last = clock();
    const after = read();
    const moved = Object.fromEntries(Object.keys(after).map((key) => [key, round(after[key] - before[key])]));
    before = after;
    const diskMs = disk(); // taken every beat, so the figure belongs to this one
    if (late < STILL) return;
    try {
      const seconds = round(late / 1000);
      const now = wall();
      const stateMB = held(sessionsAtWork());
      moved.diskMs = diskMs;
      write({ at: Math.round(now / 1000), seconds, call: seen.call, cause: cause(seconds, moved, stateMB), stateMB, ...moved, ...context(now) });
    } catch {
      // a missed note must never break a session
    }
  };
}

/** @param {any} ctx */
export async function registerHeartbeat(ctx) {
  await ctx?.tool?.hook?.("execute.before", (call) => callStarted(call));
  await ctx?.tool?.hook?.("execute.after", (call) => callEnded(call));
  globalThis[RUNNING]?.(); // a newer copy of this file takes over
  const probe = diskProbe();
  const timer = setInterval(beat(append, undefined, undefined, sample, savedState, probe.take), BEAT);
  timer.unref?.();
  globalThis[RUNNING] = () => {
    clearInterval(timer);
    probe.stop();
  };
}