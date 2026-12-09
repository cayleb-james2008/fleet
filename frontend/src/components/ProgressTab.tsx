import { AlertCircle, CheckCircle2, ChevronDown, ChevronUp, Circle, Image as ImageIcon, Loader2, Maximize2, MessageSquare } from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { AgentDetailSheet } from "@/components/AgentDetailSheet";
import { FrameImage } from "@/components/FrameImage";
import { Pill } from "@/components/kibo-ui/pill";
import { ProgressCircle } from "@/components/ProgressCircle/ProgressCircle";
import { RankAvatar } from "@/components/RankAvatar";
import { AvatarStack } from "@/components/kibo-ui/avatar-stack";
import { Badge } from "@/components/ui/badge";
import { BorderTrail } from "@/components/ui/border-trail";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SlidingNumber } from "@/components/ui/sliding-number";
import { TextureButton } from "@/components/ui/texture-button";
import {
  deliverTeamNote,
  deriveNeedsInput,
  extractPlanGoal,
  extractTaskItems,
  formatRelativeTime,
  humanizeTaskStatus,
  maskHome,
} from "@/lib/humanize";
import * as preset from "@/motion";
import type { FrameAsset, SwarmSnapshot } from "@/types";

interface ProgressTabProps {
  snap: SwarmSnapshot;
  onRefresh: () => void;
  onOpenLightbox: (index: number) => void;
}

