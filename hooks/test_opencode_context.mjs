import assert from "node:assert/strict";
import { registerContextHooks } from "../opencode-plugin/src/context-hooks.mjs";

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
