import assert from "node:assert/strict";
import { pinSessionContext, registerContextHooks, registerSessionContext, registerTypedSkills, typedSkills } from "../opencode-plugin/src/context-hooks.mjs";

const hooks = new Map();
await registerContextHooks({ hook: async (name, handler) => hooks.set(name, handler) }, () => "game preset");
for (const name of ["context", "compaction"]) {
  const event = { system: [] };
  hooks.get(name)(event);
  assert.deepEqual(event.system, [{ type: "text", text: "game preset" }]);
}
console.log("OpenCode context and compaction receive the project preset");

const routed = new Map();
await registerContextHooks({ hook: async (name, handler) => routed.set(name, handler) }, () => "", (prompts, id) => `${id}:${prompts.join("|")}`);
const turn = { sessionID: "s", system: [], messages: [{ role: "user", content: [{ type: "text", text: "fix it" }] }, { role: "assistant", content: [] }] };
routed.get("context")(turn);
assert.deepEqual(turn.system, [{ type: "text", text: "s:fix it" }]);
console.log("OpenCode context routes skills from the user's own messages");

const command = (name, rest) => ({ text: `Load the \`${name}\` skill and follow it. Arguments: ${rest}` });
for (const [prompt, expected] of [
  [command("the-iter-above-all", "/fleet\n\nGet the account to 2% a day"), ["the-iter-above-all", "fleet"]],
  [command("the-iter-above-all", "Kairos. Dry run"), ["the-iter-above-all"]],
  [command("fleet", ""), ["fleet"]],
  [{ text: "/fleet /pstack fix it" }, ["fleet", "pstack"]],
  [{ text: "/fleet, build it" }, ["fleet"]],
  [{ text: "fix it", skills: [{ id: "tdd" }] }, ["tdd"]],
  [{ text: 'the trace says it noted "/fleet" and then skipped it. /fleet is mine' }, []],
  [{ text: "/etc/hosts is the file" }, []],
  [{ text: "You are a subagent spawned by another session.\n/fleet do the slice" }, []],
  [{}, []],
]) assert.deepEqual(typedSkills(prompt), expected, JSON.stringify(prompt));

const settle = () => new Promise((resolve) => setImmediate(resolve));
const pinned = [];
let onPrompt;
const session = {
  get: async ({ sessionID }) => (sessionID === "worker" ? { parentID: "s" } : {}),
  hook: async (_name, handler) => { onPrompt = handler; },
  instructions: { entry: { put: async (entry) => { pinned.push(entry); } } },
};
await registerTypedSkills(session, async () => [{ id: "fleet" }]);
assert.equal(onPrompt({ sessionID: "s", prompt: { text: "/fleet /not-installed go" } }), undefined);
onPrompt({ sessionID: "worker", prompt: { text: "/fleet do the slice" } });
await settle();
assert.deepEqual(pinned.map((entry) => [entry.sessionID, entry.key]), [["s", "fleet-typed-fleet"]]);
assert.match(pinned[0].value, /^The owner typed \/fleet in this session\./);
session.instructions.entry.put = async () => { throw new Error("down"); };
assert.equal(onPrompt({ sessionID: "s", prompt: { text: "/fleet go" } }), undefined);
await settle();
console.log("OpenCode pins the skills the owner typed, and only those");

const ctxPinned = [];
const pinnedMap = new Map();
let onCtxPrompt;
const ctxSession = {
  hook: async (name, handler) => { if (name === "prompt") onCtxPrompt = handler; },
  instructions: { entry: { put: async (entry) => { ctxPinned.push(entry); } } },
};
await registerSessionContext(ctxSession, () => "vault context", pinnedMap);
onCtxPrompt({ sessionID: "root" });
onCtxPrompt({ sessionID: "child" });
await settle();
assert.deepEqual(ctxPinned.map((e) => [e.sessionID, e.key, e.value]), [
  ["root", "fleet-session-context", "vault context"],
  ["child", "fleet-session-context", "vault context"],
]);
assert.equal(await pinSessionContext(ctxSession, "root", () => "vault context", pinnedMap), true);
assert.equal(ctxPinned.length, 2, "unchanged context should not be re-pinned");

const dedupHooks = new Map();
await registerContextHooks({ hook: async (name, handler) => dedupHooks.set(name, handler) }, () => "vault context", (p, id) => `${id}:${p.join("|")}`, pinnedMap);
const pinnedTurn = { sessionID: "root", system: [], messages: [{ role: "user", content: "go" }] };
dedupHooks.get("context")(pinnedTurn);
assert.deepEqual(pinnedTurn.system, [{ type: "text", text: "root:go" }]);
const unpinnedTurn = { sessionID: "fallback", system: [], messages: [{ role: "user", content: "go" }] };
dedupHooks.get("context")(unpinnedTurn);
assert.deepEqual(unpinnedTurn.system, [{ type: "text", text: "vault context" }, { type: "text", text: "fallback:go" }]);

ctxSession.instructions.entry.put = async () => { throw new Error("down"); };
assert.equal(onCtxPrompt({ sessionID: "failing" }), undefined);
await settle();
assert.equal(pinnedMap.has("failing"), false);
console.log("OpenCode pins session context for root and child sessions without duplicating");
