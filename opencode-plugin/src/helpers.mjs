// Which model a helper runs on, by job.
// owner(2026-12-24): "By job", chosen over "all on Opus" for: Haiku does chores, reading, research, tests and
// screenshots; Sonnet builds from a clear plan; Opus does design, hard bugs and the final review.
// Roles not listed here run on the session's own model. The host's config is applied after this and has the last word.
import { readFileSync } from "node:fs";
import { join } from "node:path";

const PROVIDER = process.env.FLEET_HELPER_PROVIDER || "claude-agent"; // set only by the sealed test
export const HELPER_MODELS = { runner: "haiku", explore: "haiku", general: "sonnet#high" };

const DESCRIPTIONS = {
  general: "Builds from a clear plan on a mid-size model (Sonnet): code, fixes, files, several at once. Give it the files it owns, the plan and the command that proves it. Not for chores or reading (runner, explore), nor for design or hard bugs (the chat itself) or the final look (verifier).",
  explore: "Read-only search and reading on a small fast model (Haiku): find where something is, or go through many files and bring back only the conclusion.",
};

// What a builder may hand down: chores and reading. Its lead does the one cold check of the finished thing.
// owner(2026-12-24): "Keep it", to: builder helpers can't start their own reviewers, only the main session can.
// In two days helpers had started 79 of the 124 reviewers, 7.8 points of the weekly plan.
const HANDS_DOWN_TO = ["runner", "explore"];
const only = (names) => [
  { action: "subagent", resource: "*", effect: "deny" },
  ...names.map((resource) => ({ action: "subagent", resource, effect: "allow" })),
];

const parse = (text) => {
  const [id, variant] = text.split("#");
  return { providerID: PROVIDER, id, ...(variant ? { variant } : {}) };
};

/** agents/runner.md, the same file other apps read: a few header lines, then its instructions. */
export function readAgent(file) {
  const [, header, system] = /^---\n([\s\S]*?)\n---\n([\s\S]*)$/.exec(readFileSync(file, "utf8")) ?? [];
  return { description: /^description: (.*)$/m.exec(header ?? "")?.[1] ?? "", system: (system ?? "").trim() };
}

/**
 * @param {{ get(id: string): any, update(id: string, change: (agent: any) => void): void }} agents
 * @param {{ description: string, system: string }} runner
 * @param {boolean} [there] is PROVIDER set up here? Where it is not, a fixed model only fails: helpers keep the chat's.
 */
export function setHelpers(agents, runner, there = true) {
  agents.update("runner", (agent) => {
    Object.assign(agent, runner, { mode: "subagent" });
    agent.permissions = [...(agents.get("general")?.permissions ?? agent.permissions ?? []), ...only([])];
  });
  agents.update("general", (agent) => {
    agent.permissions = [...(agent.permissions ?? []), ...only(HANDS_DOWN_TO)];
  });
  for (const [id, model] of Object.entries(HELPER_MODELS)) {
    if (!there || !agents.get(id)) continue;
    agents.update(id, (agent) => {
      agent.model ??= parse(model);
      if (DESCRIPTIONS[id]) agent.description = DESCRIPTIONS[id];
    });
  }
}

/**
 * A session that does not run on Claude (its plan is used up, or the owner chose another model) keeps its helpers on
 * its own model: a fixed Claude model would only fail there. A session nobody picked a model for runs on the default.
 * @param {{ session: any, model?: any }} host
 */
export const keepOwnModel = ({ session, model }) => async (call) => {
  const input = call?.input;
  if (call?.tool !== "subagent" || !input || input.model || input.sessionID || !HELPER_MODELS[input.agent]) return;
  const own = (await session.get({ sessionID: call.sessionID }))?.model ?? (await model?.default?.())?.data;
  if (!own?.id || !own.providerID || own.providerID === PROVIDER) return;
  call.input = { ...input, model: `${own.providerID}/${own.id}${own.variant && own.variant !== "default" ? `#${own.variant}` : ""}` };
};

/** @param {any} ctx @param {string} root */
export async function registerHelpers(ctx, root) {
  const runner = readAgent(join(root, "agents", "runner.md"));
  // Providers are listed only after plugins have started, so the roles are built again once PROVIDER shows up.
  // A host that cannot tell keeps the fixed models.
  const tells = Boolean(ctx?.provider?.list && ctx.agent?.reload && ctx.event?.subscribe);
  let there = !tells;
  if (ctx?.agent?.transform) await ctx.agent.transform((agents) => setHelpers(agents, runner, there));
  if (ctx?.tool?.hook) await ctx.tool.hook("execute.before", keepOwnModel(ctx));
  if (!tells) return;
  const look = async () => {
    const { data = [] } = await ctx.provider.list();
    const now = data.some((provider) => provider.id === PROVIDER && provider.activation !== "disabled");
    if (now === there) return;
    there = now;
    await ctx.agent.reload();
  };
  const follow = async () => {
    for await (const _ of ctx.event.subscribe({ types: ["provider.updated"] })) await look();
  };
  void follow().catch(() => {});
  await look();
}