// A freeze is recorded with what was running, whichever project's copy of the plugin saw the call.
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

// The beat that registerHeartbeat starts is a real one: what this test holds up goes into a store of its own.
const store = (process.env.HARNESS_HOME = mkdtempSync(join(tmpdir(), "fleet-store-")));
const src = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const load = (copy) => import(`${pathToFileURL(join(src, "heartbeat.mjs")).href}?copy=${copy}`);
const [elsewhere, timing] = [await load("a"), await load("b")]; // two projects, two module copies

const hooks = {};
await elsewhere.registerHeartbeat({ tool: { hook: async (name, fn) => (hooks[name] = fn) } });
hooks["execute.before"]({ tool: "shell", sessionID: "ses_x", id: "call_1" });

const rows = [];
let now = 0;
const tick = timing.beat((row) => rows.push(row), () => now, () => 5_000_000);
tick();
assert.equal(rows.length, 0, "an on-time beat writes nothing");
const startMain = timing.sample().main;
const until = performance.now() + 3500;
const limit = performance.now() + 30_000;
while (performance.now() < until || (startMain > 0 && timing.sample().main - startMain < 3.2 && performance.now() < limit)); // >= 3.2 s of actual main-thread CPU even under load
now = 4500;
tick();
assert.equal(rows[0].call, "shell in ses_x", "the call another copy saw");
assert.equal(rows[0].cause, "computing");
assert.ok(rows[0].main > 3, `main thread seconds: ${rows[0].main}`);
assert.match(rows[0].open[0], /^shell in ses_x /);

now = 9000;
Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 3500); // the thread waits, as on a lock or the disk
tick();
assert.notEqual(rows[1].cause, "computing");
assert.equal(elsewhere.cause(10, { main: 0, queued: 0, faults: 0, io: 8, memory: 0 }), "disk");

// Saved Code Mode variables are named when they are big enough to be the reason.
const { DatabaseSync } = await import("node:sqlite");
const folder = mkdtempSync(join(tmpdir(), "freeze-"));
const db = new DatabaseSync(join(folder, "opencode.db"));
db.exec("create table codemode_repl_session(session_id text primary key, bytes integer)");
db.exec("insert into codemode_repl_session values ('ses_x', 648000000), ('ses_small', 4000000)");
db.close();
assert.deepEqual(elsewhere.savedState(["ses_x", "ses_small", "ses_none"], join(folder, "opencode.db")), { ses_x: 648 });
assert.equal(elsewhere.cause(15, { main: 14, queued: 0, faults: 0, io: 0, memory: 0 }, { ses_x: 648 }), "saved script data");
assert.equal(elsewhere.cause(15, { main: 14, queued: 0, faults: 0, io: 0, memory: 0 }, { ses_x: 25 }), "computing");
// The side thread measures a forced write while this thread is busy.
const probe = elsewhere.diskProbe(join(folder, "probe"), 50);
await new Promise((resolve) => setTimeout(resolve, 1000)); // the thread starts
const busy = performance.now() + 500;
while (performance.now() < busy);
assert.ok(existsSync(join(folder, "probe")), "the side thread wrote");
assert.ok(probe.take() >= 0 && probe.take() === 0, "taking the figure starts it again");
probe.stop();
assert.equal(elsewhere.cause(10, { main: 0, queued: 0, faults: 0, io: 0, memory: 0, diskMs: 2300 }), "disk");
rmSync(folder, { recursive: true, force: true });
globalThis.__fleetHeartbeat?.();
assert.match(readFileSync(join(store, "freezes.jsonl"), "utf8"), /shell in ses_x/, "the real beat wrote its row too");
rmSync(store, { recursive: true, force: true });
console.log("ok freeze record");
