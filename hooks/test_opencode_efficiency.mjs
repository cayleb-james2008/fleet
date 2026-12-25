import assert from "node:assert/strict";
import { efficiencyLine, lastLine } from "../opencode-plugin/src/efficiency-line.mjs";
import { beat } from "../opencode-plugin/src/heartbeat.mjs";
import { keepOwnModel, readAgent, setHelpers } from "../opencode-plugin/src/helpers.mjs";
import { sessionContext } from "../opencode-plugin/src/hook-runner.mjs";
import { brief, budgetSkills } from "../opencode-plugin/src/skill-budget.mjs";
import { isWrapUp, wrapUp } from "../opencode-plugin/src/wrap-up.mjs";

const editor = (rows) => {
  const byId = new Map(rows.map((row) => [row.id, row]));
  return { list: () => [...byId.values()], get: (id) => byId.get(id), update: (id, change) => { if (!byId.has(id)) byId.set(id, { id }); change(byId.get(id)); } };
};

// Helper models by job
const agents = editor([
  { id: "general", permissions: [{ action: "*", resource: "*", effect: "allow" }] },
  { id: "explore", model: { providerID: "other", id: "chosen" } },
  { id: "verifier" },
]);
const runner = readAgent(new URL("../agents/runner.md", import.meta.url).pathname);
assert.match(runner.description, /^Chores on a small fast model/);
assert.match(runner.system, /^# Runner/);
setHelpers(agents, runner);
assert.deepEqual([agents.get("runner").model.id, agents.get("runner").mode, agents.get("runner").permissions.at(-1).effect], ["haiku", "subagent", "deny"], "a runner starts no helpers");
assert.deepEqual(agents.get("general").model, { providerID: "claude-agent", id: "sonnet", variant: "high" });
assert.deepEqual(agents.get("explore").model, { providerID: "other", id: "chosen" }, "the host's own choice wins");
assert.equal(agents.get("verifier").model, undefined, "reviewers run on the session's model");
const last = (action) => (id) => agents.get("general").permissions.filter((rule) => rule.action === action || rule.action === "*").filter((rule) => ["*", id].includes(rule.resource)).at(-1).effect;
assert.deepEqual(["runner", "explore", "verifier", "general"].map(last("subagent")), ["allow", "allow", "deny", "deny"]);
assert.equal(last("shell")("ls"), "allow");

const route = async (model, input, tool = "subagent") => {
  const call = { tool, sessionID: "s", input };
  await keepOwnModel({ session: { get: async () => ({ model }) }, model: { default: async () => ({ data: { providerID: "local", id: "usual" } }) } })(call);
  return call.input.model;
};
assert.equal(await route({ providerID: "opencode-go", id: "kimi", variant: "high" }, { agent: "general" }), "opencode-go/kimi#high");
assert.equal(await route({ providerID: "opencode-go", id: "kimi", variant: "default" }, { agent: "runner" }), "opencode-go/kimi");
assert.equal(await route(undefined, { agent: "runner" }), "local/usual", "no model picked: the default one");
assert.equal(await route({ providerID: "claude-agent", id: "opus" }, { agent: "general" }), undefined);
assert.equal(await route({ providerID: "opencode-go", id: "kimi" }, { agent: "general", model: "x/y" }), "x/y", "a named model is kept");
assert.equal(await route({ providerID: "opencode-go", id: "kimi" }, { agent: "verifier" }), undefined, "it inherits already");
assert.equal(await route({ providerID: "opencode-go", id: "kimi" }, { agent: "general", sessionID: "old" }), undefined, "a running helper keeps its model");

// "Wrap up": short messages that end the work, typos and all, and longer ones that only mention the words
for (const text of [
  "wrap up soon", "Continue + Wrap Up", "okay wrap up soon please", "no, just wrap up if the tool can do it now",
  "can you jsut finish up, i mean it has been live for hours now", "alrright please just wrap up the charts are great",
  "okay please just wrap up already.", "wrap this up now",
]) assert.ok(isWrapUp(text), text);
for (const text of ["dont wrap up yet, add the shop", "do not finish up before the test ran", "add a wrapper around the upload", "finish the upgrade", `wrap up ${"x".repeat(400)}`]) assert.ok(!isWrapUp(text), text);

const pins = new Map();
const calls = [];
const heard = wrapUp({
  get: async ({ sessionID }) => ({ parentID: sessionID === "worker" ? "root" : undefined }),
  instructions: { entry: { put: async ({ sessionID, value }) => { calls.push("put"); pins.set(sessionID, value); }, remove: async ({ sessionID }) => { calls.push("remove"); pins.delete(sessionID); } } },
}, () => new Date(2026, 11, 24, 13, 29));
const say = (sessionID, text, metadata) => heard({ sessionID, prompt: { text }, metadata });
await say("root", "okay please just wrap up");
assert.match(pins.get("root"), /Thu, Dec 24, 1:29 PM: "okay please just wrap up"\. That is an order to end/);
await say("root", "continue");
await say("root", "From another session: Haiku is cheaper.", { sessionOrigin: { sessionID: "other" } });
assert.ok(pins.has("root"), "a nudge or another session's note does not reopen the work");
await say("root", "now add a christmas shop");
assert.ok(!pins.has("root"), "new work ends the order");
const before = calls.length;
await say("root", "and make it red");
assert.equal(calls.length, before, "nothing to do for ordinary prompts");
await say("worker", "wrap up");
assert.ok(!pins.has("worker"), "a worker's prompts come from an agent");

// The last day's biggest loss goes to the lead, once, and is refreshed when it is old
const told = [];
let updates = 0;
const tell = efficiencyLine({
  get: async ({ sessionID }) => ({ parentID: sessionID === "worker" ? "root" : undefined }),
  instructions: { entry: { put: async ({ sessionID, key, value }) => told.push([sessionID, key, value]) } },
}, () => ({ line: "biggest loss", age: 7 * 3600_000 }), () => updates++);
for (const sessionID of ["root", "root", "worker", "second"]) await tell({ sessionID });
assert.deepEqual(told, [["root", "fleet-efficiency", "biggest loss"], ["second", "fleet-efficiency", "biggest loss"]]);
assert.equal(updates, 1);
assert.deepEqual(lastLine("/nonexistent"), { line: "", age: Infinity });

// A server that stood still is noted once, with how long; an ordinary beat is not
let clock = 0;
const freezes = [];
const tick = beat((row) => freezes.push(row), () => clock, () => 1_800_000_000_000);
for (const pause of [1000, 1200, 78_000, 1000]) { clock += pause; tick(); }
assert.deepEqual(freezes, [{ at: 1_800_000_000, seconds: 77, call: "" }]);

// Skill list budget
const long = "Build things that work. ".repeat(3) + "Use when the user asks for a build or says \"make it\", in any repo, for apps, games and sites. " + "More detail. ".repeat(40);
assert.ok(brief(long).length <= 220 && brief(long).includes("Use when"), brief(long));
assert.equal(brief("Short one."), "Short one.");
assert.ok(brief(`${"word ".repeat(100)}end.`).endsWith("…"));
const skills = editor([{ id: "omarchy", description: long }, { id: "omarchy-make-app", description: long }, { id: "browser", description: "Browse." }, { id: "hidden" }]);
budgetSkills(skills);
assert.match(skills.get("omarchy").description, /Also: omarchy-make-app\.$/);
assert.equal(skills.get("omarchy-make-app").autoinvoke, false);
assert.equal(skills.get("browser").autoinvoke, undefined);
assert.equal(skills.get("hidden").description, undefined);
const once = skills.get("omarchy").description;
budgetSkills(skills);
assert.equal(skills.get("omarchy").description, once, "a second pass changes nothing");
skills.update("omarchy", (skill) => { skill.description = long; });
budgetSkills(skills);
assert.equal(skills.get("omarchy").description, once, "read again from a second folder, it still names its family");

// One vault read serves everyone who asks at once; a failed one is asked again
let runs = 0;
const get = sessionContext("/x", 1000, async () => ({ context: ++runs === 1 ? "" : `run ${runs}` }));
assert.equal(await get(), "");
assert.deepEqual(await Promise.all([get(), get(), get()]), ["run 2", "run 2", "run 2"]);
console.log("Helpers run on the model for their job; a typed wrap-up holds; the skill list stays inside its budget");