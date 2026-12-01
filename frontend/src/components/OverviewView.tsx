import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "../hooks";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUpRight,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardCopy,
  Cpu,
  Crown,
  ExternalLink,
  Eye,
  EyeOff,
  FileCode2,
  Image as ImageIcon,
  MessageSquare,
  Pause,
  Pin,
  PinOff,
  Send,
  Shield,
  ShieldAlert,
  Wrench,
} from "../icons";
import {
  extractLocalFilePaths,
  isTriageItemAcked,
  openWorkerConversation,
  parseScreenshotLines,
} from "../sidecar";
import type {
  HarnessStateResponse,
  OperatorCommand,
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
  MediaPathChips,
  MemberActivityLine,
  Pill,
  PinnedList,
  SegBar,
  StatusDot,
  TokenBurnStrip,
  buildRecoverPrompt,
  canLiveNudge,
  cn,
  copyText,
  fmtElapsed,
  fmtTimeAgo,
  fmtTokens,
  fmtUsd,
  formatBlockerContext,
  maskHome,
  memberLastTs,
  memberMeta,
  normalizePlan,
  openOrCopyPath,
  safeFiniteNonNeg,
  safePlanText,
  submitNudge,
  toDispatchedOp,
  useNowMs,
} from "../ui";
import { RANK_META, RankAvatar, RankBadge, inferRank } from "./RankAvatar";
import { NarratorViewSection, SwarmCheckpointsSection, SwarmPlanSection, unstickPresetFor } from "./SwarmPlanSections";

const SEVERITY_BADGE: Record<TriageItem["severity"], { tone: "danger" | "warning" | "info"; label: string; Icon: typeof AlertTriangle }> = {
  urgent: { tone: "danger", label: "Urgent", Icon: ShieldAlert },
  attention: { tone: "warning", label: "Needs reply", Icon: AlertTriangle },
  verify: { tone: "info", label: "Verify", Icon: CheckCircle2 },
};

const WORKSTREAM_TONE: Record<string, "success" | "info" | "danger" | "neutral"> = {
  done: "success",
  verified: "success",
  completed: "success",
  running: "info",
  in_progress: "info",
  blocked: "danger",
  failed: "danger",
};

