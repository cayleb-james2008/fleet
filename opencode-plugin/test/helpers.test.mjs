// Helper models by job.
import assert from "node:assert/strict";
import test from "node:test";
import { keepOwnModel, readAgent, registerHelpers, setHelpers } from "../src/helpers.mjs";

test("helpers run on the model for their job", async () => {
  const editor = (rows) => {
    const byId = new Map(rows.map((row) => [row.id, row]));
    return { list: () => [...byId.values()], get: (id) => byId.get(id), update: (id, change) => { if (!byId.has(id)) byId.set(id, { id }); change(byId.get(id)); } };
  };

  const agents = editor([
    { id: "general", permissions: [{ action: "*", resource: "*", effect: "allow" }] },
    { id: "explore", model: { providerID: "other", id: "chosen" } },
    { id: "verifier" },
  ]);
  const runner = readAgent(new URL("../../agents/runner.md", import.meta.url).pathname);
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
});

test("a computer without that provider keeps helpers on the chat's model, until it appears", async () => {
  let providers = [{ id: "opencode", activation: "enabled" }];
  let build, roles, announce;
  const rebuild = async () => {
    const byId = new Map(["general", "explore"].map((id) => [id, { id }]));
    build({ get: (id) => byId.get(id), update: (id, change) => { if (!byId.has(id)) byId.set(id, { id }); change(byId.get(id)); } });
    roles = byId;
  };
  const events = (async function* () {
    for (;;) yield await new Promise((resolve) => (announce = resolve));
  })();
  await registerHelpers({
    agent: { transform: async (change) => { build = change; await rebuild(); }, reload: rebuild },
    provider: { list: async () => ({ data: providers }) },
    event: { subscribe: () => events },
  }, new URL("../..", import.meta.url).pathname);
  const models = () => ["general", "explore", "runner"].map((id) => roles.get(id).model?.id);
  assert.deepEqual(models(), [undefined, undefined, undefined]);
  providers = [...providers, { id: "claude-agent", activation: "enabled" }];
  announce({ type: "provider.updated" });
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(models(), ["sonnet", "haiku", "haiku"]);
});
