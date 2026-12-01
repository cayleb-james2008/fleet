import { useEffect, useRef, useState } from "../hooks";
import {
  ArrowUpRight,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Image as ImageIcon,
  SkipBack,
  SkipForward,
  X,
} from "../icons";
import type { FrameAsset, NormalizedPlan, SwarmMember, SwarmSnapshot } from "../types";
import {
  Badge,
  Button,
  Card,
  StatusDot,
  cn,
  fmtElapsed,
  maskHome,
  memberLastTs,
  memberMeta,
  openOrCopyPath,
} from "../ui";
import { RANK_META, RankAvatar, RankBadge, inferRank } from "./RankAvatar";

function ProgressRing({
  done,
  running,
  blocked,
  total,
}: {
  done: number;
  running: number;
  blocked: number;
  total: number;
}) {
  if (total > 0 && done >= total) {
    return (
      <span
        aria-hidden="true"
        className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-ok-soft text-ok text-[12px] font-bold"
      >
        ✓
      </span>
    );
  }
  const sum = Math.max(1, total);
  const C = 43.98;
  let offset = 0;
  const segments = [
    { key: "done", val: done, stroke: "var(--ok, #16a34a)" },
    { key: "running", val: running, stroke: "var(--blue, #4f46e5)" },
    { key: "blocked", val: blocked, stroke: "var(--danger, #dc2626)" },
  ];
  return (
    <svg width="20" height="20" viewBox="0 0 18 18" className="shrink-0 -rotate-90" aria-hidden="true">
      <circle cx="9" cy="9" r="7" fill="none" stroke="var(--track)" strokeWidth="2.2" />
      {segments.map((seg) => {
        if (!seg.val) return null;
        const len = (seg.val / sum) * C;
        const el = (
          <circle
            key={seg.key}
            cx="9"
            cy="9"
            r="7"
            fill="none"
            stroke={seg.stroke}
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeDasharray={`${len.toFixed(2)} ${C.toFixed(2)}`}
            strokeDashoffset={(-offset).toFixed(2)}
          />
        );
        offset += len;
        return el;
      })}
    </svg>
  );
}

function frameUrl(swarmId: string, frame: FrameAsset): string {
  const version = frame.mtimeMs ? Math.round(frame.mtimeMs) : frame.seq || 0;
  return `/api/frame?conversationId=${encodeURIComponent(swarmId)}&path=${encodeURIComponent(frame.path)}&v=${version}`;
}

