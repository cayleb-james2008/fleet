import assert from "node:assert/strict";
import { contextNote, registerContextHooks, registerNotes, skillsNote, typedSkillNotes, typedSkills } from "../opencode-plugin/src/context-hooks.mjs";

/** A session whose instructions land in `entries`; "worker" has a parent. */
const fake = (entries = []) => ({
  entries,
  get: async ({ sessionID }) => (sessionID === "worker" ? { parentID: "s" } : {}),
  hook: async function (_name, handler) { this.prompt = handler; },
  instructions: { entry: { put: async (entry) => { entries.push(entry); } } },
});

// A host without session instructions gets the text in the request
const hooks = new Map();
await registerContextHooks({ hook: async (name, handler) => hooks.set(name, handler) }, async () => "game preset");
for (const name of ["context", "compaction"]) {
  const event = { system: [] };
  await hooks.get(name)(event);
  assert.deepEqual(event.system, [{ type: "text", text: "game preset" }]);
}

// Every note is in place when the prompt goes on; one that fails or hangs costs neither the others nor the prompt
const all = fake();
await registerNotes(all, [
  contextNote(all, async () => "vault context"),
  () => { throw new Error("broken"); },
  async () => { throw new Error("down"); },
  () => new Promise(() => {}),
], 30);
const started = Date.now();
await all.prompt({ sessionID: "first" });
assert.ok(Date.now() - started < 1000);
assert.deepEqual(all.entries, [{ sessionID: "first", key: "fleet-session-context", value: "vault context" }]);
await all.prompt({ sessionID: "first" });
assert.equal(all.entries.length, 1, "unchanged text is not pinned again");

// A session that moves to another project and back holds the right sheet each time
const here = fake();
const [a, b] = ["sheet A", "sheet B"].map((text) => contextNote(here, async () => text));
for (const note of [a, b, a, a]) await note({ sessionID: "mover" });
assert.deepEqual(here.entries.map((entry) => entry.value), ["sheet A", "sheet B", "sheet A"]);

const skilled = fake();
const note = skillsNote(skilled, async (prompt) => (prompt === "fix it" ? "read debugging" : ""));
for (const text of ["fix it", "continue", "fix it", ""]) await note({ sessionID: "s", prompt: { text } });
assert.deepEqual(skilled.entries, [{ sessionID: "s", key: "fleet-skills", value: "read debugging" }], "one note per kind of work");
console.log("OpenCode sessions hold the vault context and the fitting skills from their first request");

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

const typing = fake();
const typed = typedSkillNotes(typing, async () => [{ id: "fleet" }]);
await typed({ sessionID: "s", prompt: { text: "/fleet /not-installed go" } });
await typed({ sessionID: "worker", prompt: { text: "/fleet do the slice" } });
assert.deepEqual(typing.entries.map((entry) => [entry.sessionID, entry.key]), [["s", "fleet-typed-fleet"]]);
assert.match(typing.entries[0].value, /^The owner typed \/fleet in this session\./);
console.log("OpenCode pins the skills the owner typed, and only those");