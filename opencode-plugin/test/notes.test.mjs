import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { registerNotes, typed } from "../src/notes.mjs";

/** A host with two chats: `lead`, typed in by the user, and `worker`, its helper. */
function host() {
  const hooks = {}, pins = [];
  return {
    hooks, pins,
    session: {
      hook: async (name, fn) => void (hooks[name] = fn),
      get: async ({ sessionID }) => ({ parentID: sessionID === "worker" ? "lead" : undefined, location: { directory: "/work" } }),
      instructions: { entry: { put: async (entry) => void pins.push(entry) } },
    },
    tool: { hook: async (name, fn) => void (hooks[`tool ${name}`] = fn) },
  };
}

test("a skill command reads as it was typed", () => {
  assert.equal(typed({ text: "Load the `ship` skill and follow it. Arguments: /fleet the egg game" }), "/ship /fleet the egg game");
  assert.equal(typed({ text: "make it nicer", skills: [{ id: "look" }] }), "/look make it nicer");
  assert.equal(typed({ text: "/look make it nicer", skills: [{ id: "look" }] }), "/look make it nicer");
});

test("a request brings its notes, and its words after a cut", async () => {
  const ctx = host(), asked = [];
  await registerNotes(ctx, "", async (event, payload) => (asked.push([event, payload]), { prompt: "read the note", cut: "their words" }[event]));
  await ctx.hooks.prompt({ sessionID: "lead", prompt: { text: "fix the page" } });
  assert.deepEqual(asked[0], ["prompt", { sessionID: "lead", prompt: "fix the page", helper: false, cwd: "/work", did: [], got: "" }]);
  assert.equal(ctx.pins[0].value, "read the note");
  await ctx.hooks.compaction({ sessionID: "lead" });
  assert.deepEqual(ctx.pins[1], { sessionID: "lead", key: "fleet-words", value: "their words" });
});

test("a follow-up brings what it is about: the last reply and where the agent worked", async () => {
  const ctx = host(), asked = [];
  const said = (text) => ({ content: [{ type: "reasoning", text: "hm" }, ...(text ? [{ type: "text", text }] : []), { type: "tool" }] });
  ctx.session.message = { list: async ({ type }) => ({ data: type === "assistant" ? [said(""), said("The page is done."), said("Working on it.")] : [] }) };
  await registerNotes(ctx, "", async (event, payload) => (asked.push([event, payload]), ""));
  await ctx.hooks.prompt({ sessionID: "lead", prompt: { text: "fix the page" } });
  ctx.hooks["tool execute.before"]({ sessionID: "lead", tool: "edit", input: { path: "/work/shop/a.html" } });
  await ctx.hooks.prompt({ sessionID: "lead", prompt: { text: "no, the other one" } });
  assert.deepEqual(asked[1][1].did, [["edit", '{"path":"/work/shop/a.html"}']]);
  assert.equal(asked[1][1].got, "The page is done.");
});

test("on OpenCode, which lists no messages, the last reply is read from the chat the model gets", async () => {
  const ctx = host(), asked = [];
  const turn = (type, text) => ({ type, content: [{ type: "text", text }] });
  ctx.session.context = async () => [turn("assistant", "Working on it."), turn("assistant", "The page is done."), { type: "user", text: "thanks" }, turn("assistant", ""), { type: "idle" }];
  await registerNotes(ctx, "", async (event, payload) => (asked.push([event, payload]), ""));
  await ctx.hooks.prompt({ sessionID: "lead", prompt: { text: "it is still broken" } });
  assert.equal(asked[0][1].got, "The page is done.");
});

test("a helper gets the notes for its work, but nothing is kept or held", async () => {
  const ctx = host(), asked = [];
  await registerNotes(ctx, "", async (event, payload) => (asked.push([event, payload]), "x"));
  await ctx.hooks.prompt({ sessionID: "worker", prompt: { text: "build the page" } });
  assert.equal(asked[0][1].helper, true);
  await ctx.hooks.compaction({ sessionID: "worker" });
  assert.deepEqual(asked.map(([event]) => event), ["prompt"]);
});

test("a slow or broken hook holds nobody up", async () => {
  const ctx = host();
  let call = 0;
  await registerNotes(ctx, "", () => (call++ ? Promise.reject(new Error("broken")) : new Promise(() => {})));
  const from = Date.now();
  await ctx.hooks.prompt({ sessionID: "lead", prompt: { text: "one" } });
  await ctx.hooks.prompt({ sessionID: "lead", prompt: { text: "two" } });
  assert.ok(Date.now() - from < 2500);
  assert.equal(ctx.pins.length, 0);
});

test("a host without these hooks is left alone", async () => {
  await registerNotes({}, "");
  await registerNotes({ session: { hook: async () => {} } }, "");
});

test("session.get returning undefined does not crash prompt or compaction", async () => {
  const ctx = host(), asked = [];
  ctx.session.get = async () => undefined;
  await registerNotes(ctx, "", async (event, payload) => (asked.push([event, payload]), "note"));
  await ctx.hooks.prompt({ sessionID: "ghost", prompt: { text: "fix it" } });
  await ctx.hooks.compaction({ sessionID: "ghost" });
  assert.equal(asked.length, 2);
  assert.equal(asked[0][1].helper, false);
});

test("package.json export points to a real loadable Fleet plugin", async () => {
  const dir = dirname(dirname(fileURLToPath(import.meta.url)));
  const pkg = JSON.parse(readFileSync(join(dir, "package.json"), "utf8"));
  const target = typeof pkg.exports === "string" ? pkg.exports : pkg.exports?.["."];
  assert.ok(target, "package.json must declare a default export");
  const entry = resolve(dir, target);
  assert.ok(existsSync(entry), `plugin entry does not exist: ${entry}`);
  const prevHome = process.env.HARNESS_HOME;
  const store = mkdtempSync(join(tmpdir(), "fleet-notes-"));
  process.env.HARNESS_HOME = store;
  const mod = (await import(pathToFileURL(entry).href)).default;
  assert.equal(mod?.id, "fleet");
  assert.equal(typeof mod?.setup, "function");
  const ctx = host();
  try {
    await mod.setup(ctx);
    assert.equal(typeof ctx.hooks.prompt, "function");
    assert.equal(typeof ctx.hooks.compaction, "function");
  } finally {
    globalThis.__fleetHeartbeat?.();
    if (prevHome === undefined) delete process.env.HARNESS_HOME;
    else process.env.HARNESS_HOME = prevHome;
    rmSync(store, { recursive: true, force: true });
  }
});