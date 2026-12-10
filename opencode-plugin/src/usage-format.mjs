const SHORT_PROVIDER = {
  "google-ai-plan": "Ultra",
  "opencode-go": "Go",
  "opencode": "Zen",
  "minimax-coding-plan": "MiniMax",
  "claude-agent": "Claude",
  "anthropic": "Anthropic",
  "openai": "OpenAI",
  "openrouter": "OpenRouter",
  "ollama-cloud": "Ollama",
  "qwen4-local": "Local",
  "nvidia": "Nvidia",
  "meta": "Meta",
  "xai": "xAI",
  "bifrost": "Bifrost",
};

export function shortProviderLabel(providerID, providerName) {
  if (providerID && SHORT_PROVIDER[providerID]) return SHORT_PROVIDER[providerID];
  if (providerName) {
    const first = String(providerName).trim().split(/\s+/)[0];
    if (first) return first;
  }
  return providerID || "Plan";
}

export function formatTokens(n) {
  const num = Number(n) || 0;
  if (num >= 1_000_000_000) return `${(num / 1_000_000_000).toFixed(1)}B`;
  if (num >= 1_000_000) return `${(num / 1_000_000).toFixed(1)}M`;
  if (num >= 1_000) return `${Math.round(num / 1_000)}k`;
  return String(Math.round(num));
}

export function formatResetIn(resetsAt, now = Date.now()) {
  const target = Number(resetsAt);
  if (!Number.isFinite(target) || target <= 0) return "";
  const diffMs = target - now;
  if (diffMs <= 0) return "resetting";
  const mins = Math.round(diffMs / 60_000);
  if (mins < 60) return `resets in ${mins}m`;
  const hrs = Math.floor(mins / 60);
  const remMins = mins % 60;
  if (hrs < 24) return remMins > 0 ? `resets in ${hrs}h ${remMins}m` : `resets in ${hrs}h`;
  const days = Math.floor(hrs / 24);
  const remHrs = hrs % 24;
  return remHrs > 0 ? `resets in ${days}d ${remHrs}h` : `resets in ${days}d`;
}

export function formatUsd(amount) {
  const n = Number(amount);
  if (!Number.isFinite(n) || n < 0) return "$0.00";
  return `$${n.toFixed(2)}`;
}

function sumTokens(t) {
  if (!t || typeof t !== "object") return 0;
  const cache = t.cache && typeof t.cache === "object" ? t.cache : {};
  return (Number(t.input) || 0) + (Number(t.output) || 0) + (Number(t.reasoning) || 0) + (Number(cache.read) || 0) + (Number(cache.write) || 0);
}

export function summarizeStatsFor(stats, providerID, modelID) {
  const rows = Array.isArray(stats?.models) ? stats.models : [];
  let provSteps = 0;
  let provTokens = 0;
  let provCost = 0;
  let modelSteps = 0;
  let modelTokens = 0;
  let modelCost = 0;
  for (const r of rows) {
    const m = r?.model;
    if (!m || m.providerID !== providerID) continue;
    const steps = Number(r.steps) || 0;
    const tok = sumTokens(r.tokens);
    const cost = Number(r.cost) || 0;
    provSteps += steps;
    provTokens += tok;
    provCost += cost;
    if (modelID && m.id === modelID) {
      modelSteps += steps;
      modelTokens += tok;
      modelCost += cost;
    }
  }
  return { provSteps, provTokens, provCost, modelSteps, modelTokens, modelCost };
}

function toneForRemainingPct(pctLeft, limited = false) {
  if (limited || pctLeft <= 10) return "danger";
  if (pctLeft <= 25) return "warning";
  return "success";
}

const NON_CONSOLE_PLANS = new Set([
  "google-ai-plan",
  "minimax-coding-plan",
  "claude-agent",
  "qwen4-local",
  "ollama-cloud",
  "bifrost",
]);

