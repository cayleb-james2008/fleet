import { useEffect, useRef, useState } from "../hooks";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUpRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardCopy,
  ExternalLink,
  Eye,
  EyeOff,
  FileCode2,
  GitBranch,
  Image as ImageIcon,
  Layers,
  MessageSquare,
  Pause,
  Pin,
  PinOff,
  Radio,
  RefreshCw,
  Send,
  ShieldAlert,
  SkipBack,
  Wrench,
  X,
} from "../icons";
import {
  PlanConflictError,
  createCheckpoint,
  extractLocalFilePaths,
  fetchCheckpoints,
  isTriageItemAcked,
  openWorkerConversation,
  parseScreenshotLines,
  restoreCheckpoint,
  saveSwarmPlan,
} from "../sidecar";
import type {
  CheckpointWorktreeDiff,
  NormalizedPlan,
  OperatorCommand,
  PlanMilestoneStatus,
  PlanWorkstreamStatus,
  SwarmCheckpoint,
  SwarmMember,
  SwarmSnapshot,
  TriageAckAction,
  TriageItem,
  WorktreesPayload,
} from "../types";
import {
  ActivityPeek,
  Badge,
  Button,
  Card,
  ForensicTranscriptDrawer,
  GateReadinessCard,
  InlineComposer,
  Input,
  MediaPathChips,
  MemberActivityLine,
  Pill,
  PinnedList,
  SegBar,
  StatusDot,
  Textarea,
  TokenBurnStrip,
  buildRecoverPrompt,
  canLiveNudge,
  cn,
  copyText,
  fmtTimeAgo,
  formatBlockerContext,
  hasControlChars,
  humanizeStatus,
  maskHome,
  memberMeta,
  normalizePlan,
  openOrCopyPath,
  safePlanText,
  submitNudge,
  toDispatchedOp,
  toast,
  type TraceTarget,
  useNowMs,
} from "../ui";

const WORKSTREAM_TONE: Record<string, "success" | "info" | "danger" | "neutral"> = {
  done: "success", verified: "success", completed: "success",
  running: "info", in_progress: "info", blocked: "danger", failed: "danger",
};

const WORKSTREAM_STATUS_OPTIONS: PlanWorkstreamStatus[] = ["pending", "running", "done", "verified", "blocked"];
const MILESTONE_STATUS_CYCLE: PlanMilestoneStatus[] = ["pending", "in_progress", "done", "blocked"];

