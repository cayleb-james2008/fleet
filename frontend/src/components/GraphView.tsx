import { useEffect, useMemo, useState } from "../hooks";
import {
  ArrowUpRight,
  ChevronDown,
  FileCode2,
  GitBranch,
  Pause,
  Play,
  Shield,
} from "../icons";
import type { BoardMessage, SwarmMember, SwarmSnapshot } from "../types";
import {
  Badge,
  Button,
  Card,
  ForensicTranscriptDrawer,
  Pill,
  StatusDot,
  type TraceTarget,
  cn,
  maskHome,
  memberMeta,
  normalizePlan,
  useNowMs,
} from "../ui";
import { BastionGate, RANK_META, RankAvatar, RankBadge, inferRank } from "./RankAvatar";

const WS_TONE: Record<string, "success" | "info" | "danger" | "neutral"> = {
  done: "success",
  verified: "success",
  running: "info",
  blocked: "danger",
};

function edgeStroke(state: "working" | "done" | "blocked" | "idle"): string {
  if (state === "working") return "var(--blue)";
  if (state === "done") return "var(--green)";
  if (state === "blocked") return "var(--red)";
  return "var(--line-strong)";
}

export function GraphView({
  snap,
  onJumpToBoardSeq,
}: {
  snap: SwarmSnapshot;
  onJumpToBoardSeq: (seq: number, agent?: string) => void;
}) {
  const [mode, setMode] = useState<"hierarchy" | "mentions">("hierarchy");
  const [filter, setFilter] = useState("");
  const [cursorIdx, setCursorIdx] = useState<number>(-1);
  const [playing, setPlaying] = useState(false);
  const [traceTarget, setTraceTarget] = useState<TraceTarget | null>(null);
  const nowMs = useNowMs();

  const members = snap.members || [];
  const plan = normalizePlan(snap.plan);
  const memberByName = useMemo(() => new Map(members.map((m) => [m.name, m])), [members]);
  const swarmId = snap.swarm || snap.conversationId || "";

  useEffect(() => {
    setTraceTarget(null);
  }, [swarmId]);

  const timeline = useMemo<BoardMessage[]>(() => {
    return (snap.messages || []).filter((m) => !m.control && m.mentions.length > 0);
  }, [snap.messages]);

  const effectiveIdx =
    cursorIdx >= 0 && timeline.length > 0 ? Math.min(cursorIdx, timeline.length - 1) : -1;

  useEffect(() => {
    if (!playing || timeline.length === 0) return;
    const id = window.setInterval(() => {
      setCursorIdx((i) => {
        const next = i < 0 ? 0 : i + 1;
        if (next >= timeline.length) {
          setPlaying(false);
          return timeline.length - 1;
        }
        return next;
      });
    }, 650);
    return () => window.clearInterval(id);
  }, [playing, timeline.length]);

  const visibleMessages = useMemo(
    () => (effectiveIdx >= 0 ? timeline.slice(0, effectiveIdx + 1) : timeline),
    [timeline, effectiveIdx],
  );
  const activeMsg = effectiveIdx >= 0 ? timeline[effectiveIdx] : null;

  const { nodes, edges } = useMemo(() => {
    const counts = new Map<string, number>();
    const posts = new Map<string, number>();
    for (const m of members) posts.set(m.name, m.posts);
    for (const msg of visibleMessages) {
      for (const target of msg.mentions) {
        const key = `${msg.agent}->${target}`;
        counts.set(key, (counts.get(key) || 0) + 1);
        if (!posts.has(msg.agent)) posts.set(msg.agent, 1);
        if (!posts.has(target)) posts.set(target, 0);
      }
    }
    const edgeList = Array.from(counts.entries())
      .map(([k, count]) => {
        const [from, to] = k.split("->");
        return { from, to, count };
      })
      .sort((a, b) => b.count - a.count);

    const nodeList = Array.from(posts.keys()).sort(
      (a, b) => (posts.get(b) || 0) - (posts.get(a) || 0) || a.localeCompare(b),
    );
    return { nodes: nodeList, edges: edgeList };
  }, [members, visibleMessages]);

  const visibleEdges = useMemo(
    () => (filter ? edges.filter((e) => e.from === filter || e.to === filter) : edges),
    [edges, filter],
  );

  const commander =
    members.find((m) => !m.killed && (m.role === "coordinator" || inferRank(m.name, m.role) === "commander")) ||
    members.find((m) => m.role === "coordinator") ||
    null;

  const sentinels = useMemo(
    () => members.filter((m) => m.name !== commander?.name && inferRank(m.name, m.role) === "sentinel"),
    [members, commander?.name],
  );

  const nonSentinelWorkers = useMemo(
    () => members.filter((m) => m.name !== commander?.name && inferRank(m.name, m.role) !== "sentinel"),
    [members, commander?.name],
  );

  const workstreamNodes = useMemo(() => {
    if (plan && plan.workstreams.length > 0) {
      return plan.workstreams.map((ws) => {
        const owner = ws.owner ? memberByName.get(ws.owner) : undefined;
        const { isStalled } = memberMeta(owner, nowMs);
        const edgeState: "working" | "done" | "blocked" | "idle" =
          ws.status === "blocked" || isStalled || owner?.failure
            ? "blocked"
            : ws.status === "done" || ws.status === "verified"
              ? "done"
              : ws.status === "running" || owner?.status === "working"
                ? "working"
                : "idle";
        return {
          id: ws.id,
          title: ws.title || ws.id,
          status: ws.status,
          note: ws.note || "",
          ownerName: ws.owner || "unassigned",
          ownerMember: owner,
          edgeState,
        };
      });
    }
    return nonSentinelWorkers.map((m) => {
      const { isStalled } = memberMeta(m, nowMs);
      const edgeState: "working" | "done" | "blocked" | "idle" =
        m.failure || isStalled
          ? "blocked"
          : m.status === "working"
            ? "working"
            : m.posts > 0
              ? "done"
              : "idle";
      return {
        id: m.name,
        title: m.thinkingHeading || m.recentTools?.[0]?.summary || `${RANK_META[inferRank(m.name, m.role)].label} lane`,
        status: m.status,
        note: m.model || "",
        ownerName: m.name,
        ownerMember: m,
        edgeState,
      };
    });
  }, [plan, memberByName, nonSentinelWorkers, nowMs]);

  const inspectUnit = (m?: SwarmMember, fallbackName?: string) => {
    if (m?.conversation_id) {
      setTraceTarget({ member: m.name, conversationId: m.conversation_id, model: m.model, status: m.status });
      return;
    }
    const targetName = m?.name || fallbackName;
    if (targetName) {
      onJumpToBoardSeq(m?.lastPostSeq || 0, targetName);
    }
  };

  if (members.length === 0 && nodes.length === 0) {
    return (
      <Card className="p-4 text-[14px] text-ink-2 bg-board" data-testid="graph-empty">
        No command units or board mentions yet.
      </Card>
    );
  }

  return (
    <div className="space-y-3" data-testid="graph-view">
      <div className="row flex-wrap gap-2">
        <div className="f1 gap-2">
          <GitBranch className="h-4 w-4 text-info" />
          <h2 className="h2">Command graph</h2>
          <span className="t3 num">
            {members.filter((m) => !m.killed).length} active units · {edges.length} mention edges
          </span>
        </div>
        <div className="wrap gap-1">
          <Pill active={mode === "hierarchy"} data-testid="graph-mode-hierarchy" onClick={() => setMode("hierarchy")}>
            Command hierarchy
          </Pill>
          <Pill active={mode === "mentions"} data-testid="graph-mode-mentions" onClick={() => setMode("mentions")}>
            @Mention flow ({edges.length})
          </Pill>
        </div>
      </div>

      {mode === "hierarchy" ? (
        <div className="space-y-2" data-testid="graph-hierarchy-view">
          <Card className="p-3 bg-surface">
            <div className="flex flex-col items-center text-center gap-2">
              <div className="flex flex-wrap items-center justify-center gap-3">
                <BastionGate className="w-[104px] h-[64px]" />
                {commander ? (
                  <div className="flex items-center gap-3 rounded-card border border-hairline bg-board px-3 py-2 text-left">
                    <RankAvatar name={commander.name} role={commander.role} rank="commander" size={38} />
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-1.5">
                        <StatusDot state={commander.failure ? "danger" : commander.status} />
                        <span className="text-[14px] font-semibold text-ink">@{commander.name}</span>
                        <RankBadge name={commander.name} role={commander.role} rank="commander" />
                      </div>
                      <p className="t3 mono num">
                        {commander.steps} steps · {commander.posts} posts{commander.model ? ` (${commander.model})` : ""}
                      </p>
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      data-testid={`graph-node-${commander.name}`}
                      aria-label={`Inspect @${commander.name}`}
                      onClick={() => inspectUnit(commander)}
                    >
                      <FileCode2 />
                    </Button>
                  </div>
                ) : (
                  <div className="rounded-card border border-hairline bg-board px-3 py-2 text-left">
                    <span className="text-[13px] font-semibold text-ink">Bastion Command</span>
                    <p className="t3">No active commander assigned</p>
                  </div>
                )}
              </div>
            </div>
          </Card>

          {workstreamNodes.length > 0 && (
            <div className="h-7 flex items-center justify-center" aria-hidden="true">
              <svg viewBox="0 0 600 28" className="w-full max-w-[680px] h-7">
                <line x1="300" y1="0" x2="300" y2="12" stroke="var(--line-strong)" strokeWidth="1.5" />
                {workstreamNodes.map((ws, idx) => {
                  const n = workstreamNodes.length;
                  const targetX = n === 1 ? 300 : 60 + (480 * idx) / Math.max(1, n - 1);
                  const stroke = edgeStroke(ws.edgeState);
                  return (
                    <path
                      key={ws.id}
                      d={`M 300 12 L ${targetX} 12 L ${targetX} 28`}
                      fill="none"
                      stroke={stroke}
                      strokeWidth="1.75"
                      className={ws.edgeState === "working" ? "fleet-edge-flow" : undefined}
                    />
                  );
                })}
              </svg>
            </div>
          )}

          {workstreamNodes.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2" data-testid="graph-workstream-tier">
              {workstreamNodes.map((ws) => {
                const m = ws.ownerMember;
                const rank = m ? inferRank(m.name, m.role) : inferRank(ws.ownerName);
                return (
                  <Card key={ws.id} className="p-3 space-y-2 min-w-0">
                    <div className="row gap-2 min-w-0">
                      <div className="flex items-center gap-2 min-w-0">
                        <RankAvatar name={ws.ownerName} role={m?.role} rank={rank} size={28} />
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <StatusDot state={ws.edgeState === "blocked" ? "danger" : m?.status || "waiting"} />
                            <span className="text-[13px] font-semibold text-ink truncate">@{ws.ownerName}</span>
                          </div>
                          <span className="t3">{RANK_META[rank].label}</span>
                        </div>
                      </div>
                      <div className="f1 shrink-0">
                        <Badge tone={WS_TONE[ws.status] || "neutral"}>{ws.status}</Badge>
                        <Button
                          variant="ghost"
                          size="icon"
                          data-testid={`graph-workstream-${ws.id}`}
                          aria-label={`Inspect @${ws.ownerName}`}
                          onClick={() => inspectUnit(m, ws.ownerName)}
                        >
                          <FileCode2 />
                        </Button>
                      </div>
                    </div>
                    <p className="text-[13px] font-medium text-ink line-clamp-2">{ws.title}</p>
                    {ws.note && <p className="t3 truncate">{maskHome(ws.note)}</p>}
                  </Card>
                );
              })}
            </div>
          )}

          {(sentinels.length > 0 || snap.gateReadiness) && (
            <div className="h-7 flex items-center justify-center" aria-hidden="true">
              <svg viewBox="0 0 360 28" className="w-full max-w-[440px] h-7">
                <path
                  d="M 90 0 L 90 12 L 270 12 L 270 0 M 180 12 L 180 28"
                  fill="none"
                  stroke={
                    snap.gateReadiness?.state === "ready"
                      ? "var(--green)"
                      : snap.gateReadiness?.state === "blocked"
                        ? "var(--red)"
                        : "var(--line-strong)"
                  }
                  strokeWidth="1.75"
                />
              </svg>
            </div>
          )}

          <Card className="p-3 bg-board space-y-2" data-testid="graph-sentinel-tier">
            <div className="row flex-wrap gap-2">
              <div className="f1 gap-2">
                <Shield className="h-4 w-4 text-info" />
                <span className="text-[13px] font-semibold text-ink">Sentinel Verification Gate</span>
              </div>
              {snap.gateReadiness && (
                <Badge
                  tone={
                    snap.gateReadiness.state === "ready"
                      ? "success"
                      : snap.gateReadiness.state === "blocked"
                        ? "danger"
                        : "info"
                  }
                >
                  {snap.gateReadiness.state}
                </Badge>
              )}
            </div>
            {sentinels.length === 0 ? (
              <p className="t3">
                {snap.gateReadiness?.nextAction?.label || "Add a Sentinel (verifier/auditor) unit to visualize cold review checks."}
              </p>
            ) : (
              <div className="wrap gap-2">
                {sentinels.map((s) => (
                  <button
                    key={s.name}
                    type="button"
                    data-testid={`graph-node-${s.name}`}
                    onClick={() => inspectUnit(s)}
                    className="inline-flex items-center gap-2 rounded-chip border border-hairline bg-surface px-2.5 py-1.5 hover:border-blue fleet-tr cursor-pointer"
                  >
                    <RankAvatar name={s.name} role={s.role} rank="sentinel" size={24} />
                    <StatusDot state={s.failure ? "danger" : s.status} />
                    <span className="text-[13px] font-semibold text-ink">@{s.name}</span>
                    <span className="t3 num">{s.posts} posts</span>
                    <FileCode2 className="h-3.5 w-3.5 text-ink-3" />
                  </button>
                ))}
              </div>
            )}
          </Card>
        </div>
      ) : (
        <div className="space-y-3" data-testid="graph-mentions-view">
          {timeline.length > 0 && (
            <Card className="p-2.5 space-y-1.5" data-testid="graph-replay-bar">
              <div className="row flex-wrap gap-1.5">
                <div className="f1">
                  <Button
                    variant={playing ? "secondary" : "primary"}
                    aria-label={playing ? "Pause mention replay" : "Play mention replay"}
                    onClick={() => {
                      if (playing) setPlaying(false);
                      else {
                        if (effectiveIdx < 0 || effectiveIdx >= timeline.length - 1) setCursorIdx(0);
                        setPlaying(true);
                      }
                    }}
                  >
                    {playing ? <Pause /> : <Play />}
                    {playing ? "Pause" : "Replay"}
                  </Button>
                  <Button
                    size="icon"
                    aria-label="Previous mention step"
                    disabled={timeline.length === 0}
                    onClick={() => {
                      setPlaying(false);
                      setCursorIdx((i) => (i <= 0 ? 0 : i - 1));
                    }}
                  >
                    <ChevronDown className="rotate-90" />
                  </Button>
                  <Button
                    size="icon"
                    aria-label="Next mention step"
                    disabled={timeline.length === 0}
                    onClick={() => {
                      setPlaying(false);
                      setCursorIdx((i) => (i < 0 ? 0 : Math.min(timeline.length - 1, i + 1)));
                    }}
                  >
                    <ChevronDown className="-rotate-90" />
                  </Button>
                  <Button
                    variant="ghost"
                    disabled={effectiveIdx < 0 && !playing}
                    onClick={() => {
                      setPlaying(false);
                      setCursorIdx(-1);
                    }}
                  >
                    All ({timeline.length})
                  </Button>
                </div>
                <span className="t3 num">
                  {effectiveIdx >= 0 ? `Step ${effectiveIdx + 1}/${timeline.length}` : `${timeline.length} routed posts`}
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={Math.max(0, timeline.length - 1)}
                value={effectiveIdx >= 0 ? effectiveIdx : timeline.length - 1}
                aria-label="Mention replay timeline"
                onChange={(e) => {
                  setPlaying(false);
                  setCursorIdx(Number(e.target.value));
                }}
                className="w-full cursor-pointer"
              />
              {activeMsg && (
                <div className="row flex-wrap rounded-chip bg-board px-2 py-1 text-[12px]">
                  <span className="truncate min-w-0 text-ink">
                    <span className="font-semibold">@{activeMsg.agent}</span> {"->"}{" "}
                    {activeMsg.mentions.map((t) => `@${t}`).join(", ")}: {maskHome(activeMsg.text.replace(/\s+/g, " ").slice(0, 72))}
                  </span>
                  <Button variant="ghost" onClick={() => onJumpToBoardSeq(activeMsg.seq)} className="shrink-0 num">
                    #{activeMsg.seq}
                    <ArrowUpRight />
                  </Button>
                </div>
              )}
            </Card>
          )}

          <div className="wrap gap-1.5" role="group" aria-label="Filter mention edges by unit">
            <Pill active={!filter} onClick={() => setFilter("")}>All ({nodes.length})</Pill>
            {nodes.map((n) => (
              <Pill key={n} active={filter === n} onClick={() => setFilter(filter === n ? "" : n)}>
                @{n}
              </Pill>
            ))}
          </div>

          <Card className="p-0 overflow-hidden divide-y divide-hairline">
            {visibleEdges.length === 0 ? (
              <p className="p-3 text-[13px] text-ink-2">No mention edges for the selected filter.</p>
            ) : (
              visibleEdges.map((e) => {
                const fromM = memberByName.get(e.from);
                const toM = memberByName.get(e.to);
                const activeEdge = Boolean(activeMsg && activeMsg.agent === e.from && activeMsg.mentions.includes(e.to));
                return (
                  <div
                    key={`${e.from}->${e.to}`}
                    className={cn("px-3 py-2 flex items-center justify-between gap-2", activeEdge && "bg-blue-soft")}
                  >
                    <div className="flex items-center gap-2 min-w-0 flex-wrap">
                      <button
                        type="button"
                        onClick={() => inspectUnit(fromM, e.from)}
                        className="inline-flex items-center gap-1.5 font-semibold text-[13px] text-ink hover:underline cursor-pointer"
                      >
                        <RankAvatar name={e.from} role={fromM?.role} size={20} />
                        @{e.from}
                      </button>
                      <span className="t3 mono">{"->"}</span>
                      <button
                        type="button"
                        onClick={() => inspectUnit(toM, e.to)}
                        className="inline-flex items-center gap-1.5 font-semibold text-[13px] text-ink hover:underline cursor-pointer"
                      >
                        <RankAvatar name={e.to} role={toM?.role} size={20} />
                        @{e.to}
                      </button>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <Badge tone={activeEdge ? "info" : "neutral"} className="num">
                        {e.count} {e.count === 1 ? "msg" : "msgs"}
                      </Badge>
                      <Button variant="ghost" onClick={() => onJumpToBoardSeq(0, e.from)}>
                        Board
                        <ArrowUpRight />
                      </Button>
                    </div>
                  </div>
                );
              })
            )}
          </Card>
        </div>
      )}

      <ForensicTranscriptDrawer
        open={Boolean(traceTarget)}
        swarmConversationId={swarmId}
        target={traceTarget}
        onClose={() => setTraceTarget(null)}
      />
    </div>
  );
}
