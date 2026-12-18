import { isTriageItemAcked, parseScreenshotLines, sendConfirmedNudge } from "@/sidecar";
import type { BoardMessage, SwarmMember, SwarmSnapshot } from "@/types";

const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto", style: "short" });

export function maskHome(input: unknown): string {
  const s = typeof input === "string" ? input : input == null ? "" : String(input);
  return s.replace(/(?:\/home\/[a-zA-Z0-9._-]+|\/Users\/[a-zA-Z0-9._-]+)/g, "~");
}

export function formatRelativeTime(tsMs: number | string | null | undefined): string {
  if (!tsMs) return "";
  const ms = typeof tsMs === "number" ? tsMs : Date.parse(String(tsMs));
  if (!Number.isFinite(ms) || ms <= 0) return "";
  const diffSec = Math.round((ms - Date.now()) / 1000);
  const abs = Math.abs(diffSec);
  if (abs < 45) return "just now";
  if (abs < 3600) return rtf.format(Math.round(diffSec / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(diffSec / 3600), "hour");
  return rtf.format(Math.round(diffSec / 86400), "day");
}

declare global {
  interface Window {
    __ANTIGRAVITY_SIDECAR_CONFIG__?: { token?: string | null };
  }
}

export function frameUrl(swarmId: string, filePath: string, version?: number | string, retry?: number): string {
  const q = new URLSearchParams();
  if (swarmId) q.set("conversationId", swarmId);
  q.set("path", filePath);
  if (version !== undefined && version !== null && version !== "" && Number(version) !== 0) {
    q.set("v", String(version));
  }
  if (retry && retry > 0) {
    q.set("retry", String(retry));
  }
  if (typeof window !== "undefined") {
    const tok =
      window.__ANTIGRAVITY_SIDECAR_CONFIG__?.token ||
      new URLSearchParams(window.location.search).get("token") ||
      "";
    if (tok) q.set("token", tok);
  }
  return `/api/frame?${q.toString()}`;
}

const TOOL_PHRASES: Array<[RegExp, string]> = [
  [/run_command|bash|exec|terminal|test|npm|cargo|pytest/i, "Running checks"],
  [/edit_file|replace_file|multi_replace|write_file|patch/i, "Updating files"],
  [/read_file|view_file|read_resource/i, "Reviewing project files"],
  [/grep|rg|find_by_name|list_dir|search_files/i, "Scanning project structure"],
  [/browser|playwright|screenshot|click|navigate/i, "Testing live interface"],
  [/invoke_subagent|send_message|swarm/i, "Coordinating teammates"],
  [/search_web|fetch|research/i, "Checking latest references"],
];

export function humanizeActivity(member: SwarmMember): string {
  if (member.killed) return "Finished";
  if (member.status === "waiting") {
    if (member.failure) {
      return member.failure.kind === "quota" ? "Paused on rate limit" : "Needs guidance";
    }
    if (member.replied && member.replyAsk) {
      return maskHome(member.replyAsk);
    }
    return "Standing by";
  }

  const raw = maskHome(member.activityPeek?.label || member.activity || member.thinkingHeading || "");
  const cleaned = raw.replace(/^(?:tool|thinking|running)\s*[:·-]\s*/i, "").trim();
  const truncate = (s: string) => (s.length > 72 ? `${s.slice(0, 69)}...` : s);

  // Specific activity beats generic phrases: poller summaries already start
  // with a plain verb (Run/Read/Write/Edit/Delegate/Load/Ask/Search/Fetch),
  // so show what the agent is actually doing instead of relabeling every
  // execute call as "Running checks".
  if (/^(Run|Read|Write|Edit|Delete|Delegate to|Load skill|Ask question|Search|Fetch|Update todo list)\b/.test(cleaned)) {
    return truncate(cleaned);
  }
  if (cleaned && cleaned.length >= 4 && !/^[a-z0-9_./-]+$/i.test(cleaned)) {
    return truncate(cleaned);
  }

  const tool = member.activityPeek?.tool || "";
  const combined = `${tool} ${raw}`.trim();
  for (const [re, phrase] of TOOL_PHRASES) {
    if (re.test(combined)) {
      return phrase;
    }
  }
  return "Working on task";
}

export interface SimpleTaskItem {
  id: string;
  title: string;
  owner: string;
  status: "done" | "running" | "blocked" | "pending";
}

function normalizeStatus(raw: unknown): SimpleTaskItem["status"] {
  const s = String(raw || "").toLowerCase().trim();
  if (s === "done" || s === "verified" || s === "completed" || s === "complete") return "done";
  if (s === "running" || s === "in_progress" || s === "active" || s === "working") return "running";
  if (s === "blocked" || s === "failed" || s === "error") return "blocked";
  return "pending";
}

export function humanizeTaskStatus(status: SimpleTaskItem["status"]): string {
  switch (status) {
    case "done":
      return "Done";
    case "running":
      return "In progress";
    case "blocked":
      return "Needs input";
    default:
      return "Up next";
  }
}

const STATUS_KEYWORD_RE =
  /^(?:done|verified|completed|complete|running|in_progress|active|working|blocked|failed|error|pending|queued|todo)$/i;

export function extractTaskItems(snap: SwarmSnapshot | null | undefined): SimpleTaskItem[] {
  const plan = snap?.plan;
  if (plan) {
    if (Array.isArray(plan.workstreams) && plan.workstreams.length > 0) {
      return plan.workstreams.map((ws, idx) => ({
        id: ws.id || `task-${idx}`,
        title: maskHome(ws.title || `Step ${idx + 1}`),
        owner: ws.owner || "",
        status: normalizeStatus(ws.status),
      }));
    }

    if (plan.tasks && typeof plan.tasks === "object") {
      const entries = Object.entries(plan.tasks);
      if (entries.length > 0) {
        const doneOrVerifiedAgents = new Set<string>();
        for (const msg of snap?.messages || []) {
          if (!msg || msg.control || String(msg.kind || "").toLowerCase() === "brief") continue;
          const clean = String(msg.text || "")
            .replace(/```[\s\S]*?```/g, " ")
            .replace(/`+[^`\n]*`+/g, " ");
          if (/\[stall\]/i.test(clean)) continue;
          if (/\[(?:done|verified|scale-verified)\]/i.test(clean) && msg.agent) {
            doneOrVerifiedAgents.add(msg.agent);
          }
        }
        const memberByName = new Map((snap?.members || []).map((m) => [m.name, m]));
        return entries.map(([key, val], idx) => {
          const valStr = typeof val === "string" ? val.trim() : "";
          if (STATUS_KEYWORD_RE.test(valStr)) {
            return {
              id: `plan-task-${idx}`,
              title: maskHome(key),
              owner: "",
              status: normalizeStatus(val),
            };
          }
          const member = memberByName.get(key);
          let status: SimpleTaskItem["status"] = "pending";
          if (member?.failure && !member?.killed) {
            status = "blocked";
          } else if (!member?.killed && member?.status === "working") {
            status = "running";
          } else if (
            member?.killed ||
            doneOrVerifiedAgents.has(key) ||
            (member?.status === "waiting" && (member?.posts || 0) > 0)
          ) {
            status = "done";
          }
          return {
            id: `plan-task-${idx}`,
            title: maskHome(valStr || key),
            owner: key,
            status,
          };
        });
      }
    }

    if (Array.isArray(plan.milestones) && plan.milestones.length > 0) {
      return plan.milestones.map((ms, idx) => ({
        id: `milestone-${idx}`,
        title: maskHome(ms.title || `Milestone ${idx + 1}`),
        owner: "",
        status: normalizeStatus(ms.status),
      }));
    }
  }

  const vj = snap?.view?.json;
  if (vj) {
    if (Array.isArray(vj.workstreams) && vj.workstreams.length > 0) {
      return vj.workstreams.map((ws, idx) => ({
        id: ws.id || `view-ws-${idx}`,
        title: maskHome(ws.title || `Step ${idx + 1}`),
        owner: ws.owner || "",
        status: normalizeStatus(ws.status ?? ws.state),
      }));
    }
    if (Array.isArray(vj.threads) && vj.threads.length > 0) {
      return vj.threads.map((th, idx) => ({
        id: th.id || `view-thread-${idx}`,
        title: maskHome(th.title || th.goal || `Thread ${idx + 1}`),
        owner: "",
        status: normalizeStatus(th.status ?? th.state),
      }));
    }
  }

  const workers = (snap?.members || []).filter((m) => !m.killed && m.role !== "coordinator");
  if (workers.length > 0) {
    return workers.map((m) => ({
      id: `worker-${m.conversation_id || m.name}`,
      title: maskHome(m.runTitle || m.name),
      owner: m.name,
      status: m.failure ? "blocked" : m.status === "working" ? "running" : "done",
    }));
  }

  return [];
}

export function extractPlanGoal(snap: SwarmSnapshot | null | undefined): string {
  const vjGoal = snap?.view?.json?.goal;
  const viewGoalText =
    typeof vjGoal === "string"
      ? vjGoal
      : vjGoal && typeof vjGoal === "object"
        ? vjGoal.title || vjGoal.line || ""
        : "";
  const raw = snap?.plan?.goal || viewGoalText || snap?.view?.json?.headline || snap?.title || "";
  return maskHome(raw);
}

export interface NeedsInputItem {
  id: string;
  agent: string;
  conversationId: string;
  summary: string;
  kind: "question" | "error";
}

export function deriveNeedsInput(snap: SwarmSnapshot | null | undefined): NeedsInputItem[] {
  if (!snap) return [];
  const items: NeedsInputItem[] = [];
  const seenMembers = new Set<string>();
  const members = (snap.members || []).filter((m) => !m.killed);
  const memberByName = new Map(members.map((m) => [m.name, m]));

  for (const m of members) {
    if (m.replied && m.replyAsk) {
      seenMembers.add(m.name);
      items.push({
        id: `ask-${m.name}`,
        agent: m.name,
        conversationId: m.conversation_id,
        summary: maskHome(m.replyAsk).replace(/#\d+\s*/g, "").trim(),
        kind: "question",
      });
    } else if (m.failure) {
      seenMembers.add(m.name);
      const summary =
        m.failure.kind === "quota"
          ? "Reached usage limit and paused. Reply to continue or switch approach."
          : maskHome(m.failure.text || "Paused and waiting for your guidance.");
      items.push({
        id: `fail-${m.name}`,
        agent: m.name,
        conversationId: m.conversation_id,
        summary,
        kind: "error",
      });
    }
  }

  for (const t of snap.triage || []) {
    if (isTriageItemAcked(t, snap)) continue;
    if (t.kind !== "question" && t.kind !== "blocked" && t.kind !== "quota" && t.kind !== "error") continue;
    if (t.member && seenMembers.has(t.member)) continue;
    if (t.member) seenMembers.add(t.member);
    const matched = t.member ? memberByName.get(t.member) : undefined;
    const rawDetail = maskHome(t.detail || t.title || "").replace(/#\d+\s*/g, "").replace(/\s{2,}/g, " ").trim();
    if (!rawDetail) continue;
    items.push({
      id: t.id,
      agent: t.member || snap.member || "coordinator",
      conversationId: t.conversationId || matched?.conversation_id || snap.conversationId || "",
      summary: rawDetail.length > 180 ? `${rawDetail.slice(0, 177)}...` : rawDetail,
      kind: t.kind === "quota" || t.kind === "error" ? "error" : "question",
    });
  }

  return items;
}

export function cleanUpdateMessage(msg: BoardMessage): {
  text: string;
  shots: Array<{ path: string; fileName: string; caption: string }>;
} {
  const { cleanText, shots } = parseScreenshotLines(msg.text || "");
  const cleaned = maskHome(cleanText)
    .replace(/^(?:Re\s+#\d+\s*[:,-]\s*)/i, "")
    .replace(/^@(?:all|[a-z0-9_-]+)\s+/i, "")
    .replace(/^\[(?:done|verified|blocked|status|info)\]\s*/i, "")
    .replace(/```[\s\S]*?```/g, "")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  return { text: cleaned, shots };
}

export async function deliverTeamNote(opts: {
  swarmId: string;
  targetConvId?: string;
  targetAgent?: string;
  text: string;
  canSendMessage?: boolean;
}): Promise<"sent" | "copied"> {
  const clean = opts.text.trim();
  if (!clean) return "sent";
  const prefix = opts.targetAgent ? `@${opts.targetAgent} ` : "";
  const hasNativeSend = Boolean(
    opts.canSendMessage ||
      (typeof window !== "undefined" && (window.sidecar?.agent?.sendMessage || window.__FLEET_LIVE_WEB__)),
  );
  if (hasNativeSend) {
    const target = opts.targetConvId || opts.swarmId;
    if (!target) throw new Error("No active session");
    await sendConfirmedNudge(target, opts.targetConvId ? clean : `${prefix}${clean}`);
    return "sent";
  }
  const formatted = `${prefix}${clean}`;
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(formatted).catch(() => {});
  }
  return "copied";
}
