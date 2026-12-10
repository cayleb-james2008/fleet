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