function formatFrameTime(frame: FrameAsset, messages: SwarmSnapshot["messages"]): string {
  let ms = Number(frame.mtimeMs) || 0;
  if (!ms && frame.seq && Array.isArray(messages)) {
    const match = messages.find((m) => m.seq === frame.seq);
    if (match?.ts) ms = match.ts;
    else if (match?.time) ms = Date.parse(match.time.replace(" ", "T")) || 0;
  }
  if (!ms) return frame.seq > 0 ? `#${frame.seq}` : "Live";
  return new Date(ms).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function frameCaption(frame: FrameAsset): string {
  if (frame.caption) return frame.caption;
  const base = frame.path.split("/").pop() || "capture";
  return base.replace(/\.[a-z]+$/i, "").replace(/[-_]+/g, " ");
}

export function ProgressArea({
  snap,
  plan,
  nowMs,
  onInspectUnit,
  onJumpToBoardSeq,
}: {
  snap: SwarmSnapshot;
  plan: NormalizedPlan | null;
  nowMs: number;
  onInspectUnit: (member: SwarmMember) => void;
  onJumpToBoardSeq: (seq: number, agent?: string) => void;
}) {
  const [tasksExpanded, setTasksExpanded] = useState(false);
  const [showWaitingStrip, setShowWaitingStrip] = useState(false);
  const [reelIndex, setReelIndex] = useState<number | null>(null);
  const [compareOpen, setCompareOpen] = useState(false);
  const [comparePct, setComparePct] = useState(50);
  const [dialogIdx, setDialogIdx] = useState<number>(0);
  const [dialogZoom, setDialogZoom] = useState(false);
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  const swarmId = snap.swarm || snap.conversationId || "";
  const frames = snap.frames || [];
  const messages = snap.messages || [];
  const allMembers = snap.members || [];
  const liveMembers = allMembers.filter((m) => !m.killed);
  const workingMembers = liveMembers.filter((m) => m.status === "working");
  const waitingMembers = liveMembers.filter((m) => m.status === "waiting");
  const memberByName = new Map(allMembers.map((m) => [m.name, m]));

  // Derive task counts uniformly from plan workstreams or roster members
  const workstreams = plan?.workstreams || [];
  const fallbackTasks =
    workstreams.length > 0
      ? workstreams.map((w) => {
          const st = String(w.status || "");
          return {
            id: w.id,
            title: w.title || w.id,
            owner: w.owner || "",
            status:
              st === "done" || st === "verified" || st === "completed"
                ? ("done" as const)
                : st === "blocked" || st === "failed"
                  ? ("blocked" as const)
                  : st === "running" || st === "in_progress"
                    ? ("running" as const)
                    : ("queued" as const),
            note: w.note || "",
          };
        })
      : Object.entries(plan?.tasks || {}).map(([owner, desc]) => {
          const m = memberByName.get(owner);
          const status =
            m?.killed
              ? ("done" as const)
              : m?.failure
                ? ("blocked" as const)
                : m?.status === "working"
                  ? ("running" as const)
                  : m && m.posts > 0
                    ? ("done" as const)
                    : ("queued" as const);
          return {
            id: owner,
            title: String(desc || owner),
            owner,
            status,
            note: m?.recentTools?.[0]?.summary || m?.activity || "",
          };
        });

  const doneTasks = fallbackTasks.filter((t) => t.status === "done");
  const runningTasks = fallbackTasks.filter((t) => t.status === "running");
  const blockedTasks = fallbackTasks.filter((t) => t.status === "blocked");
  const queuedTasks = fallbackTasks.filter((t) => t.status === "queued");
  const totalTaskCount = fallbackTasks.length || Math.max(0, liveMembers.length);
  const doneCount = fallbackTasks.length ? doneTasks.length : allMembers.filter((m) => m.killed || (m.posts > 0 && m.status === "waiting")).length;

  const activeFrameIdx = frames.length ? Math.min(frames.length - 1, Math.max(0, reelIndex ?? frames.length - 1)) : 0;
  const activeFrame = frames[activeFrameIdx];
  const latestFrame = frames.length ? frames[frames.length - 1] : undefined;

  useEffect(() => {
    setReelIndex(null);
    setCompareOpen(false);
    setDialogZoom(false);
    if (dialogRef.current?.open) dialogRef.current.close();
  }, [swarmId]);

  useEffect(() => {
    if (reelIndex !== null && reelIndex >= frames.length) {
      setReelIndex(null);
    }
  }, [frames.length, reelIndex]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog || "closedBy" in HTMLDialogElement.prototype) return;
    let pressedOutside = false;
    const isOutside = (e: PointerEvent) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    const onDown = (e: PointerEvent) => {
      pressedOutside = dialog.open && isOutside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && dialog.open && isOutside(e)) dialog.close();
      pressedOutside = false;
    };
    dialog.addEventListener("pointerdown", onDown);
    dialog.addEventListener("pointerup", onUp);
    return () => {
      dialog.removeEventListener("pointerdown", onDown);
      dialog.removeEventListener("pointerup", onUp);
    };
  }, []);

  const openLightbox = (idx: number) => {
    if (!frames.length) return;
    setDialogIdx(Math.min(frames.length - 1, Math.max(0, idx)));
    setDialogZoom(false);
    dialogRef.current?.showModal();
  };

  const stepDialog = (nextIdx: number) => {
    if (!frames.length) return;
    const clamped = Math.min(frames.length - 1, Math.max(0, nextIdx));
    setDialogIdx(clamped);
    setDialogZoom(false);
    setReelIndex(clamped === frames.length - 1 ? null : clamped);
  };

  const dialogFrame = frames[Math.min(Math.max(0, dialogIdx), Math.max(0, frames.length - 1))];

  return (
    <section aria-labelledby="progress-area-heading" className="space-y-2.5" data-testid="overview-progress-area">
      {/* 1. Circular Task Progress Summary Card + Expandable Task Disclosure */}
      <Card className="overflow-hidden" data-testid="progress-summary-card">
        <button
          type="button"
          data-testid="progress-tasks-toggle"
          aria-expanded={tasksExpanded}
          onClick={() => setTasksExpanded((v) => !v)}
          className="w-full px-3 py-2.5 flex items-center justify-between gap-2 text-left hover:bg-board fleet-tr cursor-pointer"
        >
          <div className="flex items-center gap-2 min-w-0 flex-1">
            <ProgressRing
              done={doneCount}
              running={runningTasks.length || workingMembers.length}
              blocked={blockedTasks.length}
              total={totalTaskCount}
            />
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 flex-wrap">
                <h2 id="progress-area-heading" className="text-[13px] font-semibold text-ink num">
                  {doneCount} of {totalTaskCount} tasks done
                </h2>
                {workingMembers.length > 0 && (
                  <Badge tone="info" className="num">
                    {workingMembers.length} active
                  </Badge>
                )}
                {blockedTasks.length > 0 && (
                  <Badge tone="danger" className="num">
                    {blockedTasks.length} blocked
                  </Badge>
                )}
                {frames.length > 0 && (
                  <Badge tone="neutral" className="num">
                    {frames.length} {frames.length === 1 ? "capture" : "captures"}
                  </Badge>
                )}
              </div>
              {plan?.goal && <p className="text-[12px] text-ink-2 truncate">{maskHome(plan.goal)}</p>}
            </div>
          </div>
          <span className="shrink-0 text-ink-3" aria-hidden="true">
            {tasksExpanded ? <ChevronUp /> : <ChevronDown />}
          </span>
        </button>

        {tasksExpanded && (
          <div className="border-t border-hairline bg-board px-3 py-2.5 space-y-2">
            {doneTasks.length > 0 ? (
              <ul className="space-y-1.5">
                {doneTasks.map((t) => {
                  const m = t.owner ? memberByName.get(t.owner) : undefined;
                  return (
                    <li key={t.id} className="row gap-2 text-[12px]">
                      <div className="flex items-center gap-2 min-w-0 flex-1">
                        <span className="text-ok font-bold shrink-0" aria-label="Done">
                          ✓
                        </span>
                        <span className="font-medium text-ink truncate">{maskHome(t.title)}</span>
                      </div>
                      {t.owner && (
                        <button
                          type="button"
                          onClick={() => (m ? onInspectUnit(m) : onJumpToBoardSeq(0, t.owner))}
                          className="inline-flex items-center gap-1 rounded-chip border border-hairline bg-surface px-1.5 py-0.5 text-[11px] text-ink-2 hover:border-blue cursor-pointer shrink-0"
                        >
                          <RankAvatar name={t.owner} role={m?.role} size={14} />
                          <span>@{t.owner}</span>
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="text-[12px] text-ink-2">No tasks completed yet.</p>
            )}

            {queuedTasks.length > 0 && (
              <div className="pt-1 border-t border-hairline space-y-1">
                <p className="t3 font-medium">Up next ({queuedTasks.length})</p>
                <ul className="space-y-1">
                  {queuedTasks.slice(0, 6).map((t) => (
                    <li key={t.id} className="row gap-2 text-[12px] text-ink-2">
                      <span className="truncate">{maskHome(t.title)}</span>
                      {t.owner && <span className="t3 shrink-0">@{t.owner}</span>}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </Card>

      {/* 2. Realtime Agent Task Progress List ("Running") */}
      {liveMembers.length > 0 && (
        <Card className="p-0 overflow-hidden divide-y divide-hairline" data-testid="overview-now-doing">
          <div className="px-3 py-1.5 bg-board row text-[12px] text-ink-2">
            <span className="font-semibold text-ink">Agent progress</span>
            <span className="t3 num">
              {workingMembers.length} active · {waitingMembers.length} waiting
            </span>
          </div>

          {workingMembers.length === 0 ? (
            <div className="px-3 py-2 text-[13px] text-ink-2">
              No active turns right now. Standing by on board updates.
            </div>
          ) : (
            workingMembers.map((m) => {
              const { isStalled } = memberMeta(m, nowMs);
              const lastTs = memberLastTs(m);
              const elapsed = lastTs > 0 ? fmtElapsed(lastTs, nowMs) : "";
              const toolHeadline =
                m.recentTools?.[0]?.summary ||
                m.activity ||
                m.thinkingHeading ||
                (m.steps > 0 ? `${m.steps} steps completed` : "Executing turn");
              const memberTask = fallbackTasks.find((t) => t.owner === m.name);
              const rank = inferRank(m.name, m.role);

              return (
                <button
                  key={m.name}
                  type="button"
                  data-testid={`now-doing-row-${m.name}`}
                  onClick={() => onInspectUnit(m)}
                  className="w-full px-3 py-2 text-left flex items-start justify-between gap-2.5 hover:bg-board fleet-tr cursor-pointer"
                >
                  <div className="flex items-start gap-2 min-w-0 flex-1">
                    <StatusDot state={isStalled ? "warn" : "working"} />
                    <RankAvatar name={m.name} role={m.role} rank={rank} size={20} />
                    <div className="min-w-0 flex-1 space-y-0.5">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="text-[13px] font-semibold text-ink shrink-0">@{m.name}</span>
                        <RankBadge name={m.name} role={m.role} rank={rank} />
                        {memberTask && (
                          <span className="text-[12px] text-ink-2 truncate max-w-[260px]">
                            {maskHome(memberTask.title)}
                          </span>
                        )}
                      </div>
                      <p className={cn("text-[12px] truncate", isStalled ? "text-warn" : "text-ink-2 fleet-shimmer-text")}>
                        {maskHome(toolHeadline)}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0 pt-0.5">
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
                className="row w-full min-h-[32px] py-1 text-left text-[12px] text-ink-2 hover:text-ink cursor-pointer"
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
                      onClick={() => onInspectUnit(m)}
                      className="inline-flex items-center gap-1.5 min-h-[30px] rounded-chip border border-hairline bg-surface px-2 py-1 text-[12px] text-ink hover:border-blue cursor-pointer"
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
      )}

      {/* 3. Realtime Screenshots Timeline Reel (Antigravity Progress Reel parity) */}
      {frames.length > 0 && activeFrame && latestFrame && (
        <Card className="p-3 space-y-2.5" data-testid="progress-reel">
          <div className="row flex-wrap gap-2">
            <div className="flex items-center gap-1.5 min-w-0">
              <ImageIcon className="h-3.5 w-3.5 text-info shrink-0" />
              <span className="text-[13px] font-semibold text-ink">Progress</span>
              <span className="t3 num">
                {activeFrame.agent ? `@${activeFrame.agent} · ` : ""}
                {formatFrameTime(activeFrame, messages)}
              </span>
            </div>
            <div className="f1 shrink-0">
              {frames.length >= 2 && (
                <Button
                  variant={compareOpen ? "secondary" : "outline"}
                  aria-pressed={compareOpen}
                  data-testid="progress-compare-toggle"
                  onClick={() => setCompareOpen((v) => !v)}
                >
                  {compareOpen ? "Hide compare" : "Compare with now"}
                </Button>
              )}
              <Button
                variant="ghost"
                aria-label="Open full timeline"
                data-testid="progress-reel-expand"
                onClick={() => openLightbox(activeFrameIdx)}
              >
                <ExternalLink />
                Expand
              </Button>
            </div>
          </div>

          {/* Stage Image (+ optional split compare against latest frame) */}
          <div className="relative bg-board border border-hairline rounded-card aspect-video overflow-hidden select-none">
            <img
              src={frameUrl(swarmId, latestFrame)}
              alt=""
              className="absolute inset-0 w-full h-full object-contain"
            />
            <button
              type="button"
              aria-label={`Expand ${frameCaption(activeFrame)}`}
              onClick={() => {
                if (!compareOpen) openLightbox(activeFrameIdx);
              }}
              className="relative block w-full h-full cursor-pointer border-0 bg-transparent p-0"
            >
              <img
                src={frameUrl(swarmId, activeFrame)}
                alt={frameCaption(activeFrame)}
                fetchPriority="high"
                style={compareOpen ? { clipPath: `inset(0 ${100 - comparePct}% 0 0)` } : undefined}
                className="w-full h-full object-contain bg-board"
              />
            </button>
            {compareOpen && (
              <>
                <div
                  aria-hidden="true"
                  style={{ left: `${comparePct}%` }}
                  className="pointer-events-none absolute inset-y-0 w-0.5 bg-blue"
                />
                <input
                  type="range"
                  min={0}
                  max={100}
                  value={comparePct}
                  aria-label="Compare then and now"
                  data-testid="progress-compare-slider"
                  onChange={(e) => setComparePct(Number(e.target.value))}
                  className="absolute inset-0 w-full h-full opacity-0 cursor-ew-resize"
                />
              </>
            )}
            <span className="absolute bottom-2 right-2 rounded-chip bg-[var(--ink-button)]/90 px-2 py-0.5 text-[11px] font-semibold text-[var(--ink-button-fg)] num">
              {activeFrameIdx === frames.length - 1 ? "Now" : `${activeFrameIdx + 1} / ${frames.length}`}
            </span>
          </div>

          <div className="row flex-wrap gap-2">
            <div className="min-w-0 flex-1">
              <p className="text-[13px] font-medium text-ink truncate" data-testid="progress-reel-caption">
                {maskHome(frameCaption(activeFrame))}
              </p>
              <p className="t3 num">
                {doneCount} of {totalTaskCount} tasks done
                {activeFrame.seq > 0 ? ` · #${activeFrame.seq}` : ""}
              </p>
            </div>
            <div className="f1 shrink-0">
              {activeFrame.seq > 0 && (
                <Button variant="ghost" className="num" onClick={() => onJumpToBoardSeq(activeFrame.seq)}>
                  #{activeFrame.seq}
                  <ArrowUpRight />
                </Button>
              )}
              <Button variant="outline" onClick={() => openOrCopyPath(activeFrame.path, activeFrame.path)}>
                <ExternalLink />
                Open file
              </Button>
            </div>
          </div>

          {frames.length > 1 && (
            <div className="space-y-1">
              <div className="relative flex items-center">
                <input
                  type="range"
                  min={0}
                  max={frames.length - 1}
                  step={1}
                  value={activeFrameIdx}
                  aria-label="Scrub through progress"
                  aria-valuetext={`${activeFrameIdx + 1} of ${frames.length}: ${frameCaption(activeFrame)}`}
                  data-testid="progress-reel-scrubber"
                  style={
                    {
                      "--attr-min": 0,
                      "--attr-max": Math.max(1, frames.length - 1),
                      "--control-value": activeFrameIdx,
                    } as Record<string, string | number>
                  }
                  onChange={(e) => {
                    const idx = Number(e.target.value);
                    setReelIndex(idx === frames.length - 1 ? null : idx);
                  }}
                  className="fleet-range"
                />
              </div>
              <div className="flex items-center justify-between gap-1 overflow-x-auto pb-0.5">
                {frames.map((frame, idx) => (
                  <button
                    key={frame.path}
                    type="button"
                    aria-label={`Jump to frame ${idx + 1}: ${frameCaption(frame)}`}
                    onClick={() => setReelIndex(idx === frames.length - 1 ? null : idx)}
                    className={cn(
                      "rounded-chip border px-1.5 py-0.5 text-[11px] font-medium num cursor-pointer shrink-0 fleet-tr",
                      idx === activeFrameIdx
                        ? "border-blue bg-blue-soft text-info"
                        : "border-hairline bg-board text-ink-3 hover:text-ink",
                    )}
                  >
                    {frame.agent ? `@${frame.agent.split("-")[0]} ` : ""}#{idx + 1}
                  </button>
                ))}
              </div>
            </div>
          )}
        </Card>
      )}

      {/* Native top-layer modal Lightbox (<dialog>) */}
      <dialog
        ref={dialogRef}
        {...({ closedby: "any" } as Record<string, string>)}
        aria-labelledby="progress-reel-dialog-title"
        className="fleet-reel-dialog"
        data-testid="progress-reel-dialog"
        onKeyDown={(e) => {
          if (e.key === "ArrowLeft") {
            e.preventDefault();
            stepDialog(dialogIdx - 1);
          } else if (e.key === "ArrowRight") {
            e.preventDefault();
            stepDialog(dialogIdx + 1);
          } else if (e.key === "Home") {
            e.preventDefault();
            stepDialog(0);
          } else if (e.key === "End") {
            e.preventDefault();
            stepDialog(frames.length - 1);
          }
        }}
      >
        {dialogFrame && (
          <>
            <div className="row px-4 py-2.5 border-b border-hairline bg-surface">
              <div className="flex items-center gap-2 min-w-0">
                <h1 id="progress-reel-dialog-title" className="text-[14px] font-semibold text-ink">
                  Progress · {dialogIdx === frames.length - 1 ? "Now" : `${dialogIdx + 1} / ${frames.length}`}
                </h1>
                <span className="t3 num">
                  {dialogFrame.agent ? `@${dialogFrame.agent} · ` : ""}
                  {formatFrameTime(dialogFrame, messages)}
                </span>
              </div>
              <form method="dialog">
                <Button variant="ghost" size="icon" aria-label="Close progress viewer" value="close">
                  <X />
                </Button>
              </form>
            </div>

            <div className="relative flex-1 min-h-0 bg-board flex items-center justify-center overflow-auto p-3">
              <button
                type="button"
                aria-label={dialogZoom ? "Zoom out screenshot" : "Zoom in screenshot"}
                onClick={() => setDialogZoom((z) => !z)}
                className="border-0 bg-transparent p-0 focus-visible:outline-2 focus-visible:outline-accent rounded-card"
              >
                <img
                  src={frameUrl(swarmId, dialogFrame)}
                  alt={frameCaption(dialogFrame)}
                  className={cn(
                    "rounded-card border border-hairline cursor-zoom-in transition-transform",
                    dialogZoom ? "max-w-none max-h-none cursor-zoom-out" : "max-w-full max-h-[62vh] object-contain",
                  )}
                />
              </button>
            </div>

            <div className="px-4 py-2.5 border-t border-hairline bg-surface space-y-2">
              <div className="row flex-wrap gap-2">
                <div className="min-w-0 flex-1">
                  <p className="text-[13px] font-medium text-ink truncate">{maskHome(frameCaption(dialogFrame))}</p>
                  <p className="t3 num">
                    {doneCount} of {totalTaskCount} tasks done ·{" "}
                    {RANK_META[inferRank(dialogFrame.agent || "unit")].label}
                  </p>
                </div>
                <div className="f1 shrink-0">
                  <Button variant="outline" disabled={dialogIdx <= 0} onClick={() => stepDialog(dialogIdx - 1)}>
                    <SkipBack />
                    Prev
                  </Button>
                  <Button
                    variant="outline"
                    disabled={dialogIdx >= frames.length - 1}
                    onClick={() => stepDialog(dialogIdx + 1)}
                  >
                    Next
                    <SkipForward />
                  </Button>
                  <Button variant="outline" onClick={() => openOrCopyPath(dialogFrame.path, dialogFrame.path)}>
                    <ExternalLink />
                    Open file
                  </Button>
                </div>
              </div>

              {frames.length > 1 && (
                <div className="flex items-center gap-2 overflow-x-auto py-1">
                  {frames.map((frame, idx) => (
                    <button
                      key={frame.path}
                      type="button"
                      onClick={() => stepDialog(idx)}
                      className={cn(
                        "relative h-12 w-20 shrink-0 overflow-hidden rounded-chip border cursor-pointer",
                        idx === dialogIdx ? "border-blue ring-2 ring-blue/40" : "border-hairline opacity-75 hover:opacity-100",
                      )}
                    >
                      <img src={frameUrl(swarmId, frame)} alt={frameCaption(frame)} className="h-full w-full object-cover" />
                      <span className="absolute bottom-0.5 right-0.5 rounded bg-surface/90 px-1 text-[10px] font-medium text-ink num">
                        {idx + 1}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </dialog>
    </section>
  );
}