function matchingBudgets(limits, providerID, modelID) {
  const budgets = Array.isArray(limits?.budgets) ? limits.budgets : [];
  const out = [];
  for (const b of budgets) {
    if (!b || !Number.isFinite(Number(b.limit)) || !(Number(b.limit) > 0)) continue;
    if (b.coverage === "all" && !NON_CONSOLE_PLANS.has(providerID)) {
      out.push(b);
      continue;
    }
    const models = Array.isArray(b.models) ? b.models : [];
    const vendors = Array.isArray(b.vendors) ? b.vendors : [];
    const hitModel = models.some((m) => m?.providerID === providerID && (!modelID || m?.modelID === modelID));
    const hitVendor = vendors.some((v) => String(v || "").toLowerCase() === String(providerID || "").toLowerCase());
    if (hitModel || hitVendor) out.push(b);
  }
  return out;
}

/**
 * @param {{
 *   model: { providerID: string; modelID?: string; variant?: string } | undefined;
 *   providerName?: string;
 *   limits?: any;
 *   todayStats?: any;
 *   monthStats?: any;
 *   sessionCost?: number;
 *   contextPct?: number | null;
 *   now?: number;
 *   onRefresh?: () => void;
 *   onOpenExternal?: (url: string) => void;
 * }} opts
 */