export function OverviewView({
  snap,
  harnessState,
  pinnedSeqs,
  worktrees,
  checkpoints,
  createCheckpointNonce = 0,
  selectedIdx = 0,
  replyNonce = 0,
  onSelectIdx,
  onTogglePin,
  onAckTriage,
  onCheckpointsChange,
  onJumpToBoardSeq,
  onOpenHarness,
  onOpenRanks,
  onCopyHandoffDigest,
  onExportArchive,
  onRefresh,
  onOpDispatched,
}: {
  snap: SwarmSnapshot;
  harnessState?: HarnessStateResponse | null;
  pinnedSeqs: number[];
  worktrees?: WorktreesPayload | null;
  checkpoints?: SwarmCheckpoint[];
  createCheckpointNonce?: number;
  selectedIdx?: number;
  replyNonce?: number;
  onSelectIdx?: (idx: number) => void;
  onTogglePin: (seq: number) => void;
  onAckTriage?: (item: TriageItem, action: TriageAckAction, note?: string) => void | Promise<void>;
  onCheckpointsChange?: (cps: SwarmCheckpoint[]) => void;
  onJumpToBoardSeq: (seq: number, agent?: string) => void;
  onOpenHarness?: () => void;
  onOpenRanks?: () => void;
  onCopyHandoffDigest?: () => void;
  onExportArchive?: (format: "md" | "json") => void;
  onRefresh: () => void;
  onOpDispatched?: (op: OperatorCommand) => void;
}) {
  const [nudgeTarget, setNudgeTarget] = useState<{ id: string; member: string; conversationId: string; kind?: string } | null>(null);
  const [nudgeDraft, setNudgeDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [peekId, setPeekId] = useState<string | null>(null);
  const [traceTarget, setTraceTarget] = useState<TraceTarget | null>(null);
  const [showAcked, setShowAcked] = useState(false);
  const [showWaitingStrip, setShowWaitingStrip] = useState(false);
  const [ackBusy, setAckBusy] = useState<{ id: string; action: TriageAckAction } | null>(null);
  const ackLockRef = useRef<string | null>(null);
  const nudgeLockRef = useRef(false);
  const didMountScrollRef = useRef(false);
  const nowMs = useNowMs();
  const cardRefs = useRef<Array<HTMLDivElement | null>>([]);

  const swarmId = snap.swarm || snap.conversationId || "";
  const triage = snap.triage || [];
  const unackedTriage = triage.filter((it) => !isTriageItemAcked(it, snap));
  const ackedCount = triage.length - unackedTriage.length;
  const visibleTriage = showAcked ? triage : unackedTriage;
  const plan = normalizePlan(snap.plan);
  const frames = snap.frames || [];
  const pinnedSet = new Set(pinnedSeqs);
  const pinnedMsgs = (snap.messages || []).filter((m) => !m.control && pinnedSet.has(m.seq));
  const memberByName = new Map((snap.members || []).map((m) => [m.name, m]));
  const canNudge = canLiveNudge(snap);

  useEffect(() => {
    setTraceTarget(null);
  }, [swarmId]);

  useEffect(() => {
    if (!didMountScrollRef.current) {
      didMountScrollRef.current = true;
      return;
    }
    const el = cardRefs.current[selectedIdx];
    if (el) el.scrollIntoView({ block: "nearest" });
  }, [selectedIdx]);

  useEffect(() => {
    if (!replyNonce) return;
    const item = visibleTriage[selectedIdx];
    if (!item) return;
    const prefix = `@${item.member}${item.seq > 0 ? ` Re #${item.seq}` : ""}: `;
    if (canNudge && item.conversationId) {
      setNudgeTarget(item);
      setNudgeDraft(prefix);
    } else {
      handleCopy(prefix, `Copied reply prefix for @${item.member}`);
    }
  }, [replyNonce]);

  const handleAckClick = async (item: TriageItem, action: TriageAckAction) => {
    if (!onAckTriage || ackLockRef.current === item.id) return;
    ackLockRef.current = item.id;
    setAckBusy({ id: item.id, action });
    try {
      await onAckTriage(item, action);
    } finally {
      if (ackLockRef.current === item.id) ackLockRef.current = null;
      setAckBusy((cur) => (cur?.id === item.id ? null : cur));
    }
  };

  const renderComposer = (headerRight?: ReactNode) =>
    nudgeTarget ? (
      <InlineComposer
        id={nudgeTarget.id}
        label={nudgeTarget.kind === "recover" ? `Recover @${nudgeTarget.member}` : `@${nudgeTarget.member}`}
        value={nudgeDraft}
        onChange={setNudgeDraft}
        onCancel={() => setNudgeTarget(null)}
        onSubmit={handleConfirmNudge}
        submitLabel={sending ? "Sending..." : "Confirm & send"}
        disabled={sending}
        headerRight={headerRight}
      />
    ) : null;

  const openNudge = (item: TriageItem, customPrompt?: string) => {
    setNudgeTarget(item);
    setNudgeDraft(customPrompt ?? item.suggestedPrompt);
  };

  const handleConfirmNudge = async () => {
    if (nudgeLockRef.current || !nudgeTarget) return;
    nudgeLockRef.current = true;
    try {
      await submitNudge(nudgeTarget.conversationId, nudgeDraft, `nudge to @${nudgeTarget.member}`, setSending, (res) => {
        const dispatched = toDispatchedOp(res, "nudge", nudgeTarget.member);
        if (dispatched) onOpDispatched?.(dispatched);
        setNudgeTarget(null);
        setNudgeDraft("");
        onRefresh();
      });
    } finally {
      nudgeLockRef.current = false;
    }
  };

  const handleCopy = (text: string, label = "Copied") => {
    void copyText(text, label);
  };

  const allMembers = snap.members || [];
  const liveMembers = allMembers.filter((m) => !m.killed);
  const blockedNames = new Set(
    unackedTriage.filter((t) => t.severity === "urgent" || t.kind === "blocked" || t.kind === "stuck").map((t) => t.member),
  );
  const blockedCount = Math.max(blockedNames.size, unackedTriage.filter((t) => t.severity === "urgent" || t.kind === "blocked").length);
  const workingMembers = liveMembers.filter((m) => m.status === "working");
  const waitingMembers = liveMembers.filter((m) => m.status === "waiting");
  const workingCount = liveMembers.filter((m) => m.status === "working" && !blockedNames.has(m.name)).length;
  const waitingCount = liveMembers.filter((m) => m.status === "waiting" && !blockedNames.has(m.name)).length;
  const heatTotal = Math.max(1, workingCount + waitingCount + blockedCount);
  const topBlocker = unackedTriage.find((t) => (t.severity === "urgent" || t.kind === "blocked") && t.seq > 0) || unackedTriage.find((t) => t.seq > 0);
  const buckets = [
    { label: "working", count: workingCount, cls: "bg-blue" },
    { label: "waiting", count: waitingCount, cls: "bg-warn" },
    { label: "blocked", count: blockedCount, cls: "bg-danger" },
  ];
  const recoveryMembers = liveMembers.filter((m) => {
    if (m.roleWorker || m.narrator || m.role === "coordinator") return false;
    const { isStalled } = memberMeta(m, nowMs);
    return isStalled || Boolean(m.failure) || (m.status === "waiting" && m.unread > 0);
  });

  const commander =
    liveMembers.find((m) => m.role === "coordinator" || inferRank(m.name, m.role) === "commander") ||
    allMembers.find((m) => m.role === "coordinator") ||
    null;
  const squadMembers = allMembers.filter((m) => m.name !== commander?.name);
  const killedCount = allMembers.filter((m) => m.killed).length;

  const urgentTriage = unackedTriage.filter((it) => it.severity === "urgent" || it.kind === "blocked");
  const doneWorkstreams = (plan?.workstreams || []).filter((w) => w.status === "done" || w.status === "verified").length;
  const totalWorkstreams = (plan?.workstreams || []).length;
  const totalTasks = Object.keys(plan?.tasks || {}).length;
  const syncedHarnesses = harnessState?.sync?.harnesses || [];
  const syncedCount = syncedHarnesses.filter((h) => h.installed && h.synced).length;
  const installedCount = syncedHarnesses.filter((h) => h.installed).length;
  const lessonCount = harnessState?.harnessSquared?.totalEntries ?? 0;
  const pendingProposalCount = harnessState?.harnessSquared?.proposals?.length ?? 0;
  const radarTs = harnessState?.sota?.generatedAt?.slice(0, 10) || "";

  const triggerMemberRecover = (m: SwarmMember) => {
    const prompt = buildRecoverPrompt(m);
    if (canNudge && m.conversation_id) {
      const id = `recover-${m.name}`;
      setNudgeTarget((cur) => (cur?.id === id ? null : { id, member: m.name, conversationId: m.conversation_id, kind: "recover" }));
      setNudgeDraft(prompt);
    } else {
      handleCopy(prompt, `Copied recovery prompt for @${m.name}`);
    }
  };

  const inspectUnit = (m: SwarmMember) => {
    if (m.conversation_id) {
      setTraceTarget({ member: m.name, conversationId: m.conversation_id, model: m.model, status: m.status });
    } else if (m.lastPostSeq > 0) {
      onJumpToBoardSeq(m.lastPostSeq, m.name);
    }
  };

  return (
    <div className="space-y-4">
      {/* 1. Compact 1-Line Urgent Blocker Strip (only when real urgent blockers exist) */}
      {urgentTriage.length > 0 && (
        <Card
          role="status"
          data-testid="overview-urgent-banner"
          className="px-3 py-2 border-danger/40 flex items-center justify-between gap-2 flex-wrap"
        >
          <div className="flex items-center gap-2 min-w-0 flex-1">
            <StatusDot state="danger" />
            <Badge tone="danger">Urgent ({urgentTriage.length})</Badge>
            <span className="text-[13px] font-medium text-ink truncate">{urgentTriage[0].title}</span>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {urgentTriage[0].seq > 0 && (
              <Button variant="ghost" onClick={() => onJumpToBoardSeq(urgentTriage[0].seq)} className="num">
                #{urgentTriage[0].seq}
                <ArrowUpRight />
              </Button>
            )}
            <Button
              variant="outline"
              onClick={() => document.getElementById("triage-heading")?.scrollIntoView({ behavior: "smooth", block: "start" })}
            >
              Jump to blockers
            </Button>
          </div>
        </Card>
      )}

      {/* 2. Now doing Live Activity Strip */}
      {liveMembers.length > 0 && (
        <section aria-labelledby="now-doing-heading" className="space-y-2" data-testid="overview-now-doing">
          <div className="row flex-wrap gap-2">
            <h2 id="now-doing-heading" className="h2">
              Now doing
            </h2>
            <span className="t3 num">
              {workingMembers.length} active · {waitingMembers.length} waiting
            </span>
          </div>
          <Card className="p-0 overflow-hidden divide-y divide-hairline">
            {workingMembers.length === 0 ? (
              <div className="px-3 py-2.5 text-[13px] text-ink-2">
                No active turns right now. Standing by on board updates.
              </div>
            ) : (
              workingMembers.map((m) => {
                const { isStalled } = memberMeta(m, nowMs);
                const lastTs = memberLastTs(m);
                const elapsed = lastTs > 0 ? fmtElapsed(lastTs, nowMs) : "";
                const toolHeadline = m.recentTools?.[0]?.summary || m.thinkingHeading || (m.steps > 0 ? `${m.steps} steps completed` : "Executing turn");
                return (
                  <button
                    key={m.name}
                    type="button"
                    data-testid={`now-doing-row-${m.name}`}
                    onClick={() => inspectUnit(m)}
                    className="w-full min-h-[38px] px-3 py-2 text-left flex items-center justify-between gap-2.5 hover:bg-board fleet-tr cursor-pointer"
                  >
                    <div className="flex items-center gap-2 min-w-0 flex-1">
                      <StatusDot state={isStalled ? "warn" : "working"} />
                      <RankAvatar name={m.name} role={m.role} size={18} />
                      <span className="text-[13px] font-semibold text-ink shrink-0">@{m.name}</span>
                      <RankBadge name={m.name} role={m.role} />
                      {m.model && <span className="t3 mono truncate max-w-[140px]">{m.model}</span>}
                      <span className="text-[13px] text-ink-2 truncate min-w-0">{maskHome(toolHeadline)}</span>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      {elapsed && <span className="t3 mono num">{elapsed}</span>}
                      <Badge tone={isStalled ? "danger" : "success"}>{isStalled ? "STALLED" : "LIVE"}</Badge>
                    </div>
                  </button>
                );
              })
            )}

            {waitingMembers.length > 0 && (
              <div className="bg-board px-3 py-1 space-y-1.5">
                <button
                  type="button"
                  data-testid="overview-waiting-toggle"
                  onClick={() => setShowWaitingStrip((v) => !v)}
                  aria-expanded={showWaitingStrip}
                  className="row w-full min-h-[34px] py-1.5 text-left text-[12px] text-ink-2 hover:text-ink cursor-pointer"
                >
                  <span>
                    {waitingMembers.length} waiting:{" "}
                    <span className="mono text-ink-3">
                      {waitingMembers.slice(0, 5).map((m) => `@${m.name}`).join(", ")}
                      {waitingMembers.length > 5 ? ` +${waitingMembers.length - 5}` : ""}
                    </span>
                  </span>
                  {showWaitingStrip ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                </button>
                {showWaitingStrip && (
                  <div className="wrap gap-1.5 pb-1.5">
                    {waitingMembers.map((m) => (
                      <button
                        key={m.name}
                        type="button"
                        onClick={() => inspectUnit(m)}
                        className="inline-flex items-center gap-1.5 min-h-[32px] rounded-chip border border-hairline bg-surface px-2.5 py-1 text-[12px] text-ink hover:border-blue cursor-pointer"
                      >
                        <RankAvatar name={m.name} role={m.role} size={18} />
                        <span className="font-medium">@{m.name}</span>
                        {m.wake_mode && <span className="t3">{m.wake_mode}</span>}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </Card>
        </section>
      )}

      {/* 3. Completion + Cross-Harness SOTA & Harness² Status Bar */}
      <Card className="p-3 space-y-2" data-testid="overview-harness-summary">
        <div className="flex items-start sm:items-center justify-between gap-2.5 flex-wrap sm:flex-nowrap">
          <div className="flex items-center flex-wrap gap-2 min-w-0 flex-1">
            <BookOpen className="h-4 w-4 text-info shrink-0" />
            <span className="text-[13px] font-semibold text-ink shrink-0">Execution &amp; Harness Baseline</span>
            {totalWorkstreams > 0 ? (
              <Badge tone={doneWorkstreams === totalWorkstreams ? "success" : "info"} className="num">
                {doneWorkstreams}/{totalWorkstreams} workstreams done
              </Badge>
            ) : totalTasks > 0 ? (
              <Badge tone="info" className="num">
                {totalTasks} plan tasks
              </Badge>
            ) : null}
            <Badge tone={installedCount > 0 && syncedCount === installedCount ? "success" : "neutral"} className="num">
              {installedCount > 0 ? `${syncedCount}/${installedCount} harnesses synced` : "Cross-harness ready"}
            </Badge>
            <Badge tone="violet" className="num">
              {lessonCount} Harness² lessons
            </Badge>
            {pendingProposalCount > 0 && (
              <Badge tone="warning" className="num">
                {pendingProposalCount} proposals
              </Badge>
            )}
            {radarTs && <span className="t3 mono num shrink-0">Radar {radarTs}</span>}
          </div>
          {onOpenHarness && (
            <Button variant="outline" data-testid="overview-open-harness" onClick={onOpenHarness} className="shrink-0">
              Open Harness
              <ArrowUpRight />
            </Button>
          )}
        </div>
      </Card>

      {/* 4. Workstream Ownership Cards */}
      {plan && plan.workstreams.length > 0 && (
        <section aria-labelledby="ownership-heading" className="space-y-2" data-testid="overview-ownership">
          <div className="row">
            <h2 id="ownership-heading" className="h2">
              Workstream ownership ({plan.workstreams.length})
            </h2>
            <span className="t3 num">
              {doneWorkstreams}/{totalWorkstreams} completed
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {plan.workstreams.map((ws) => {
              const ownerMember = ws.owner ? memberByName.get(ws.owner) : undefined;
              const ownerRank = ws.owner ? inferRank(ws.owner, ownerMember?.role) : "knight";
              return (
                <Card key={ws.id} data-testid={`ownership-card-${ws.id}`} className="p-2.5 space-y-1.5">
                  <div className="row gap-2 min-w-0">
                    <div className="flex items-center gap-2 min-w-0">
                      <RankAvatar name={ws.owner || ws.id} role={ownerMember?.role} rank={ownerRank} size={26} />
                      <div className="min-w-0">
                        <p className="text-[13px] font-semibold text-ink truncate">{ws.title || ws.id}</p>
                        <p className="t3 truncate">
                          @{ws.owner || "unassigned"} · {RANK_META[ownerRank].label}
                        </p>
                      </div>
                    </div>
                    <div className="f1 shrink-0">
                      <Badge tone={WORKSTREAM_TONE[ws.status] || "neutral"}>{ws.status}</Badge>
                      {(ownerMember || ws.owner) && (
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={`Inspect ${ws.owner || ws.id}`}
                          onClick={() => {
                            if (ownerMember) inspectUnit(ownerMember);
                            else if (ws.owner) onJumpToBoardSeq(0, ws.owner);
                          }}
                        >
                          <ArrowUpRight />
                        </Button>
                      )}
                    </div>
                  </div>
                  {ws.note && <p className="text-[12px] text-ink-2 line-clamp-2">{maskHome(ws.note)}</p>}
                </Card>
              );
            })}
          </div>
        </section>
      )}

      {/* 5. Command Garrison ("The unit") — Commander Hero + Squad Strip */}
      {allMembers.length > 0 && (
        <section aria-labelledby="garrison-heading" className="space-y-2" data-testid="overview-garrison">
          <div className="row flex-wrap gap-2">
            <div className="f1 gap-2">
              <Crown className="h-4 w-4 text-warn" />
              <h2 id="garrison-heading" className="h2">
                The unit ({liveMembers.length} active{killedCount > 0 ? `, ${killedCount} stopped` : ""})
              </h2>
            </div>
            {onOpenRanks && (
              <Button variant="ghost" data-testid="overview-open-ranks" onClick={onOpenRanks}>
                <Shield />
                Manage ranks
              </Button>
            )}
          </div>

          {commander && (
            <Card className="p-3" data-testid={`garrison-commander-${commander.name}`}>
              <div className="row flex-wrap gap-3">
                <div className="flex items-center gap-3 min-w-0 flex-1">
                  <RankAvatar name={commander.name} role={commander.role} rank="commander" size={40} />
                  <div className="min-w-0 space-y-0.5">
                    <div className="wrap gap-1.5">
                      <StatusDot state={commander.failure ? "danger" : commander.status} />
                      <span className="h2 truncate">@{commander.name}</span>
                      <RankBadge name={commander.name} role={commander.role} rank="commander" />
                      {snap.member === commander.name && <Badge tone="info">you</Badge>}
                    </div>
                    <div className="wrap gap-2 text-[12px] text-ink-2 tabular-nums">
                      {commander.model && (
                        <span className="inline-flex items-center gap-1 mono">
                          <Cpu className="h-3 w-3 text-ink-3" />
                          {commander.model}
                        </span>
                      )}
                      <span>{commander.steps} steps</span>
                      <span>{commander.posts} posts</span>
                      <span>{fmtTokens(safeFiniteNonNeg(commander.usage?.totalTokens))} tok</span>
                      {commander.cost?.pricingKnown && <span>{fmtUsd(commander.cost.totalUsd)}</span>}
                    </div>
                  </div>
                </div>
                <div className="f1 shrink-0">
                  {commander.conversation_id && window.sidecar?.ui?.toggleConversation && (
                    <Button variant="outline" onClick={() => openWorkerConversation(commander.conversation_id)}>
                      <MessageSquare />
                      Chat
                    </Button>
                  )}
                  {commander.conversation_id && (
                    <Button
                      variant="ghost"
                      onClick={() => inspectUnit(commander)}
                      data-testid={`garrison-inspect-${commander.name}`}
                    >
                      <FileCode2 />
                      Trace
                    </Button>
                  )}
                </div>
              </div>
            </Card>
          )}

          {squadMembers.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
              {squadMembers.map((m) => {
                const { isStalled } = memberMeta(m, nowMs);
                const rank = inferRank(m.name, m.role);
                return (
                  <Card
                    key={m.name}
                    className={cn("p-2.5 flex items-center justify-between gap-2 min-w-0", m.killed && "opacity-60")}
                  >
                    <div className="flex items-center gap-2.5 min-w-0 flex-1">
                      <RankAvatar name={m.name} role={m.role} rank={rank} size={30} />
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <StatusDot state={m.failure ? "danger" : isStalled ? "warn" : m.status} />
                          <span className={cn("text-[13px] font-semibold text-ink truncate", m.killed && "line-through")}>
                            @{m.name}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5 text-[12px] text-ink-3 num min-w-0">
                          <span className="text-ink-2 font-medium shrink-0">{RANK_META[rank].label}</span>
                          <span className="shrink-0 whitespace-nowrap">{m.posts} posts</span>
                          {m.model && <span className="mono truncate min-w-0">{m.model}</span>}
                        </div>
                      </div>
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      data-testid={`garrison-unit-${m.name}`}
                      aria-label={`Inspect @${m.name}`}
                      onClick={() => inspectUnit(m)}
                      className="shrink-0"
                    >
                      <FileCode2 />
                    </Button>
                  </Card>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* 6. Needs-You Blocker Inbox, Gate Readiness, Telemetry & Exports */}
      <section aria-labelledby="triage-heading" className="space-y-2">
        <div className="space-y-1.5">
          <div className="row flex-wrap gap-2">
            <div className="f1 flex-wrap gap-2">
              <h2 id="triage-heading" className="h2">
                Needs you ({unackedTriage.length})
              </h2>
              {unackedTriage.length === 0 ? (
                <Badge tone="success">
                  <CheckCircle2 />
                  All clear
                </Badge>
              ) : (
                <div className="hidden sm:flex items-center gap-2 t3 mono">
                  {["j/k move", "o chat", "p pin", "r reply", "? help"].map((k) => <span key={k}>{k}</span>)}
                </div>
              )}
            </div>
            {(ackedCount > 0 || showAcked) && (
              <Button
                variant={showAcked ? "secondary" : "outline"}
                aria-pressed={showAcked}
                data-testid="toggle-show-acked"
                onClick={() => setShowAcked((v) => !v)}
              >
                {showAcked ? <EyeOff /> : <Eye />}
                {showAcked ? "Hide acked" : `Show acked (${ackedCount})`}
              </Button>
            )}
          </div>
          {(onCopyHandoffDigest || onExportArchive) && (
            <div className="f1 flex-wrap">
              {onCopyHandoffDigest && (
                <Button variant="outline" data-testid="copy-handoff-digest" onClick={onCopyHandoffDigest}>
                  <ClipboardCopy />
                  Handoff Digest
                </Button>
              )}
              {onExportArchive && (
                <>
                  <Button variant="outline" data-testid="export-archive-md" onClick={() => onExportArchive("md")}>
                    <ArrowDown />
                    Archive .md
                  </Button>
                  <Button variant="outline" data-testid="export-archive-json" onClick={() => onExportArchive("json")}>
                    <ArrowDown />
                    Archive .json
                  </Button>
                </>
              )}
            </div>
          )}
        </div>

        <GateReadinessCard snap={snap} onJump={onJumpToBoardSeq} onRefresh={onRefresh} onOpDispatched={onOpDispatched} />

        {(liveMembers.length > 0 || triage.length > 0) && (
          <Card className="p-2 space-y-1" data-testid="bottleneck-heat-bar">
            <div className="row flex-wrap text-[12px]">
              <div className="wrap gap-2 text-ink-2">
                {buckets.map((b) => (
                  <span key={b.label} className="inline-flex items-center gap-1">
                    <span className={cn("h-2 w-2 rounded-full", b.cls)} aria-hidden="true" />
                    <span className="num">{b.count}</span> {b.label}
                  </span>
                ))}
              </div>
              {topBlocker && (
                <Button data-testid="top-blocker-jump" onClick={() => onJumpToBoardSeq(topBlocker.seq)} className="bg-board num">
                  Top #{topBlocker.seq}
                  <ArrowUpRight className="h-3 w-3" />
                </Button>
              )}
            </div>
            <SegBar
              segments={buckets.map((b) => ({ key: b.label, pct: (b.count / heatTotal) * 100, cls: b.cls }))}
              label={`Swarm activity: ${workingCount} working, ${waitingCount} waiting, ${blockedCount} blocked`}
            />
          </Card>
        )}

        <TokenBurnStrip snap={snap} />

        {recoveryMembers.length > 0 && (
          <Card className="p-2 space-y-1.5" data-testid="worker-recovery-strip">
            <div className="row flex-wrap t2">
              <span className="font-semibold text-ink">Unit attention ({recoveryMembers.length})</span>
              <span className="t3">Idle, unread, or stalled</span>
            </div>
            <div className="space-y-1.5">
              {recoveryMembers.slice(0, 4).map((m) => {
                const { isStalled } = memberMeta(m, nowMs);
                const issue = m.failure ? m.failure.kind : isStalled ? "stalled" : `${m.unread} unread`;
                return (
                  <div key={m.name} className="space-y-1">
                    <div className="wrap gap-1.5">
                      <RankAvatar name={m.name} role={m.role} size={20} />
                      <Button
                        variant={m.failure || isStalled ? "danger" : "info"}
                        data-testid={`recover-worker-${m.name}`}
                        onClick={() => triggerMemberRecover(m)}
                      >
                        {canNudge && m.conversation_id ? <Wrench /> : <ClipboardCopy />}
                        Recover @{m.name} · {issue}
                      </Button>
                      {(isStalled || Boolean(m.failure)) && m.conversation_id && (
                        <Button
                          variant="outline"
                          data-testid="inspect-trace-btn"
                          data-member={m.name}
                          aria-label={`Inspect trace for ${m.name}`}
                          onClick={() => setTraceTarget({ member: m.name, conversationId: m.conversation_id, model: m.model, status: m.status })}
                        >
                          <FileCode2 />
                          Inspect trace
                        </Button>
                      )}
                      <Button
                        variant="ghost"
                        data-testid={`jump-worker-${m.name}`}
                        onClick={() => onJumpToBoardSeq(m.lastPostSeq || 0, m.name)}
                        className="bg-board num"
                      >
                        {m.lastPostSeq > 0 ? `#${m.lastPostSeq}` : `@${m.name}`}
                        <ArrowUpRight />
                      </Button>
                    </div>
                    <MemberActivityLine member={m} testId={`triage-activity-peek-${m.name}`} />
                  </div>
                );
              })}
            </div>
            {nudgeTarget?.kind === "recover" && renderComposer()}
          </Card>
        )}

        {visibleTriage.length === 0 ? (
          <Card className="p-3 bg-board space-y-2">
            <p className="text-[14px] text-ink-2">
              {triage.length === 0
                ? "No blockers or unverified items."
                : `All ${triage.length} triage items are acknowledged or snoozed.`}
            </p>
            {triage.length > 0 && !showAcked && (
              <Button variant="outline" onClick={() => setShowAcked(true)}>
                <Eye />
                Show acked ({ackedCount})
              </Button>
            )}
          </Card>
        ) : (
          <div className="space-y-2">
            {visibleTriage.map((item, idx) => {
              const isSelected = idx === selectedIdx;
              const isPinned = item.seq > 0 && pinnedSet.has(item.seq);
              const isAcked = isTriageItemAcked(item, snap);
              const ackRec = snap.triageAcks?.[item.id] ?? snap.ackedTriage?.[item.id];
              const ackUntil =
                item.untilSeq ??
                item.ackUntilSeq ??
                (ackRec && typeof ackRec.untilSeq === "number" && ackRec.untilSeq > 0 ? ackRec.untilSeq : undefined);
              const isSnoozed = Boolean(
                item.snoozed ||
                  item.ackAction === "snooze" ||
                  item.ackState === "snooze" ||
                  item.ackState === "snoozed" ||
                  ackRec?.action === "snooze" ||
                  (typeof ackUntil === "number" && ackUntil > 0),
              );
              const isItemAckBusy = ackBusy?.id === item.id;
              const sev = SEVERITY_BADGE[item.severity] || SEVERITY_BADGE.attention;
              const editingThis = nudgeTarget?.id === item.id;
              const worker: SwarmMember | undefined = memberByName.get(item.member);
              const peeking = peekId === item.id;
              const tools = worker?.recentTools || [];
              const presets = unstickPresetFor(item);
              const { cleanText: cleanDetail, shots: detailShots } = parseScreenshotLines(safePlanText(item.detail));
              const paths = extractLocalFilePaths(cleanDetail);
              const { elapsed, isStalled: memberStalled } = memberMeta(worker, nowMs);
              const isStalled = item.kind === "stuck" || memberStalled;
              const askStatusPrompt = `@${item.member} Status & blockers${item.seq > 0 ? ` (#${item.seq})` : ""}?`;

              return (
                <Card
                  key={item.id}
                  ref={(el) => {
                    cardRefs.current[idx] = el;
                  }}
                  data-testid={`triage-card-${item.id}`}
                  data-selected={isSelected ? "true" : undefined}
                  onClick={() => onSelectIdx?.(idx)}
                  className={cn("p-3 space-y-2 min-w-0", isSelected && "border-blue outline-1 outline-blue", isAcked && "opacity-80")}
                >
                  <div className="space-y-1">
                    <div className="wrap gap-1.5">
                      <RankAvatar name={item.member} role={worker?.role} size={22} />
                      <Badge tone={sev.tone}>
                        <sev.Icon />
                        {sev.label}
                      </Badge>
                      <RankBadge name={item.member} role={worker?.role} />
                      {isAcked && (
                        <Badge tone="neutral" data-testid={`triage-ack-badge-${item.id}`}>
                          {isSnoozed ? (ackUntil ? `Snoozed until #${ackUntil}` : "Snoozed") : "Acked"}
                        </Badge>
                      )}
                      {worker && !worker.killed && (
                        <Badge tone={worker.status === "working" ? "success" : "neutral"}>
                          {worker.status}{elapsed ? ` ${elapsed}` : ""}
                        </Badge>
                      )}
                      {isStalled && <Badge tone="danger">stalled</Badge>}
                      <span className="text-[12px] font-medium text-ink-2 num">{item.timestamp ? fmtTimeAgo(item.timestamp) : "now"}</span>
                    </div>
                    <p className="text-[14px] font-medium text-ink break-words">{item.title}</p>
                  </div>

                  {cleanDetail && <p className="text-[13px] text-ink-2 break-words leading-snug">{cleanDetail}</p>}

                  <MediaPathChips shots={detailShots} paths={paths} onOpen={openOrCopyPath} />

                  {(() => {
                    const live = Boolean(canNudge && item.conversationId);
                    const urgent = item.severity === "urgent";
                    const isForensicItem = urgent || item.kind === "blocked" || item.kind === "stuck" || item.kind === "error" || item.kind === "quota" || isStalled;
                    const traceConvId = item.conversationId || worker?.conversation_id || "";
                    return (
                      <div className="wrap pt-1">
                        {item.conversationId && window.sidecar?.ui?.toggleConversation && (
                          <Button variant="primary" onClick={() => openWorkerConversation(item.conversationId)}>
                            <MessageSquare />
                            Open chat
                          </Button>
                        )}
                        <Button onClick={() => (live ? openNudge(item, presets[0].prompt) : handleCopy(presets[0].prompt, "Follow-up prompt copied"))}>
                          {!live ? <ClipboardCopy /> : urgent ? <Wrench /> : <Send />}
                          {live ? (urgent ? presets[0].label : "Nudge") : `Copy ${urgent ? presets[0].label.toLowerCase() : "follow-up"}`}
                        </Button>
                        <Button variant="ghost" onClick={() => (live ? openNudge(item, askStatusPrompt) : handleCopy(askStatusPrompt, "Status prompt copied"))}>
                          Ask status
                        </Button>
                        {onAckTriage && !isAcked && (
                          <>
                            <Button
                              variant="outline"
                              disabled={isItemAckBusy}
                              data-testid={`triage-ack-${item.id}`}
                              onClick={(e) => {
                                e.stopPropagation();
                                void handleAckClick(item, "ack");
                              }}
                            >
                              <CheckCircle2 />
                              {isItemAckBusy && ackBusy?.action === "ack" ? "Acking..." : "Ack"}
                            </Button>
                            <Button
                              variant="ghost"
                              disabled={isItemAckBusy}
                              data-testid={`triage-snooze-${item.id}`}
                              onClick={(e) => {
                                e.stopPropagation();
                                void handleAckClick(item, "snooze");
                              }}
                            >
                              <Pause />
                              {isItemAckBusy && ackBusy?.action === "snooze" ? "Snoozing..." : "Snooze"}
                            </Button>
                          </>
                        )}
                        {onAckTriage && isAcked && (
                          <Button
                            variant="outline"
                            disabled={isItemAckBusy}
                            data-testid={`triage-unack-${item.id}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleAckClick(item, "unack");
                            }}
                          >
                            {isItemAckBusy && ackBusy?.action === "unack" ? "Restoring..." : "Unack"}
                          </Button>
                        )}
                        {isForensicItem && traceConvId && (
                          <Button
                            variant="outline"
                            data-testid="inspect-trace-btn"
                            data-member={item.member}
                            aria-label={`Inspect trace for ${item.member}`}
                            onClick={() => setTraceTarget({ member: item.member, conversationId: traceConvId, model: worker?.model, status: worker?.status })}
                          >
                            <FileCode2 />
                            Inspect trace
                          </Button>
                        )}
                        {item.kind !== "question" && (
                          <Button variant="ghost" data-testid={`copy-blocker-${item.id}`} onClick={() => handleCopy(formatBlockerContext(item, worker, snap), "Blocker context copied")}>
                            <ClipboardCopy />
                            Copy blocker
                          </Button>
                        )}
                        {worker && (tools.length > 0 || worker.thinkingHeading) && (
                          <Button variant="ghost" aria-expanded={peeking} onClick={() => setPeekId(peeking ? null : item.id)}>
                            {peeking ? <ChevronUp /> : <ChevronDown />}
                            Peek
                          </Button>
                        )}
                        {item.seq > 0 && (
                          <div className="f1 ml-auto">
                            <Button variant="ghost" aria-pressed={isPinned} aria-label={isPinned ? `Unpin #${item.seq}` : `Pin #${item.seq}`} onClick={() => onTogglePin(item.seq)} className="px-2">
                              {isPinned ? <PinOff /> : <Pin />}
                            </Button>
                            <Button variant="ghost" onClick={() => onJumpToBoardSeq(item.seq)} className="num">
                              #{item.seq}
                              <ArrowUpRight />
                            </Button>
                          </div>
                        )}
                      </div>
                    );
                  })()}

                  {peeking && worker && <ActivityPeek member={worker} mode="overview" />}

                  {editingThis &&
                    renderComposer(
                      <div className="wrap gap-1">
                        {presets.map((p) => (
                          <Pill key={p.label} onClick={() => setNudgeDraft(p.prompt)} className="text-ink hover:bg-hairline">
                            {p.label}
                          </Pill>
                        ))}
                      </div>,
                    )}
                </Card>
              );
            })}
          </div>
        )}
      </section>

      {/* 7. Narrator View Summary */}
      <NarratorViewSection snap={snap} />

      {/* 7. Pinned Board Posts */}
      {pinnedMsgs.length > 0 && (
        <section aria-labelledby="pinned-triage-heading" className="space-y-2">
          <div className="f1">
            <Pin className="text-info" />
            <h2 id="pinned-triage-heading" className="h2">Pinned posts ({pinnedMsgs.length})</h2>
          </div>
          <Card className="p-2">
            <PinnedList messages={pinnedMsgs} onJump={onJumpToBoardSeq} onUnpin={onTogglePin} />
          </Card>
        </section>
      )}

      {/* 8. Coordinator Plan, Threads, Tasks & Live Editor */}
      <SwarmPlanSection snap={snap} plan={plan} onRefresh={onRefresh} />

      {/* 9. Swarm Checkpoints & Resume */}
      <SwarmCheckpointsSection
        snap={snap}
        plan={plan}
        worktrees={worktrees}
        checkpointsProp={checkpoints}
        createNonce={createCheckpointNonce}
        onCheckpointsChange={onCheckpointsChange}
        onRefresh={onRefresh}
        onOpDispatched={onOpDispatched}
      />

      {/* 10. Verified Captures Reel */}
      {frames.length > 0 && (
        <section aria-labelledby="reel-heading" className="space-y-2">
          <div className="f1">
            <ImageIcon className="text-ink-3" />
            <h2 id="reel-heading" className="h2">Verified captures ({frames.length})</h2>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {frames.map((frame, idx) => (
              <Card key={frame.path} className="overflow-hidden">
                <div className="bg-board border-b border-hairline aspect-video flex items-center justify-center overflow-hidden">
                  <img
                    src={`/api/frame?conversationId=${encodeURIComponent(snap.swarm || snap.conversationId || "")}&path=${encodeURIComponent(frame.path)}`}
                    alt={frame.caption || `Screenshot from #${frame.seq}`}
                    fetchPriority={idx === 0 ? "high" : undefined}
                    className="w-full h-full object-cover"
                  />
                </div>
                <div className="row flex-wrap gap-1.5 px-2 py-2">
                  <span className="text-[12px] text-ink-2 truncate">{frame.caption || frame.path.split("/").pop()}</span>
                  <div className="f1 shrink-0">
                    <Button aria-label={`Open ${frame.caption || "capture"} file`} onClick={() => openOrCopyPath(frame.path, frame.path)}>
                      <ExternalLink />
                      Open file
                    </Button>
                    <Button variant="ghost" className="num" onClick={() => onJumpToBoardSeq(frame.seq)}>
                      #{frame.seq}
                    </Button>
                  </div>
                </div>
              </Card>
            ))}
          </div>
        </section>
      )}

      <ForensicTranscriptDrawer
        open={Boolean(traceTarget)}
        swarmConversationId={snap.swarm || snap.conversationId || ""}
        target={traceTarget}
        onClose={() => setTraceTarget(null)}
      />
    </div>
  );
}

type TraceTarget = { member: string; conversationId: string; model?: string; status?: string };