export function NarratorViewSection({ snap }: { snap: SwarmSnapshot }) {
  const vj = snap.view?.json;
  if (snap.view?.exists && snap.view?.jsonError && (!vj || typeof vj !== "object")) {
    return (
      <section aria-labelledby="narrator-heading" className="space-y-2">
        <div className="f1">
          <Radio className="text-warn" />
          <h2 id="narrator-heading" className="h2">Narrator view</h2>
        </div>
        <Card className="p-3 border-warn bg-warn-soft text-[12px] text-ink" role="alert" data-testid="narrator-view-error">
          <p className="font-medium text-warn">Unable to parse narrator view.json</p>
          <p className="text-ink-2 break-words">{maskHome(snap.view.jsonError)}</p>
        </Card>
      </section>
    );
  }
  if (!vj || typeof vj !== "object" || Array.isArray(vj)) return null;

  const headline = maskHome(safePlanText(vj.headline)).trim();
  const phase = safePlanText(vj.phase).trim();
  const summary = maskHome(safePlanText(vj.running_summary)).trim();
  const ack = maskHome(safePlanText(vj.feedback_ack)).trim();

  const nowEntries =
    vj.now && typeof vj.now === "object" && !Array.isArray(vj.now)
      ? Object.entries(vj.now)
          .map(([member, val]) => [String(member).trim(), maskHome(safePlanText(val)).trim()] as const)
          .filter(([member, val]) => Boolean(member && val))
      : [];

  const attentionItems = Array.isArray(vj.attention)
    ? vj.attention
        .map((item) => {
          if (typeof item === "string") return { text: maskHome(item).trim(), member: "" };
          if (item && typeof item === "object" && !Array.isArray(item)) {
            const obj = item as { member?: unknown; title?: unknown; detail?: unknown; text?: unknown };
            const member = safePlanText(obj.member).trim();
            const text = maskHome(
              safePlanText(obj.title) || safePlanText(obj.text) || safePlanText(obj.detail) || safePlanText(obj),
            ).trim();
            return text ? { text, member } : null;
          }
          const scalar = maskHome(safePlanText(item)).trim();
          return scalar ? { text: scalar, member: "" } : null;
        })
        .filter((x): x is { text: string; member: string } => Boolean(x && x.text))
    : [];

  if (!headline && !phase && !summary && !ack && nowEntries.length === 0 && attentionItems.length === 0) {
    return null;
  }

  return (
    <section aria-labelledby="narrator-heading" className="space-y-2">
      <div className="row flex-wrap gap-2">
        <div className="f1">
          <Radio className="text-info" />
          <h2 id="narrator-heading" className="h2">Narrator view</h2>
        </div>
        {phase && <Badge tone="info">{humanizeStatus(phase)}</Badge>}
      </div>
      <Card className="p-3 space-y-2" data-testid="narrator-view-card">
        {headline && <p className="text-[13px] font-medium text-ink break-words">{headline}</p>}
        {summary && <p className="text-[12px] text-ink-2 break-words leading-snug">{summary}</p>}
        {ack && <p className="text-[12px] text-ink-3 break-words">Ack: {ack}</p>}
        {attentionItems.length > 0 && (
          <ul className="space-y-1" aria-label="Narrator attention items">
            {attentionItems.map((it, idx) => (
              <li key={idx} className="flex items-start gap-1.5 rounded-chip bg-warn-soft px-2 py-1 text-[12px] text-ink">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-warn mt-0.5" />
                <span className="min-w-0 break-words">
                  {it.member ? <span className="font-medium">@{it.member}: </span> : null}
                  {it.text}
                </span>
              </li>
            ))}
          </ul>
        )}
        {nowEntries.length > 0 && (
          <ul className="divide-y divide-hairline" aria-label="Narrator member activity">
            {nowEntries.map(([member, statusText]) => (
              <li key={member} className="py-1.5 first:pt-0 last:pb-0 text-[12px] flex items-baseline gap-2 min-w-0">
                <span className="font-medium text-ink shrink-0">@{member}</span>
                <span className="text-ink-2 break-words min-w-0">{statusText}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </section>
  );
}

interface DraftWorkstream {
  id: string;
  title: string;
  owner: string;
  status: PlanWorkstreamStatus;
  note?: string;
  threadId?: string;
}

interface DraftTask {
  owner: string;
  desc: string;
}

interface DraftMilestone {
  title: string;
  status: PlanMilestoneStatus;
}

export function SwarmPlanSection({
  snap,
  plan,
  onRefresh,
}: {
  snap: SwarmSnapshot;
  plan: NormalizedPlan | null;
  onRefresh: () => void;
}) {
  const swarmId = snap.swarm || snap.conversationId || "";
  const [editing, setEditing] = useState(false);
  const [baseEtag, setBaseEtag] = useState("");
  const [draftGoalTitle, setDraftGoalTitle] = useState("");
  const [draftGoal, setDraftGoal] = useState("");
  const [draftGate, setDraftGate] = useState("");
  const [draftWorkstreams, setDraftWorkstreams] = useState<DraftWorkstream[]>([]);
  const [draftTasks, setDraftTasks] = useState<DraftTask[]>([]);
  const [draftMilestones, setDraftMilestones] = useState<DraftMilestone[]>([]);
  const [notifyCoordinator, setNotifyCoordinator] = useState(false);
  const [saving, setSaving] = useState(false);
  const [planError, setPlanError] = useState("");
  const [conflictPlan, setConflictPlan] = useState<NormalizedPlan | null>(null);
  const openedPlanRef = useRef<NormalizedPlan | null>(null);
  const saveLockRef = useRef(false);

  useEffect(() => {
    setEditing(false);
    setConflictPlan(null);
    setPlanError("");
    openedPlanRef.current = null;
  }, [swarmId]);

  useEffect(() => {
    if (conflictPlan && !conflictPlan.etag && plan?.etag && plan.etag !== baseEtag) {
      setConflictPlan({ ...conflictPlan, etag: plan.etag });
    }
  }, [conflictPlan, plan?.etag, baseEtag]);

  const hydrateDraft = (source: NormalizedPlan | null) => {
    openedPlanRef.current = source;
    setBaseEtag(source?.etag || "");
    setDraftGoalTitle(source?.goalTitle || "");
    setDraftGoal(source?.goalLine || source?.goal || "");
    setDraftGate(source?.gate || "");
    setDraftWorkstreams((source?.workstreams || []).map((w) => ({ ...w })));
    setDraftTasks(Object.entries(source?.tasks || {}).map(([owner, desc]) => ({ owner, desc })));
    setDraftMilestones((source?.milestones || []).map((m) => ({ ...m })));
    setNotifyCoordinator(false);
    setPlanError("");
    setConflictPlan(null);
  };

  const mergePlanWithLatest = (latest: NormalizedPlan) => {
    const orig = openedPlanRef.current;
    const origGoalTitle = orig?.goalTitle || "";
    const origGoal = orig?.goalLine || orig?.goal || "";
    const origGate = orig?.gate || "";

    const nextGoalTitle = latest.goalTitle || "";
    const nextGoal = latest.goalLine || latest.goal || "";
    const nextGate = latest.gate || "";

    if (draftGoalTitle === origGoalTitle && nextGoalTitle !== origGoalTitle) setDraftGoalTitle(nextGoalTitle);
    if (draftGoal === origGoal && nextGoal !== origGoal) setDraftGoal(nextGoal);
    if (draftGate === origGate && nextGate !== origGate) setDraftGate(nextGate);

    const origWsIds = new Set((orig?.workstreams || []).map((w) => w.id));
    setDraftWorkstreams((cur) => {
      const curIds = new Set(cur.map((w) => w.id));
      const addedOnDisk = latest.workstreams.filter((w) => !origWsIds.has(w.id) && !curIds.has(w.id));
      return [...cur, ...addedOnDisk.map((w) => ({ ...w }))];
    });

    const origTaskOwners = new Set(Object.keys(orig?.tasks || {}));
    setDraftTasks((cur) => {
      const curOwners = new Set(cur.map((t) => t.owner.trim()));
      const addedTasks = Object.entries(latest.tasks || {})
        .filter(([owner]) => !origTaskOwners.has(owner) && !curOwners.has(owner))
        .map(([owner, desc]) => ({ owner, desc }));
      return [...cur, ...addedTasks];
    });

    const origMsTitles = new Set((orig?.milestones || []).map((m) => m.title));
    setDraftMilestones((cur) => {
      const curTitles = new Set(cur.map((m) => m.title.trim()));
      const addedMs = latest.milestones.filter((m) => !origMsTitles.has(m.title) && !curTitles.has(m.title));
      return [...cur, ...addedMs.map((m) => ({ ...m }))];
    });

    openedPlanRef.current = latest;
    setBaseEtag(latest.etag || plan?.etag || "");
    setConflictPlan(null);
    setPlanError("");
    toast.success("Merged latest disk plan with your edits");
  };

  const openEditor = () => {
    hydrateDraft(plan);
    setEditing(true);
  };

  const hasInvalidChars =
    hasControlChars(draftGoalTitle) ||
    hasControlChars(draftGoal) ||
    hasControlChars(draftGate) ||
    draftWorkstreams.some((w) => hasControlChars(w.title) || hasControlChars(w.owner)) ||
    draftTasks.some((t) => hasControlChars(t.owner) || hasControlChars(t.desc));

  const handleSave = async () => {
    if (saveLockRef.current || !swarmId) return;
    if (hasInvalidChars) {
      setPlanError("Control characters are not allowed.");
      toast.error("Control characters not permitted");
      return;
    }

    const cleanGoal = draftGoal.trim();
    const cleanGoalTitle = draftGoalTitle.trim();
    const cleanGate = draftGate.trim();
    const cleanWorkstreams = draftWorkstreams
      .map((w, idx) => ({
        id: w.id.trim() || `ws-${idx + 1}`,
        title: w.title.trim(),
        owner: w.owner.trim().replace(/^@/, ""),
        status: w.status,
        ...(w.note ? { note: w.note } : {}),
        ...(w.threadId ? { threadId: w.threadId } : {}),
      }))
      .filter((w) => Boolean(w.title));

    const cleanTasks: Record<string, string> = {};
    for (const row of draftTasks) {
      const k = row.owner.trim().replace(/^@/, "");
      const v = row.desc.trim();
      if (k && v) cleanTasks[k] = v;
    }

    const cleanMilestones = draftMilestones
      .map((m) => ({ title: m.title.trim(), status: m.status }))
      .filter((m) => Boolean(m.title));

    if (!cleanGoal && !cleanGoalTitle && cleanWorkstreams.length === 0 && Object.keys(cleanTasks).length === 0) {
      setPlanError("Enter a goal, task, or workstream before saving.");
      return;
    }

    saveLockRef.current = true;
    setSaving(true);
    setPlanError("");
    try {
      const patch: Parameters<typeof saveSwarmPlan>[0]["patch"] = {
        goal: cleanGoal || cleanGoalTitle,
        gate: cleanGate,
        workstreams: cleanWorkstreams,
        tasks: cleanTasks,
        milestones: cleanMilestones,
      };
      if (cleanGoalTitle || plan?.goalTitle) {
        patch.goalTitle = cleanGoalTitle || cleanGoal;
        patch.goalLine = cleanGoal || cleanGoalTitle;
      }
      const res = await saveSwarmPlan({
        conversationId: swarmId,
        ifMatch: baseEtag,
        mode: "patch",
        notifyCoordinator,
        patch,
      });
      setEditing(false);
      setConflictPlan(null);
      toast.success(res.notified ? "Plan saved and coordinator notified" : "Plan saved");
      onRefresh();
    } catch (err) {
      if (err instanceof PlanConflictError) {
        const latest = normalizePlan(err.latestPlan) || plan;
        setConflictPlan(latest);
        setPlanError("");
        onRefresh();
      } else {
        setPlanError(err instanceof Error ? err.message : "Failed to save plan");
      }
    } finally {
      saveLockRef.current = false;
      setSaving(false);
    }
  };

  if (!plan && !swarmId) return null;

  const taskEntries = Object.entries(plan?.tasks || {});
  const memberNames = (snap.members || []).filter((m) => !m.killed).map((m) => m.name);

  return (
    <section aria-labelledby="plan-heading" className="space-y-2">
      <div className="row flex-wrap gap-2">
        <div className="f1">
          <Layers className="text-ink-3" />
          <h2 id="plan-heading" className="h2">Swarm plan</h2>
          {plan && (plan.schema === "native" || plan.schema === "hybrid") && (
            <Badge tone="neutral">{plan.schema === "native" ? "Native" : "Hybrid"}</Badge>
          )}
        </div>
        {swarmId && !editing && (
          <Button variant="outline" data-testid="edit-plan-btn" onClick={openEditor}>
            <Wrench />
            {plan ? "Edit plan" : "Create plan"}
          </Button>
        )}
      </div>

      {editing ? (
        <Card className="p-3 space-y-3" data-testid="plan-editor">
          {conflictPlan !== null && (
            <div role="alert" className="rounded-chip border border-danger bg-bad-soft p-2.5 space-y-2 text-[12px]" data-testid="plan-conflict-banner">
              <div className="space-y-0.5">
                <p className="font-medium text-danger">Plan changed on disk since you opened it (409 Conflict).</p>
                {(conflictPlan.goalLine || conflictPlan.goal) && (
                  <p className="text-ink-2 break-words">
                    Latest disk goal: {maskHome(conflictPlan.goalLine || conflictPlan.goal)}
                  </p>
                )}
              </div>
              <div className="wrap gap-1.5">
                <Button
                  variant="primary"
                  data-testid="plan-conflict-merge"
                  onClick={() => mergePlanWithLatest(conflictPlan)}
                >
                  <RefreshCw />
                  Reload & merge
                </Button>
                <Button
                  variant="outline"
                  data-testid="plan-conflict-reload"
                  onClick={() => hydrateDraft(conflictPlan)}
                >
                  <RefreshCw />
                  Reload latest plan
                </Button>
              </div>
            </div>
          )}

          {(planError || hasInvalidChars) && (
            <p className="text-[12px] text-danger" role="alert">
              {hasInvalidChars ? "Control characters are not allowed." : planError}
            </p>
          )}

          {(draftGoalTitle || plan?.schema === "native" || plan?.schema === "hybrid") && (
            <div className="space-y-1">
              <label htmlFor="plan-goal-title" className="text-[12px] font-medium text-ink-2">
                Goal title
              </label>
              <Input
                id="plan-goal-title"
                data-testid="plan-goal-title-input"
                value={draftGoalTitle}
                onChange={(e) => setDraftGoalTitle(e.target.value)}
                placeholder="Short plan title"
              />
            </div>
          )}

          <div className="space-y-1">
            <label htmlFor="plan-goal-input" className="text-[12px] font-medium text-ink-2">
              Goal
            </label>
            <Textarea
              id="plan-goal-input"
              data-testid="plan-goal-input"
              rows={2}
              value={draftGoal}
              onChange={(e) => setDraftGoal(e.target.value)}
              placeholder="Primary swarm goal"
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="plan-gate-input" className="text-[12px] font-medium text-ink-2">
              Verification gate
            </label>
            <Input
              id="plan-gate-input"
              data-testid="plan-gate-input"
              value={draftGate}
              onChange={(e) => setDraftGate(e.target.value)}
              placeholder="npm test && npm run check:ui"
              className="mono text-[13px]"
            />
          </div>

          <div className="space-y-1.5">
            <div className="row">
              <span className="text-[12px] font-medium text-ink-2">Workstreams ({draftWorkstreams.length})</span>
              <Button
                variant="ghost"
                data-testid="plan-add-workstream"
                onClick={() =>
                  setDraftWorkstreams((prev) => [
                    ...prev,
                    { id: `ws-${prev.length + 1}`, title: "", owner: "", status: "pending" },
                  ])
                }
              >
                + Add workstream
              </Button>
            </div>
            {draftWorkstreams.map((ws, idx) => (
              <div key={ws.id || idx} className="rounded-chip border border-hairline bg-board p-2 space-y-1.5">
                <div className="flex items-center gap-1.5 min-w-0">
                  <Input
                    aria-label={`Workstream ${idx + 1} title`}
                    data-testid={`plan-ws-title-${idx}`}
                    value={ws.title}
                    placeholder="Workstream title"
                    onChange={(e) =>
                      setDraftWorkstreams((prev) =>
                        prev.map((row, i) => (i === idx ? { ...row, title: e.target.value } : row)),
                      )
                    }
                  />
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Remove workstream ${idx + 1}`}
                    onClick={() => setDraftWorkstreams((prev) => prev.filter((_, i) => i !== idx))}
                  >
                    <X />
                  </Button>
                </div>
                <div className="flex items-center gap-1.5 min-w-0">
                  <Input
                    aria-label={`Workstream ${idx + 1} owner`}
                    data-testid={`plan-ws-owner-${idx}`}
                    value={ws.owner}
                    list="plan-member-suggestions"
                    placeholder="owner"
                    onChange={(e) =>
                      setDraftWorkstreams((prev) =>
                        prev.map((row, i) => (i === idx ? { ...row, owner: e.target.value } : row)),
                      )
                    }
                  />
                  <select
                    aria-label={`Workstream ${idx + 1} status`}
                    data-testid={`plan-ws-status-${idx}`}
                    value={ws.status}
                    onChange={(e) =>
                      setDraftWorkstreams((prev) =>
                        prev.map((row, i) =>
                          i === idx ? { ...row, status: e.target.value as PlanWorkstreamStatus } : row,
                        ),
                      )
                    }
                    className="h-8 shrink-0 rounded-chip border border-hairline-s bg-surface px-2 text-[12px] text-ink cursor-pointer"
                  >
                    {WORKSTREAM_STATUS_OPTIONS.map((st) => (
                      <option key={st} value={st}>
                        {humanizeStatus(st)}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            ))}
          </div>

          <div className="space-y-1.5">
            <div className="row">
              <span className="text-[12px] font-medium text-ink-2">Tasks ({draftTasks.length})</span>
              <Button
                variant="ghost"
                data-testid="plan-add-task"
                onClick={() => setDraftTasks((prev) => [...prev, { owner: "", desc: "" }])}
              >
                + Add task
              </Button>
            </div>
            {draftTasks.map((task, idx) => (
              <div key={idx} className="rounded-chip border border-hairline bg-board p-2 space-y-1.5">
                <div className="flex items-center gap-1.5 min-w-0">
                  <Input
                    aria-label={`Task ${idx + 1} worker`}
                    data-testid={`plan-task-owner-${idx}`}
                    value={task.owner}
                    list="plan-member-suggestions"
                    placeholder="worker"
                    onChange={(e) =>
                      setDraftTasks((prev) =>
                        prev.map((row, i) => (i === idx ? { ...row, owner: e.target.value } : row)),
                      )
                    }
                  />
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Remove task ${idx + 1}`}
                    onClick={() => setDraftTasks((prev) => prev.filter((_, i) => i !== idx))}
                  >
                    <X />
                  </Button>
                </div>
                <Input
                  aria-label={`Task ${idx + 1} description`}
                  data-testid={`plan-task-desc-${idx}`}
                  value={task.desc}
                  placeholder="Task description"
                  onChange={(e) =>
                    setDraftTasks((prev) =>
                      prev.map((row, i) => (i === idx ? { ...row, desc: e.target.value } : row)),
                    )
                  }
                />
              </div>
            ))}
          </div>

          {draftMilestones.length > 0 && (
            <div className="space-y-1.5">
              <span className="text-[12px] font-medium text-ink-2">Milestones (tap to cycle status)</span>
              <div className="flex flex-wrap gap-1">
                {draftMilestones.map((ms, idx) => {
                  const tone = WORKSTREAM_TONE[String(ms.status || "").toLowerCase()] || "neutral";
                  return (
                    <Pill
                      key={idx}
                      onClick={() =>
                        setDraftMilestones((prev) =>
                          prev.map((row, i) =>
                            i === idx
                              ? {
                                  ...row,
                                  status:
                                    MILESTONE_STATUS_CYCLE[
                                      (MILESTONE_STATUS_CYCLE.indexOf(row.status) + 1) % MILESTONE_STATUS_CYCLE.length
                                    ],
                                }
                              : row,
                          ),
                        )
                      }
                      className={cn(
                        tone === "success"
                          ? "bg-ok-soft text-ok"
                          : tone === "info"
                            ? "bg-blue-soft text-info"
                            : tone === "danger"
                              ? "bg-bad-soft text-danger"
                              : "bg-track text-ink-2",
                      )}
                    >
                      {ms.title} ({humanizeStatus(ms.status)})
                    </Pill>
                  );
                })}
              </div>
            </div>
          )}

          {memberNames.length > 0 && (
            <datalist id="plan-member-suggestions">
              {memberNames.map((name) => (
                <option key={name} value={name} />
              ))}
            </datalist>
          )}

          <div className="pt-2 border-t border-hairline space-y-2">
            <label className="inline-flex items-center gap-2 text-[12px] text-ink-2 cursor-pointer">
              <input
                type="checkbox"
                data-testid="plan-notify-coord"
                checked={notifyCoordinator}
                onChange={(e) => setNotifyCoordinator(e.target.checked)}
                className="h-4 w-4 accent-[var(--blue)]"
              />
              Notify coordinator on save
            </label>
            <div className="row justify-end gap-2">
              <Button variant="ghost" data-testid="plan-cancel-btn" onClick={() => setEditing(false)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                data-testid="plan-save-btn"
                disabled={saving || hasInvalidChars}
                onClick={handleSave}
              >
                <CheckCircle2 />
                {saving ? "Saving..." : "Confirm & save"}
              </Button>
            </div>
          </div>
        </Card>
      ) : !plan ? (
        <Card className="p-3 bg-board">
          <p className="text-[13px] text-ink-2">No plan.json yet. Create one to track goal, gate, tasks, and workstreams.</p>
        </Card>
      ) : (
        <Card className="p-3 space-y-2" data-testid="swarm-plan-card">
          {plan.goalTitle && plan.goalLine && plan.goalTitle !== plan.goalLine ? (
            <div className="space-y-0.5">
              <p className="text-[14px] font-medium text-ink break-words">{maskHome(plan.goalTitle)}</p>
              <p className="text-[13px] text-ink-2 break-words leading-snug">{maskHome(plan.goalLine)}</p>
            </div>
          ) : (
            plan.goal && <p className="text-[14px] font-medium text-ink break-words">{maskHome(plan.goal)}</p>
          )}
          {plan.gate && (
            <div className="rounded-chip bg-board px-2 py-1 text-[12px] text-ink-2">
              <span className="font-medium text-ink">Gate: </span>
              <code className="mono break-all">{maskHome(plan.gate)}</code>
            </div>
          )}
          {plan.threads.length > 0 && (
            <ul className="divide-y divide-hairline" aria-label="Plan threads" data-testid="plan-threads-list">
              {plan.threads.map((th, i) => (
                <li key={th.id || i} className="py-1.5 first:pt-0 last:pb-0 space-y-1">
                  <div className="min-w-0">
                    <p className="text-[13px] font-medium text-ink break-words">{maskHome(th.title || th.id)}</p>
                    {th.goal && th.goal !== th.title && (
                      <p className="t2 break-words">{maskHome(th.goal)}</p>
                    )}
                  </div>
                  {th.tasks.length > 0 && (
                    <div className="wrap gap-1">
                      {th.tasks.map((tk, tIdx) => (
                        <Badge key={`${tk}-${tIdx}`} tone="neutral">@{tk}</Badge>
                      ))}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
          {taskEntries.length > 0 && (
            <ul className="divide-y divide-hairline" aria-label="Plan tasks" data-testid="plan-tasks-list">
              {taskEntries.map(([owner, desc]) => (
                <li key={owner} className="py-1.5 first:pt-0 last:pb-0 text-[12px] flex items-baseline gap-2 min-w-0">
                  <span className="font-medium text-ink shrink-0">@{owner}</span>
                  <span className="text-ink-2 break-words min-w-0">{maskHome(desc)}</span>
                </li>
              ))}
            </ul>
          )}
          {plan.workstreams.length > 0 && (
            <ul className="divide-y divide-hairline" aria-label="Workstreams">
              {plan.workstreams.map((ws, i) => (
                <li key={ws.id || i} className="row py-2 first:pt-1 last:pb-0">
                  <div className="min-w-0">
                    <p className="text-[13px] font-medium text-ink truncate">{maskHome(ws.title)}</p>
                    {ws.owner && <p className="t3">@{ws.owner}</p>}
                    {ws.note && <p className="t3 break-words">{maskHome(ws.note)}</p>}
                  </div>
                  <Badge tone={WORKSTREAM_TONE[String(ws.status || "pending").toLowerCase()] || "neutral"}>
                    {humanizeStatus(ws.status)}
                  </Badge>
                </li>
              ))}
            </ul>
          )}
          {plan.milestones.length > 0 && (
            <div className="flex flex-wrap gap-1 pt-1">
              {plan.milestones.map((ms, idx) => {
                const tone = WORKSTREAM_TONE[String(ms.status || "").toLowerCase()] || "neutral";
                return (
                  <Badge key={idx} tone={tone}>
                    <StatusDot state={tone === "success" ? "ok" : "waiting"} />
                    {maskHome(ms.title)} ({humanizeStatus(ms.status)})
                  </Badge>
                );
              })}
            </div>
          )}
          {plan.risks.length > 0 && (
            <div className="flex flex-wrap gap-1 pt-1">
              {plan.risks.map((risk, idx) => (
                <Badge key={idx} tone={risk.severity === "high" ? "danger" : risk.severity === "med" ? "warning" : "neutral"}>
                  <AlertTriangle />
                  {maskHome(risk.title)}
                </Badge>
              ))}
            </div>
          )}
        </Card>
      )}
    </section>
  );
}

export function unstickPresetFor(item: TriageItem): Array<{ label: string; prompt: string }> {
  const ref = item.seq > 0 ? ` (#${item.seq})` : "";
  if (item.kind === "quota") return [
    { label: "Resume", prompt: `@${item.member} Quota clear${ref}. Resume.` },
    { label: "Handoff", prompt: `@${item.member} Summarize status${ref}.` },
  ];
  if (item.kind !== "question" && item.kind !== "verify") return [
    { label: "Unstick", prompt: `@${item.member} ${item.kind}${ref}: isolate failure or continue.` },
    { label: "Status", prompt: `@${item.member} Share error and files touched${ref}.` },
  ];
  return [
    { label: "Follow up", prompt: item.suggestedPrompt },
    { label: "Proceed", prompt: `@${item.member} Approved${ref}. Proceed and post [done].` },
  ];
}

function checkpointGoalOf(cp: SwarmCheckpoint): string {
  if (cp.planGoal) return cp.planGoal;
  const p = cp.plan as { goalLine?: unknown; goal?: unknown } | null | undefined;
  if (!p || typeof p !== "object") return "";
  if (typeof p.goalLine === "string" && p.goalLine) return p.goalLine;
  if (typeof p.goal === "string" && p.goal) return p.goal;
  return "";
}

function checkpointEtagOf(cp: SwarmCheckpoint): string {
  if (cp.planEtag) return cp.planEtag;
  const p = cp.plan as { etag?: unknown } | null | undefined;
  return p && typeof p === "object" && typeof p.etag === "string" ? p.etag : "";
}

function computeCheckpointDiff(
  cp: SwarmCheckpoint,
  snap: SwarmSnapshot,
  plan: NormalizedPlan | null,
  worktrees?: WorktreesPayload | null,
) {
  const srv = cp.diff || cp.diffVsLive || null;
  const liveHead = snap.head || 0;
  const headDelta = typeof srv?.headDelta === "number" ? srv.headDelta : liveHead - cp.head;
  const liveGoal = plan?.goalLine || plan?.goal || "";
  const cpEtag = checkpointEtagOf(cp);
  const cpGoal = checkpointGoalOf(cp);
  const planChanged =
    typeof srv?.planChanged === "boolean"
      ? srv.planChanged
      : Boolean(
          (cpEtag && plan?.etag && cpEtag !== plan.etag) ||
            (cpGoal && liveGoal && cpGoal !== liveGoal),
        );

  let changedWorktrees: CheckpointWorktreeDiff[] = Array.isArray(srv?.changedWorktrees) ? srv.changedWorktrees : [];
  if (!changedWorktrees.length && Array.isArray(cp.worktrees) && Array.isArray(worktrees?.worktrees)) {
    const liveByPath = new Map(worktrees.worktrees.map((w) => [w.path, w]));
    const liveByBranch = new Map(worktrees.worktrees.map((w) => [w.branch, w]));
    changedWorktrees = cp.worktrees
      .map<CheckpointWorktreeDiff | null>((cwt) => {
        const lwt = liveByPath.get(cwt.path) || liveByBranch.get(cwt.branch);
        if (!lwt) {
          return { path: cwt.path, branch: cwt.branch, prevHead: cwt.head, head: "removed", changed: true, status: "removed" };
        }
        const liveDirty = (lwt.dirtyFiles || 0) + (lwt.untrackedFiles || 0);
        const headChanged = Boolean(cwt.head && lwt.head && cwt.head !== lwt.head);
        const dirtyChanged =
          typeof cwt.dirtyFiles === "number"
            ? liveDirty !== cwt.dirtyFiles
            : typeof cwt.clean === "boolean"
              ? cwt.clean !== Boolean(lwt.clean)
              : false;
        if (!headChanged && !dirtyChanged) return null;
        return {
          path: cwt.path,
          branch: cwt.branch,
          prevHead: cwt.head,
          head: lwt.head,
          dirtyFiles: liveDirty,
          changed: true,
          status: headChanged ? "head_moved" : "dirty_changed",
        };
      })
      .filter((x): x is CheckpointWorktreeDiff => Boolean(x));
  }
  const worktreeChanges = typeof srv?.worktreeChanges === "number" ? srv.worktreeChanges : changedWorktrees.length;
  return {
    headDelta,
    liveHead,
    planChanged,
    worktreeChanges,
    changedWorktrees,
    summary: srv?.summary ? maskHome(srv.summary) : "",
  };
}

export function SwarmCheckpointsSection({
  snap,
  plan,
  worktrees,
  checkpointsProp,
  createNonce = 0,
  onCheckpointsChange,
  onRefresh,
  onOpDispatched,
}: {
  snap: SwarmSnapshot;
  plan: NormalizedPlan | null;
  worktrees?: WorktreesPayload | null;
  checkpointsProp?: SwarmCheckpoint[];
  createNonce?: number;
  onCheckpointsChange?: (cps: SwarmCheckpoint[]) => void;
  onRefresh: () => void;
  onOpDispatched?: (op: OperatorCommand) => void;
}) {
  const swarmId = snap.swarm || snap.conversationId || "";
  const [checkpoints, setCheckpoints] = useState<SwarmCheckpoint[]>(checkpointsProp || snap.checkpoints || []);
  const [loading, setLoading] = useState(false);
  const [listError, setListError] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [labelDraft, setLabelDraft] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");
  const [compareId, setCompareId] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<{ cpId: string; mode: "plan" | "resume_prompt" } | null>(null);
  const [cpErrorById, setCpErrorById] = useState<Record<string, { mode: "plan" | "resume_prompt"; message: string }>>({});
  const [resumeDrawer, setResumeDrawer] = useState<{ cpId: string; prompt: string } | null>(null);
  const [sendingResume, setSendingResume] = useState(false);
  const sectionRef = useRef<HTMLElement>(null);
  const createLockRef = useRef(false);
  const actionLockRef = useRef(false);
  const cpAbortRef = useRef<AbortController | null>(null);
  const cpEpochRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      cpAbortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (Array.isArray(checkpointsProp)) setCheckpoints(checkpointsProp);
  }, [checkpointsProp]);

  const loadCheckpoints = async (explicit = false) => {
    if (!swarmId) return;
    cpAbortRef.current?.abort();
    const ac = new AbortController();
    cpAbortRef.current = ac;
    const reqEpoch = cpEpochRef.current;
    setLoading(true);
    if (explicit) setListError("");
    try {
      const res = await fetchCheckpoints(swarmId, ac.signal);
      if (!mountedRef.current || ac.signal.aborted || cpEpochRef.current !== reqEpoch) return;
      const list = Array.isArray(res.checkpoints) ? res.checkpoints : [];
      setCheckpoints(list);
      setListError("");
      onCheckpointsChange?.(list);
    } catch (err) {
      if (!mountedRef.current || ac.signal.aborted || cpEpochRef.current !== reqEpoch) return;
      if (err instanceof DOMException && err.name === "AbortError") return;
      const msg = err instanceof Error ? err.message : "Failed to load checkpoints";
      if (explicit || !msg.includes("(404)")) {
        setListError(msg);
      }
    } finally {
      if (cpAbortRef.current === ac) cpAbortRef.current = null;
      if (mountedRef.current && cpEpochRef.current === reqEpoch) setLoading(false);
    }
  };

  useEffect(() => {
    cpEpochRef.current += 1;
    cpAbortRef.current?.abort();
    cpAbortRef.current = null;
    actionLockRef.current = false;
    createLockRef.current = false;
    setCompareId(null);
    setResumeDrawer(null);
    setCreateOpen(false);
    setCreateError("");
    setListError("");
    setBusyAction(null);
    setCpErrorById({});
    if (Array.isArray(snap.checkpoints)) {
      setCheckpoints(snap.checkpoints);
    } else if (!checkpointsProp) {
      void loadCheckpoints(false);
    }
  }, [swarmId]);

  useEffect(() => {
    if (!createNonce) return;
    setLabelDraft((cur) => cur || `Checkpoint #${snap.head || 0}`);
    setCreateError("");
    setCreateOpen(true);
    sectionRef.current?.scrollIntoView({ block: "nearest" });
  }, [createNonce]);

  if (!swarmId) return null;

  const coord = (snap.members || []).find((m) => !m.killed && m.role === "coordinator");
  const coordConvId = coord?.conversation_id || swarmId;
  const canNudge = canLiveNudge(snap) && Boolean(coordConvId);

  const handleCreate = async () => {
    const clean = labelDraft.trim();
    if (createLockRef.current || !clean || hasControlChars(clean)) {
      if (hasControlChars(clean)) {
        setCreateError("Control characters are not allowed.");
        toast.error("Control characters not permitted");
      }
      return;
    }
    cpAbortRef.current?.abort();
    const ac = new AbortController();
    cpAbortRef.current = ac;
    const reqEpoch = cpEpochRef.current;
    createLockRef.current = true;
    setCreating(true);
    setCreateError("");
    try {
      const roots = (worktrees?.roots || []).map((r) => r.path).filter(Boolean);
      const res = await createCheckpoint({ conversationId: swarmId, label: clean, roots }, ac.signal);
      if (!mountedRef.current || ac.signal.aborted || cpEpochRef.current !== reqEpoch) return;
      const nextList = Array.isArray(res.checkpoints)
        ? res.checkpoints
        : res.checkpoint
          ? [res.checkpoint, ...checkpoints.filter((c) => c.id !== res.checkpoint?.id)]
          : checkpoints;
      setCheckpoints(nextList);
      onCheckpointsChange?.(nextList);
      setCreateOpen(false);
      setLabelDraft("");
      toast.success(`Saved checkpoint "${clean}"`);
      if (!Array.isArray(res.checkpoints)) void loadCheckpoints(false);
    } catch (err) {
      if (!mountedRef.current || ac.signal.aborted || cpEpochRef.current !== reqEpoch) return;
      if (err instanceof DOMException && err.name === "AbortError") return;
      const msg = err instanceof Error ? err.message : "Failed to create checkpoint";
      setCreateError(msg);
      toast.error(msg);
    } finally {
      if (cpAbortRef.current === ac) cpAbortRef.current = null;
      createLockRef.current = false;
      if (mountedRef.current) setCreating(false);
    }
  };

  const handleRestorePlan = async (cp: SwarmCheckpoint) => {
    if (actionLockRef.current || busyAction) return;
    cpAbortRef.current?.abort();
    const ac = new AbortController();
    cpAbortRef.current = ac;
    const reqEpoch = cpEpochRef.current;
    actionLockRef.current = true;
    setBusyAction({ cpId: cp.id, mode: "plan" });
    setCpErrorById((prev) => {
      if (!(cp.id in prev)) return prev;
      const next = { ...prev };
      delete next[cp.id];
      return next;
    });
    try {
      await restoreCheckpoint({ conversationId: swarmId, checkpointId: cp.id, mode: "plan" }, ac.signal);
      if (!mountedRef.current || ac.signal.aborted || cpEpochRef.current !== reqEpoch) return;
      toast.success(`Restored plan from "${maskHome(cp.label)}"`);
      onRefresh();
    } catch (err) {
      if (!mountedRef.current || ac.signal.aborted || cpEpochRef.current !== reqEpoch) return;
      if (err instanceof DOMException && err.name === "AbortError") return;
      const msg = err instanceof Error ? err.message : "Restore plan failed";
      setCpErrorById((prev) => ({ ...prev, [cp.id]: { mode: "plan", message: msg } }));
      toast.error(msg);
    } finally {
      if (cpAbortRef.current === ac) cpAbortRef.current = null;
      actionLockRef.current = false;
      if (mountedRef.current) setBusyAction(null);
    }
  };

  const handleResumePrompt = async (cp: SwarmCheckpoint) => {
    if (actionLockRef.current || busyAction) return;
    cpAbortRef.current?.abort();
    const ac = new AbortController();
    cpAbortRef.current = ac;
    const reqEpoch = cpEpochRef.current;
    actionLockRef.current = true;
    setBusyAction({ cpId: cp.id, mode: "resume_prompt" });
    setCpErrorById((prev) => {
      if (!(cp.id in prev)) return prev;
      const next = { ...prev };
      delete next[cp.id];
      return next;
    });
    try {
      const res = await restoreCheckpoint({ conversationId: swarmId, checkpointId: cp.id, mode: "resume_prompt" }, ac.signal);
      if (!mountedRef.current || ac.signal.aborted || cpEpochRef.current !== reqEpoch) return;
      const text = maskHome(
        res.resumePrompt ||
          res.prompt ||
          `Resume swarm from checkpoint "${cp.label}" (#${cp.head}): verify workstreams and post updated [done].`,
      );
      setResumeDrawer({ cpId: cp.id, prompt: text });
    } catch (err) {
      if (!mountedRef.current || ac.signal.aborted || cpEpochRef.current !== reqEpoch) return;
      if (err instanceof DOMException && err.name === "AbortError") return;
      const msg = err instanceof Error ? err.message : "Failed to generate resume prompt";
      setCpErrorById((prev) => ({ ...prev, [cp.id]: { mode: "resume_prompt", message: msg } }));
      toast.error(msg);
    } finally {
      if (cpAbortRef.current === ac) cpAbortRef.current = null;
      actionLockRef.current = false;
      if (mountedRef.current) setBusyAction(null);
    }
  };

  const handleSendResume = async () => {
    if (!resumeDrawer || !coordConvId) return;
    await submitNudge(coordConvId, resumeDrawer.prompt, "resume prompt to coordinator", setSendingResume, (res) => {
      const dispatched = toDispatchedOp(res, "nudge", coord?.name || "coordinator");
      if (dispatched) onOpDispatched?.(dispatched);
      setResumeDrawer(null);
      onRefresh();
    });
  };

  return (
    <section ref={sectionRef} aria-labelledby="checkpoints-heading" className="space-y-2" data-testid="checkpoints-section">
      <div className="row flex-wrap gap-2">
        <div className="f1">
          <GitBranch className="text-ink-3" />
          <h2 id="checkpoints-heading" className="h2">Checkpoints ({checkpoints.length})</h2>
        </div>
        <div className="f1">
          <Button
            variant="ghost"
            size="icon"
            aria-label="Refresh checkpoints"
            data-testid="checkpoints-refresh-btn"
            disabled={loading}
            onClick={() => void loadCheckpoints(true)}
          >
            <RefreshCw className={cn(loading && "motion-safe:animate-spin")} />
          </Button>
          <Button
            variant="outline"
            data-testid="create-checkpoint-btn"
            onClick={() => {
              setLabelDraft((cur) => cur || `Checkpoint #${snap.head || 0}`);
              setCreateError("");
              setCreateOpen((v) => !v);
            }}
          >
            <SkipBack />
            Create checkpoint
          </Button>
        </div>
      </div>

      {listError && (
        <Card role="alert" data-testid="checkpoints-error-banner" className="border-danger bg-bad-soft p-2.5 space-y-2 text-[12px] text-danger">
          <p className="break-words">{maskHome(listError)}</p>
          <Button variant="outline" data-testid="checkpoints-retry-btn" disabled={loading} onClick={() => void loadCheckpoints(true)} className="h-7 px-2">
            <RefreshCw className={cn(loading && "motion-safe:animate-spin")} />
            Retry
          </Button>
        </Card>
      )}

      {createOpen && (
        <Card className="p-3 space-y-2" data-testid="checkpoint-create-form">
          {createError && (
            <p role="alert" data-testid="checkpoint-create-error" className="rounded-chip border border-danger bg-bad-soft px-2 py-1 text-[12px] text-danger break-words">
              {maskHome(createError)}
            </p>
          )}
          <label htmlFor="checkpoint-label-input" className="text-[12px] font-medium text-ink-2">
            Checkpoint label
          </label>
          <Input
            id="checkpoint-label-input"
            data-testid="checkpoint-label-input"
            maxLength={120}
            value={labelDraft}
            onChange={(e) => {
              setLabelDraft(e.target.value);
              setCreateError("");
            }}
            placeholder="Pre-merge Wave E2"
          />
          <div className="row justify-end gap-2">
            <Button
              variant="ghost"
              data-testid="checkpoint-create-cancel"
              onClick={() => {
                setCreateOpen(false);
                setCreateError("");
              }}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              data-testid="checkpoint-create-submit"
              disabled={creating || !labelDraft.trim() || hasControlChars(labelDraft)}
              onClick={() => void handleCreate()}
            >
              <CheckCircle2 />
              {creating ? "Saving..." : "Save checkpoint"}
            </Button>
          </div>
        </Card>
      )}

      {checkpoints.length === 0 ? (
        <Card className="p-3 bg-board">
          <p className="text-[13px] text-ink-2">
            {loading ? "Loading checkpoints..." : "No checkpoints saved yet. Capture plan, board head, and worktrees before risky edits."}
          </p>
        </Card>
      ) : (
        <div className="space-y-2">
          {checkpoints.map((cp) => {
            const comparing = compareId === cp.id;
            const diff = comparing ? computeCheckpointDiff(cp, snap, plan, worktrees) : null;
            const showingResume = resumeDrawer?.cpId === cp.id;
            const busy = busyAction?.cpId === cp.id;
            const cpErr = cpErrorById[cp.id];
            const cpGoal = checkpointGoalOf(cp);
            return (
              <Card key={cp.id} className="p-3 space-y-2 min-w-0" data-testid={`checkpoint-card-${cp.id}`}>
                <div className="row flex-wrap gap-1.5 min-w-0">
                  <div className="wrap gap-1.5 min-w-0 flex-1">
                    <span className="text-[13px] font-semibold text-ink break-words">{maskHome(cp.label)}</span>
                    <Badge tone="neutral" className="num">#{cp.head}</Badge>
                    {Array.isArray(cp.worktrees) && cp.worktrees.length > 0 && (
                      <Badge tone="neutral" className="num">{cp.worktrees.length} worktrees</Badge>
                    )}
                  </div>
                  {cp.createdAt && <span className="t3 num shrink-0">{fmtTimeAgo(cp.createdAt)}</span>}
                </div>

                {cpGoal && (
                  <p className="text-[12px] text-ink-2 break-words">{maskHome(cpGoal)}</p>
                )}

                <div className="wrap gap-1.5">
                  <Button
                    variant={comparing ? "secondary" : "outline"}
                    aria-expanded={comparing}
                    data-testid={`checkpoint-compare-${cp.id}`}
                    onClick={() => setCompareId(comparing ? null : cp.id)}
                  >
                    {comparing ? <ChevronUp /> : <ChevronDown />}
                    Compare vs live
                  </Button>
                  <Button
                    variant="outline"
                    disabled={busy || Boolean(busyAction)}
                    data-testid={`checkpoint-restore-plan-${cp.id}`}
                    onClick={() => void handleRestorePlan(cp)}
                  >
                    <SkipBack />
                    {busy && busyAction?.mode === "plan" ? "Restoring..." : "Restore plan"}
                  </Button>
                  <Button
                    variant="outline"
                    disabled={busy || Boolean(busyAction)}
                    data-testid={`checkpoint-resume-prompt-${cp.id}`}
                    onClick={() => void handleResumePrompt(cp)}
                  >
                    <ClipboardCopy />
                    {busy && busyAction?.mode === "resume_prompt" ? "Generating..." : "Resume prompt"}
                  </Button>
                </div>

                {cpErr && (
                  <div
                    role="alert"
                    data-testid={`checkpoint-error-${cp.id}`}
                    className="rounded-chip border border-danger bg-bad-soft px-2 py-1.5 space-y-1.5 text-[12px] text-danger min-w-0"
                  >
                    <div className="flex items-start justify-between gap-1.5">
                      <span className="break-words min-w-0 flex-1">{maskHome(cpErr.message)}</span>
                      <button
                        type="button"
                        aria-label={`Dismiss ${cp.label} error`}
                        onClick={() =>
                          setCpErrorById((prev) => {
                            const next = { ...prev };
                            delete next[cp.id];
                            return next;
                          })
                        }
                        className="shrink-0 rounded p-0.5 text-danger hover:opacity-80 cursor-pointer"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <Button
                      variant="outline"
                      disabled={Boolean(busyAction)}
                      data-testid={`checkpoint-retry-${cp.id}`}
                      onClick={() =>
                        void (cpErr.mode === "plan" ? handleRestorePlan(cp) : handleResumePrompt(cp))
                      }
                      className="h-7 px-2"
                    >
                      <RefreshCw />
                      Retry
                    </Button>
                  </div>
                )}

                {comparing && diff && (
                  <div
                    data-testid={`checkpoint-diff-${cp.id}`}
                    className="rounded-chip border border-hairline bg-board p-2.5 space-y-1.5 text-[12px] min-w-0"
                  >
                    <p className="font-medium text-ink">Live diff summary</p>
                    <ul className="space-y-1 text-ink-2">
                      <li className="num">
                        {diff.headDelta === 0
                          ? `Board head unchanged (#${diff.liveHead})`
                          : `Board moved ${diff.headDelta > 0 ? `+${diff.headDelta}` : diff.headDelta} posts (#${cp.head} to #${diff.liveHead})`}
                      </li>
                      <li>{diff.planChanged ? "Plan changed since checkpoint" : "Plan matches checkpoint"}</li>
                      <li>
                        {diff.worktreeChanges === 0
                          ? "Worktrees match checkpoint"
                          : `${diff.worktreeChanges} worktree ${diff.worktreeChanges === 1 ? "change" : "changes"}`}
                      </li>
                    </ul>
                    {diff.summary && <p className="text-ink-2 break-words">{diff.summary}</p>}
                    {diff.changedWorktrees.length > 0 && (
                      <ul className="space-y-1 pt-1 border-t border-hairline">
                        {diff.changedWorktrees.map((cw, idx) => (
                          <li key={`${cw.branch || cw.path}-${idx}`} className="mono text-[12px] text-ink-2 break-all">
                            {cw.branch || maskHome(cw.path)}: {cw.prevHead || "?"} to {cw.head || "?"}
                            {typeof cw.dirtyFiles === "number" && cw.dirtyFiles > 0 ? ` (${cw.dirtyFiles} dirty)` : ""}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}

                {showingResume && resumeDrawer && (
                  <div
                    data-testid={`checkpoint-resume-drawer-${cp.id}`}
                    className="rounded-chip border border-hairline bg-board p-2.5 space-y-2 min-w-0"
                  >
                    <div className="row">
                      <span className="text-[12px] font-medium text-ink">Resume prompt</span>
                      <Button variant="ghost" size="icon" aria-label="Close resume prompt" onClick={() => setResumeDrawer(null)}>
                        <X />
                      </Button>
                    </div>
                    <Textarea
                      aria-label="Checkpoint resume prompt"
                      data-testid={`checkpoint-resume-textarea-${cp.id}`}
                      rows={3}
                      maxLength={4000}
                      value={resumeDrawer.prompt}
                      onChange={(e) => setResumeDrawer({ ...resumeDrawer, prompt: e.target.value })}
                    />
                    <div className="wrap justify-end gap-1.5">
                      <Button
                        variant="outline"
                        data-testid={`checkpoint-copy-resume-${cp.id}`}
                        onClick={() => void copyText(resumeDrawer.prompt, "Resume prompt copied")}
                      >
                        <ClipboardCopy />
                        Copy prompt
                      </Button>
                      {canNudge && (
                        <Button
                          variant="primary"
                          disabled={sendingResume || !resumeDrawer.prompt.trim() || hasControlChars(resumeDrawer.prompt)}
                          data-testid={`checkpoint-send-resume-${cp.id}`}
                          onClick={() => void handleSendResume()}
                        >
                          <Send />
                          {sendingResume ? "Sending..." : "Send Resume Prompt"}
                        </Button>
                      )}
                    </div>
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}
    </section>
  );
}