export function ProgressTab({ snap, onRefresh, onOpenLightbox }: ProgressTabProps) {
  const swarmId = snap.conversationId || snap.swarm || "";
  const goal = extractPlanGoal(snap);
  const tasks = extractTaskItems(snap);
  const needsInput = deriveNeedsInput(snap);
  const members = (snap.members || []).filter((m) => !m.killed);
  const workingMembers = members.filter((m) => m.status === "working");
  const frames: FrameAsset[] = snap.frames || [];

  const doneCount = tasks.filter((t) => t.status === "done").length;
  const totalCount = tasks.length;
  const pct = totalCount > 0 ? Math.round((doneCount / totalCount) * 100) : workingMembers.length > 0 ? 50 : 100;
  const allDone = totalCount > 0 && doneCount === totalCount && workingMembers.length === 0;
  const signal = snap.institutionalSignal;
  const overlaps = signal?.overlaps || [];
  const unverifiedDone = signal?.unverifiedDone || [];
  const boundaryFlags = signal?.boundaryFlags || [];
  const contract = signal?.contractProgress;
  const contractTotal = typeof contract?.total === "number" ? contract.total : 0;
  const contractPassed = typeof contract?.passed === "number" ? contract.passed : 0;
  const ledgerRows = typeof contract?.rows === "number" ? contract.rows : 0;
  const ledgerKept = typeof contract?.kept === "number" ? contract.kept : 0;
  const economics = snap.economics;
  const handsOff = snap.handsOff;
  const showAlignmentStrip = Boolean(signal || economics || handsOff || members.length > 0);

  const [tasksOpen, setTasksOpen] = useState(false);
  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({});
  const [sendingId, setSendingId] = useState<string | null>(null);
  const [reelIndex, setReelIndex] = useState<number | null>(null);
  const [compareOpen, setCompareOpen] = useState(false);
  const [compareSplit, setCompareSplit] = useState(50);

  useEffect(() => {
    setReelIndex(null);
    setCompareOpen(false);
  }, [swarmId]);

  const activeIdx =
    frames.length > 0
      ? Math.min(frames.length - 1, Math.max(0, reelIndex ?? frames.length - 1))
      : 0;
  const activeFrame = frames[activeIdx];
  const latestFrame = frames.length > 0 ? frames[frames.length - 1] : undefined;
  const baselineFrame = frames.length > 1 ? frames[0] : activeFrame;

  const handleReplySubmit = async (e: FormEvent, itemId: string, convId: string, agent: string) => {
    e.preventDefault();
    const text = (replyDrafts[itemId] || "").trim();
    if (!text || sendingId) return;
    setSendingId(itemId);
    try {
      const result = await deliverTeamNote({
        swarmId,
        targetConvId: convId,
        targetAgent: agent,
        text,
        canSendMessage: snap.capabilities?.canSendMessage,
      });
      setReplyDrafts((prev) => ({ ...prev, [itemId]: "" }));
      toast.success(result === "copied" ? `Copied reply for ${agent}` : `Reply sent to ${agent}`);
      onRefresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not send reply");
    } finally {
      setSendingId(null);
    }
  };

  const formatFrameWhen = (f: FrameAsset | undefined) => {
    if (!f) return "";
    if (f.seq > 0) {
      const m = (snap.messages || []).find((msg) => msg.seq === f.seq);
      if (m?.ts) return formatRelativeTime(m.ts);
      if (m?.time) return m.time;
    }
    return f.mtimeMs ? formatRelativeTime(f.mtimeMs) : "";
  };

  return (
    <div className="space-y-3" data-testid="progress-tab-content">
      {/* 1. Conditional Needs Your Call — only rendered when an agent genuinely asks or blocks */}
      {needsInput.length > 0 && (
        <section
          aria-label="Needs your input"
          data-testid="needs-input-card"
          className="rounded-card border border-warning/40 bg-warning/8 p-3.5 space-y-3"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <MessageSquare className="size-4 shrink-0 text-warning-foreground" strokeWidth={1.5} />
              <h2 className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
                Needs your call
              </h2>
            </div>
            <Badge variant="warning" className="font-mono tabular-nums">
              {needsInput.length}
            </Badge>
          </div>

          <div className="divide-y divide-hairline">
            {needsInput.slice(0, 3).map((item) => {
              const draft = replyDrafts[item.id] || "";
              const isSending = sendingId === item.id;
              return (
                <div
                  key={item.id}
                  className="py-3 first:pt-0 last:pb-0 space-y-2.5"
                >
                  <div className="flex items-start gap-2.5">
                    <RankAvatar name={item.agent} size={26} />
                    <div className="min-w-0 flex-1">
                      <p className="text-[13px] font-medium text-ink">{item.agent}</p>
                      <p className="mt-0.5 max-w-[65ch] text-[14px] leading-snug text-ink-2">
                        {item.summary}
                      </p>
                    </div>
                  </div>
                  <form
                    onSubmit={(e) => handleReplySubmit(e, item.id, item.conversationId, item.agent)}
                    className="flex items-center gap-2"
                  >
                    <Input
                      value={draft}
                      onChange={(e) => setReplyDrafts((p) => ({ ...p, [item.id]: e.target.value }))}
                      placeholder="Type your answer..."
                      aria-label={`Reply to ${item.agent}`}
                      disabled={isSending}
                      className="flex-1"
                    />
                    <TextureButton
                      type="submit"
                      variant="primary"
                      size="sm"
                      disabled={!draft.trim() || isSending}
                      className="w-auto shrink-0 active:translate-y-px active:scale-[0.97]"
                    >
                      {isSending ? "Sending…" : "Reply"}
                    </TextureButton>
                  </form>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* 2. Goal & Task Progress Hero */}
      <section
        aria-labelledby="progress-goal-heading"
        data-testid="progress-hero"
        className="rounded-card border border-hairline bg-surface shadow-card overflow-hidden"
      >
        <button
          type="button"
          data-testid="progress-tasks-toggle"
          aria-expanded={tasksOpen}
          onClick={() => setTasksOpen((v) => !v)}
          className="fleet-tr flex w-full cursor-pointer items-center justify-between gap-3 p-3.5 text-left hover:bg-board focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
        >
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <ProgressCircle
              value={pct}
              radius={25}
              strokeWidth={5}
              variant={needsInput.length > 0 ? "warning" : allDone ? "success" : "default"}
            >
              <span className="font-mono text-[12px] font-medium text-ink tabular-nums">
                <SlidingNumber value={pct} />
              </span>
            </ProgressCircle>

            <div className="min-w-0 flex-1 space-y-1">
              <h2 id="progress-goal-heading" className="line-clamp-2 max-w-[65ch] text-[15px] font-medium leading-snug tracking-[-0.02em] text-balance text-ink">
                {goal || "Working on your goal"}
              </h2>
              <div className="flex items-center gap-2.5 flex-wrap">
                {totalCount > 0 ? (
                  <span className="inline-flex items-center gap-1 text-[12px] text-ink-2 tabular-nums">
                    <span className="font-mono tabular-nums">
                      <SlidingNumber value={doneCount} />
                    </span>
                    <span>of</span>
                    <span className="font-mono tabular-nums">
                      <SlidingNumber value={totalCount} />
                    </span>
                    <span>steps done</span>
                  </span>
                ) : (
                  <span className="text-[12px] text-ink-2 tabular-nums">
                    {workingMembers.length > 0 ? `${workingMembers.length} active right now` : "Ready"}
                  </span>
                )}
                {members.length > 0 && (
                  <AvatarStack size={20}>
                    {members.slice(0, 4).map((m) => (
                      <div key={m.name} className="grid size-full place-items-center bg-board">
                        <RankAvatar name={m.name} role={m.role} size={18} />
                      </div>
                    ))}
                  </AvatarStack>
                )}
              </div>
            </div>
          </div>

          <span className="shrink-0 text-icon" aria-hidden="true">
            {tasksOpen ? <ChevronUp className="size-4" strokeWidth={1.5} /> : <ChevronDown className="size-4" strokeWidth={1.5} />}
          </span>
        </button>

        {showAlignmentStrip && (
          <div
            data-testid="progress-alignment-strip"
            className="flex flex-wrap items-center gap-1.5 border-t border-hairline px-3.5 py-2"
          >
            {contractTotal > 0 ? (
              <Pill variant={contractPassed === contractTotal ? "success" : "secondary"} className="tabular-nums">
                <span>
                  Checks {contractPassed}/{contractTotal}
                </span>
              </Pill>
            ) : ledgerRows > 0 ? (
              <Pill variant="secondary" className="tabular-nums">
                <span>
                  Ledger {ledgerKept}/{ledgerRows} kept
                </span>
              </Pill>
            ) : null}
            <Pill variant={overlaps.length > 0 ? "warning" : "success"} className="tabular-nums">
              <span>{overlaps.length > 0 ? `Overlap (${overlaps.length})` : "No overlaps"}</span>
            </Pill>
            <Pill
              variant={
                unverifiedDone.length > 0
                  ? "warning"
                  : snap.gateReadiness?.state === "ready"
                    ? "success"
                    : "secondary"
              }
              className="tabular-nums"
            >
              <span>
                {unverifiedDone.length > 0
                  ? `Waiting cold check (${unverifiedDone.length})`
                  : snap.gateReadiness?.state === "ready"
                    ? "Cold-checked"
                    : "Cold check idle"}
              </span>
            </Pill>
            {economics && (
              <Pill variant="secondary" className="tabular-nums">
                <span>
                  {economics.costPerVerifiedUsd != null
                    ? `$${economics.costPerVerifiedUsd.toFixed(2)} / verified`
                    : `${economics.verifiedCount} verified`}
                </span>
              </Pill>
            )}
            {handsOff && (
              <Pill variant="secondary" className="tabular-nums">
                <span>{`Hands-off ${Math.round((handsOff.exceptionOnlyRatio || 0) * 100)}%`}</span>
              </Pill>
            )}
            {boundaryFlags.length > 0 && (
              <Pill variant="warning" className="tabular-nums">
                <span>Boundary alert ({boundaryFlags.length})</span>
              </Pill>
            )}
          </div>
        )}

        {tasksOpen && (
          <motion.div
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={preset.reveal}
            data-testid="progress-tasks-list"
            className="border-t border-hairline bg-board px-3.5 py-2.5"
          >
            {tasks.length > 0 ? (
              <ul className="space-y-2">
                {tasks.map((task) => {
                  const Icon =
                    task.status === "done"
                      ? CheckCircle2
                      : task.status === "blocked"
                        ? AlertCircle
                        : task.status === "running"
                          ? Loader2
                          : Circle;
                  const iconColor =
                    task.status === "done"
                      ? "text-success-foreground"
                      : task.status === "blocked"
                        ? "text-warning-foreground"
                        : task.status === "running"
                          ? "text-info-foreground"
                          : "text-icon";
                  return (
                    <li key={task.id} className="flex items-center justify-between gap-2 text-[14px]">
                      <div className="flex min-w-0 flex-1 items-center gap-2">
                        <Icon className={`size-4 shrink-0 ${iconColor}`} strokeWidth={1.5} />
                        <span className="truncate text-ink">{task.title}</span>
                      </div>
                      <span className="shrink-0 text-[12px] text-ink-2">
                        {humanizeTaskStatus(task.status)}
                      </span>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="text-[13px] text-ink-2">Steps will appear here as the team updates the plan.</p>
            )}
          </motion.div>
        )}
      </section>

      {/* 3. Happening Now — Realtime Agents (BorderTrail strictly when work is running) */}
      <section
        aria-labelledby="happening-now-heading"
        data-testid="live-agents-card"
        className="relative overflow-hidden rounded-card border border-hairline bg-surface shadow-card"
      >
        {workingMembers.length > 0 && <BorderTrail size={60} />}
        <div className="flex items-center justify-between border-b border-hairline bg-board px-3.5 py-2">
          <h2 id="happening-now-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
            Happening now
          </h2>
          <span className="font-mono text-[12px] text-ink-2 tabular-nums">
            {workingMembers.length > 0 ? `${workingMembers.length} active` : "Standing by"}
          </span>
        </div>

        <div className="p-1.5">
          {workingMembers.length > 0 ? (
            <div className="divide-y divide-hairline">
              {workingMembers.map((m) => (
                <AgentDetailSheet
                  key={m.name}
                  member={m}
                  swarmId={swarmId}
                  canSendMessage={snap.capabilities?.canSendMessage}
                  messages={snap.messages || []}
                  onNoteSent={onRefresh}
                />
              ))}
            </div>
          ) : members.length > 0 ? (
            <div className="space-y-1 p-1.5">
              <p className="px-1.5 py-1 text-[13px] text-ink-2">
                All caught up, ready for your next goal in chat.
              </p>
              <AgentDetailSheet
                member={members[0]}
                swarmId={swarmId}
                canSendMessage={snap.capabilities?.canSendMessage}
                messages={snap.messages || []}
                onNoteSent={onRefresh}
              />
            </div>
          ) : (
            <p className="p-3 text-[13px] text-ink-2">Waiting for agents to join this session.</p>
          )}
        </div>
      </section>

      {/* 4. Visual Progress — Realtime Screenshots Timeline */}
      {frames.length > 0 && activeFrame && latestFrame && (
        <section
          aria-labelledby="visual-progress-heading"
          data-testid="progress-reel"
          className="rounded-card border border-hairline bg-surface p-3.5 shadow-card space-y-2.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <ImageIcon className="size-4 shrink-0 text-info-foreground" strokeWidth={1.5} />
              <h2 id="visual-progress-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
                Visual progress
              </h2>
              {formatFrameWhen(activeFrame) && (
                <span className="font-mono text-[12px] text-ink-3 tabular-nums">
                  {formatFrameWhen(activeFrame)}
                </span>
              )}
            </div>

            <div className="flex shrink-0 items-center gap-1.5">
              {frames.length >= 2 && (
                <Button
                  variant={compareOpen ? "secondary" : "outline"}
                  size="sm"
                  aria-pressed={compareOpen}
                  data-testid="progress-compare-toggle"
                  className="fleet-press"
                  onClick={() => setCompareOpen((v) => !v)}
                >
                  {compareOpen ? "Hide compare" : "Compare"}
                </Button>
              )}
              <Button
                variant="ghost"
                size="sm"
                aria-label="Open full viewer"
                data-testid="progress-reel-expand"
                className="fleet-press"
                onClick={() => onOpenLightbox(activeIdx)}
              >
                <Maximize2 className="size-3.5" strokeWidth={1.5} />
                <span>Expand</span>
              </Button>
            </div>
          </div>

          {compareOpen && baselineFrame && latestFrame ? (
            <div className="space-y-2" data-testid="progress-compare-view">
              <div className="relative aspect-[16/10] w-full overflow-hidden rounded-md bg-board">
                <FrameImage
                  swarmId={swarmId}
                  path={baselineFrame.path}
                  version={baselineFrame.mtimeMs || baselineFrame.seq}
                  alt="Earlier screenshot"
                  priority="high"
                  className="absolute inset-0 size-full"
                  imgClassName="size-full object-contain"
                />
                <div
                  className="absolute inset-0 overflow-hidden"
                  style={{ clipPath: `inset(0 ${100 - compareSplit}% 0 0)` }}
                >
                  <FrameImage
                    swarmId={swarmId}
                    path={latestFrame.path}
                    version={latestFrame.mtimeMs || latestFrame.seq}
                    alt="Latest screenshot"
                    priority="high"
                    className="size-full bg-board"
                    imgClassName="size-full object-contain bg-board"
                  />
                </div>
                <span className="absolute left-2 top-2 rounded-chip border border-hairline bg-surface/95 px-2 py-0.5 text-[12px] font-medium text-ink">
                  Earlier
                </span>
                <span className="absolute right-2 top-2 rounded-chip bg-ink-button px-2 py-0.5 text-[12px] font-medium text-ink-button-fg">
                  Now
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={100}
                value={compareSplit}
                aria-label="Compare earlier and latest screenshot"
                onChange={(e) => setCompareSplit(Number(e.target.value))}
                className="fleet-range"
              />
            </div>
          ) : (
            <div className="group relative aspect-[16/10] w-full overflow-hidden rounded-md bg-board">
              <FrameImage
                swarmId={swarmId}
                path={activeFrame.path}
                version={activeFrame.mtimeMs || activeFrame.seq}
                alt={maskHome(activeFrame.caption || "Live progress screenshot")}
                actionLabel={`Open viewer for ${maskHome(activeFrame.caption || "live progress screenshot")}`}
                priority="high"
                testId="progress-live-preview-img"
                className="size-full rounded-md"
                imgClassName="size-full object-contain"
                onClick={() => onOpenLightbox(activeIdx)}
              />
              {activeIdx === frames.length - 1 && (
                <span className="pointer-events-none absolute bottom-2 right-2 rounded-chip bg-ink-button px-2 py-0.5 text-[12px] font-medium text-ink-button-fg">
                  Latest
                </span>
              )}
            </div>
          )}

          <div className="flex items-center justify-between gap-2 text-[13px]">
            <p className="min-w-0 flex-1 truncate font-medium text-ink">
              {maskHome(activeFrame.caption || activeFrame.path.split("/").pop() || "Screenshot")}
            </p>
            <span className="shrink-0 font-mono text-[12px] text-ink-3 tabular-nums">
              {activeIdx + 1} / {frames.length}
            </span>
          </div>

          {frames.length >= 2 && (
            <input
              type="range"
              min={0}
              max={frames.length - 1}
              step={1}
              value={activeIdx}
              aria-label="Scrub visual progress screenshots"
              data-testid="progress-reel-scrubber"
              onChange={(e) => {
                const idx = Number(e.target.value);
                setCompareOpen(false);
                setReelIndex(idx === frames.length - 1 ? null : idx);
              }}
              className="fleet-range"
            />
          )}
        </section>
      )}
    </div>
  );
}