export function buildPlanUsageView({
  model,
  providerName = "",
  limits = null,
  todayStats = null,
  monthStats = null,
  sessionCost = 0,
  contextPct = null,
  now = Date.now(),
  onRefresh = undefined,
  onOpenExternal = undefined,
}) {
  if (!model || !model.providerID) return undefined;
  const providerID = model.providerID;
  const modelID = model.modelID || "";
  const short = shortProviderLabel(providerID, providerName);
  const fullProvider = providerName || providerID;
  const today = summarizeStatsFor(todayStats, providerID, modelID);
  const month = summarizeStatsFor(monthStats, providerID, modelID);

  const rows = [];
  let label = `${short} · ${today.provSteps} steps today`;
  let tone = undefined;

  const go = limits?.go;
  const goWindows = go
    ? [
        { id: "go-rolling", name: "Go 5h rolling", w: go.rolling },
        { id: "go-weekly", name: "Go weekly", w: go.weekly },
        { id: "go-monthly", name: "Go monthly", w: go.monthly },
      ].filter((x) => x.w && Number.isFinite(x.w.percent))
    : [];

  if (providerID === "opencode-go" && goWindows.length > 0) {
    const withLeft = goWindows.map((x) => {
      const left = Math.max(0, Math.min(100, Math.round(100 - x.w.percent)));
      return { ...x, left, limited: Boolean(x.w.limited) };
    });
    const tightest = withLeft.reduce((a, b) => (b.limited && !a.limited ? b : b.left < a.left ? b : a));
    label = tightest.limited ? `${short} · Limit reached` : `${short} · ${tightest.left}% left`;
    tone = toneForRemainingPct(tightest.left, tightest.limited);
    for (const item of withLeft) {
      const reset = formatResetIn(item.w.resetsAt, now);
      rows.push({
        id: item.id,
        label: item.name,
        icon: "clock",
        tone: toneForRemainingPct(item.left, item.limited),
        detail: `${item.limited ? "Limited" : `${item.left}% left`}${reset ? ` · ${reset}` : ""}`,
      });
    }
  } else {
    const matched = matchingBudgets(limits, providerID, modelID);
    if (matched.length > 0) {
      const scored = matched.map((b) => {
        const limit = Number(b.limit) || 0;
        const spent = Number(b.spent) || 0;
        const rem = Math.max(0, limit - spent);
        const leftPct = limit > 0 ? Math.max(0, Math.min(100, Math.round((rem / limit) * 100))) : 100;
        return { b, limit, spent, rem, leftPct };
      });
      const tightest = scored.reduce((a, b) => (b.leftPct < a.leftPct ? b : a));
      label = `${short} · ${formatUsd(tightest.rem)} left`;
      tone = toneForRemainingPct(tightest.leftPct, tightest.rem <= 0);
      for (const s of scored) {
        const reset = formatResetIn(s.b.resetsAt, now);
        rows.push({
          id: `budget-${s.b.id}`,
          label: s.b.shared ? "Workspace budget" : "Console budget",
          icon: "credit-card",
          tone: toneForRemainingPct(s.leftPct, s.rem <= 0),
          detail: `${formatUsd(s.rem)} / ${formatUsd(s.limit)} (${s.leftPct}% left)${reset ? ` · ${reset}` : ""}`,
        });
      }
    } else if (providerID === "qwen4-local") {
      label = `${short} · Unlimited`;
      tone = "success";
      rows.push({
        id: "quota-status",
        label: "Local model",
        icon: "circle-check",
        tone: "success",
        detail: "Runs locally on this PC (no remote quota)",
      });
    } else if (providerID === "google-ai-plan") {
      label =
        today.provSteps > 0
          ? `${short} · ${today.provSteps} steps · ${formatTokens(today.provTokens)} today`
          : month.provSteps > 0
            ? `${short} · ${formatTokens(month.provTokens)} (30d)`
            : `${short} · Ready`;
      rows.push({
        id: "quota-status",
        label: "Remaining quota",
        icon: "info",
        detail: "No live quota meter from Google yet",
        ...(onOpenExternal ? { run: () => onOpenExternal("https://aistudio.google.com/docs/google-ai-plan-in-other-apps") } : {}),
      });
      rows.push({
        id: "ultra-scope",
        label: "Quota pool",
        icon: "shield",
        detail: "Separate monthly allowance (Antigravity unaffected)",
      });
    } else {
      label =
        today.provSteps > 0
          ? `${short} · ${today.provSteps} steps · ${formatTokens(today.provTokens)} today`
          : month.provSteps > 0
            ? `${short} · ${formatTokens(month.provTokens)} (30d)`
            : `${short} · Ready`;
      rows.push({
        id: "quota-status",
        label: "Plan meter",
        icon: "info",
        detail: "Provider exposes no remaining-quota API",
      });
    }
  }

  rows.push({
    id: "today-usage",
    label: `Today (${short})`,
    icon: "models",
    detail: `${today.provSteps} steps · ${formatTokens(today.provTokens)} tok${today.provCost > 0 ? ` · ${formatUsd(today.provCost)}` : ""}`,
  });
  rows.push({
    id: "month-usage",
    label: `30 days (${short})`,
    icon: "models",
    detail: `${month.provSteps} steps · ${formatTokens(month.provTokens)} tok${month.provCost > 0 ? ` · ${formatUsd(month.provCost)}` : ""}`,
  });
  if (modelID && month.modelSteps > 0) {
    rows.push({
      id: "model-usage",
      label: `Model (${modelID})`,
      icon: "bolt",
      detail: `${month.modelSteps} steps · ${formatTokens(month.modelTokens)} tok (30d)`,
    });
  }
  if (typeof contextPct === "number" || sessionCost > 0) {
    const parts = [];
    if (typeof contextPct === "number") parts.push(`${contextPct}% context`);
    if (sessionCost > 0) parts.push(`${formatUsd(sessionCost)} session`);
    rows.push({
      id: "session-usage",
      label: "This session",
      icon: "status",
      detail: parts.join(" · "),
    });
  }
  if (providerID !== "opencode-go" && goWindows.length > 0) {
    const wLeft = Number.isFinite(go?.weekly?.percent) ? Math.max(0, Math.min(100, Math.round(100 - go.weekly.percent))) : null;
    const mLeft = Number.isFinite(go?.monthly?.percent) ? Math.max(0, Math.min(100, Math.round(100 - go.monthly.percent))) : null;
    const parts = [];
    if (wLeft !== null) parts.push(`${wLeft}% wk`);
    if (mLeft !== null) parts.push(`${mLeft}% mo`);
    if (parts.length > 0) {
      rows.push({
        id: "go-summary",
        label: "OpenCode Go left",
        icon: "clock",
        detail: parts.join(" · "),
      });
    }
  }
  if (limits?.workspace?.usageURL && onOpenExternal) {
    rows.push({
      id: "open-console",
      label: "Open OpenCode Console",
      icon: "square-arrow-top-right",
      detail: limits.workspace.name || "Usage",
      run: () => onOpenExternal(limits.workspace.usageURL),
    });
  }
  if (onRefresh) {
    rows.push({
      id: "refresh-usage",
      label: "Refresh usage",
      icon: "refresh",
      run: onRefresh,
    });
  }

  return {
    icon: "speed-test",
    label,
    ...(tone ? { tone } : {}),
    title: `${fullProvider}${modelID ? ` · ${modelID}` : ""}`,
    rows,
  };
}