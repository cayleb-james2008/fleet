import assert from "node:assert/strict";
import test from "node:test";

const mod = await import("../opencode-plugin/src/usage-format.mjs");

test("opencode-go shows lowest remaining window percent, tone, and reset countdown", () => {
  const now = 1_796_906_000_000;
  const view = mod.buildPlanUsageView({
    model: { providerID: "opencode-go", modelID: "hy4-flash" },
    providerName: "OpenCode Go",
    limits: {
      workspace: { id: "wrk_1", usageURL: "https://opencode.ai/console/wrk_1/activity/overview" },
      go: {
        rolling: { percent: 0, limited: false, resetsAt: now + 3_600_000 },
        weekly: { percent: 38, limited: false, resetsAt: now + 3 * 86_400_000 },
        monthly: { percent: 82, limited: false, resetsAt: now + 10 * 86_400_000 },
      },
      budgets: [],
    },
    todayStats: { models: [{ model: { providerID: "opencode-go", modelID: "hy4-flash" }, steps: 12, tokens: { input: 1000, output: 500, reasoning: 0, cache: { read: 2000, write: 0 } }, cost: 0 }] },
    monthStats: { models: [{ model: { providerID: "opencode-go", modelID: "hy4-flash" }, steps: 100, tokens: { input: 10000, output: 5000, reasoning: 0, cache: { read: 20000, write: 0 } }, cost: 0 }] },
    now,
  });

  assert.equal(view.label, "Go · 18% left");
  assert.equal(view.tone, "warning");
  const weeklyRow = view.rows.find((r) => r.id === "go-weekly");
  assert.ok(weeklyRow);
  assert.match(weeklyRow.detail, /62% left/);
  const monthlyRow = view.rows.find((r) => r.id === "go-monthly");
  assert.match(monthlyRow.detail, /18% left/);
});

test("google-ai-plan does not fabricate remaining % and reports local usage + pilot meter note", () => {
  const view = mod.buildPlanUsageView({
    model: { providerID: "google-ai-plan", modelID: "gemini-4-hydrogen" },
    providerName: "Google AI Ultra plan",
    limits: {
      workspace: { id: "wrk_1", usageURL: "https://opencode.ai/console/wrk_1/activity/overview" },
      go: {
        rolling: { percent: 0, limited: false, resetsAt: 1_796_915_212_000 },
        weekly: { percent: 38, limited: false, resetsAt: 1_797_206_400_000 },
        monthly: { percent: 26, limited: false, resetsAt: 1_799_096_427_000 },
      },
      budgets: [],
    },
    todayStats: {
      models: [
        { model: { providerID: "google-ai-plan", modelID: "gemini-4-hydrogen" }, steps: 14, tokens: { input: 250_000, output: 12_000, reasoning: 5_000, cache: { read: 1_200_000, write: 0 } }, cost: 0 },
      ],
    },
    monthStats: {
      models: [
        { model: { providerID: "google-ai-plan", modelID: "gemini-4-hydrogen" }, steps: 67, tokens: { input: 678_971, output: 37_896, reasoning: 49_596, cache: { read: 23_726_438, write: 0 } }, cost: 0 },
      ],
    },
    now: 1_796_906_000_000,
  });

  assert.equal(view.label, "Ultra · 14 steps · 1.5M today");
  assert.ok(!/%\s*left/.test(view.label), "must never fabricate % left for google-ai-plan");
  assert.ok(view.rows.some((r) => r.id === "quota-status" && /No live quota meter from Google/i.test(r.detail)));
  assert.ok(view.rows.some((r) => r.id === "ultra-scope" && /Antigravity/i.test(r.detail)));
  assert.ok(view.rows.some((r) => r.id === "go-summary" && /62%/.test(r.detail)));
});

test("matching Console budget shows dollar remaining and danger tone when <=10% left", () => {
  const view = mod.buildPlanUsageView({
    model: { providerID: "anthropic", modelID: "claude-sonnet-5-5" },
    providerName: "Anthropic",
    limits: {
      workspace: { id: "wrk_1", usageURL: "https://opencode.ai/console/wrk_1/activity/overview" },
      budgets: [
        {
          id: "b1",
          limit: 100,
          spent: 95,
          scope: "each",
          per: "set",
          coverage: "all",
          models: [],
          vendors: [],
          picked: false,
          shared: false,
          resetsAt: 1_799_096_427_000,
        },
      ],
    },
    now: 1_796_906_000_000,
  });

  assert.equal(view.label, "Anthropic · $5.00 left");
  assert.equal(view.tone, "danger");
});

test("NaN percent never leaks into label and Console coverage=all budget never masks google-ai-plan", () => {
  const nanGo = mod.buildPlanUsageView({
    model: { providerID: "opencode-go", modelID: "hy4-flash" },
    providerName: "OpenCode Go",
    limits: { go: { rolling: { percent: Number.NaN, limited: false, resetsAt: 0 } } },
  });
  assert.ok(!/NaN/.test(nanGo.label));
  assert.ok(!nanGo.rows.some((r) => /NaN/.test(r.detail || "")));

  const ultraWithBudget = mod.buildPlanUsageView({
    model: { providerID: "google-ai-plan", modelID: "gemini-4-hydrogen" },
    providerName: "Google AI Ultra plan",
    limits: {
      workspace: { id: "wrk_1", usageURL: "https://opencode.ai/console/wrk_1" },
      go: { weekly: { percent: Number.NaN, limited: false, resetsAt: 0 } },
      budgets: [{ id: "b1", limit: 100, spent: 20, coverage: "all", models: [], vendors: [], resetsAt: 0 }],
    },
  });
  assert.ok(!ultraWithBudget.label.includes("$80.00"), "Console budget must not masquerade as Google AI Ultra quota");
  assert.ok(!ultraWithBudget.rows.some((r) => /NaN/.test(r.detail || "")));
});