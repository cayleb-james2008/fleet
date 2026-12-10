import { ChevronDown, ChevronUp, Copy, Network, Search, Send, Users } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { AgentDetailSheet } from "@/components/AgentDetailSheet";
import { FrameImage } from "@/components/FrameImage";
import { RANK_ORDER, RankAvatar, inferRank } from "@/components/RankAvatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group";
import { Kbd } from "@/components/ui/kbd";
import { cleanUpdateMessage, deliverTeamNote, formatRelativeTime, maskHome } from "@/lib/humanize";
import { cn } from "@/lib/utils";
import { fetchSwarmHandoff } from "@/sidecar";
import type { SwarmSnapshot } from "@/types";

interface TeamTabProps {
  snap: SwarmSnapshot;
  onRefresh: () => void;
  onOpenFramePath: (path: string) => void;
}

function stripMessageCode(text: string): string {
  return String(text || "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`+[^`\n]*`+/g, " ");
}

export function TeamTab({ snap, onRefresh, onOpenFramePath }: TeamTabProps) {
  const swarmId = snap.conversationId || snap.swarm || "";
  const [query, setQuery] = useState("");
  const [feedFilter, setFeedFilter] = useState<"all" | "signal">("all");
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [copyingHandoff, setCopyingHandoff] = useState(false);
  const [expandedSeqs, setExpandedSeqs] = useState<Record<number, boolean>>({});
  const [graphOpen, setGraphOpen] = useState(false);
  const [replaySeq, setReplaySeq] = useState<number | null>(null);
  const searchRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        const el = searchRef.current;
        if (!el) return;
        e.preventDefault();
        el.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const nonControlMsgs = useMemo(
    () => (snap.messages || []).filter((m) => !m.control && m.seq > 0),
    [snap.messages],
  );
  const maxSeq = nonControlMsgs.length ? nonControlMsgs[nonControlMsgs.length - 1].seq : snap.head || 0;
  const activeSeq = replaySeq !== null ? Math.min(maxSeq, Math.max(1, replaySeq)) : maxSeq;

  const frameMtimeByPath = useMemo(() => {
    const map = new Map<string, number>();
    for (const f of snap.frames || []) {
      if (f.path && f.mtimeMs) map.set(f.path, f.mtimeMs);
    }
    return map;
  }, [snap.frames]);

  const squad = useMemo(() => {
    const active = (snap.members || []).filter((m) => !m.killed);
    return [...active].sort((a, b) => {
      const aWorking = a.status === "working" ? 0 : 1;
      const bWorking = b.status === "working" ? 0 : 1;
      if (aWorking !== bWorking) return aWorking - bWorking;
      const aIdx = RANK_ORDER.indexOf(inferRank(a.name, a.role));
      const bIdx = RANK_ORDER.indexOf(inferRank(b.name, b.role));
      return aIdx - bIdx || a.name.localeCompare(b.name);
    });
  }, [snap.members]);

  const graphLayout = useMemo(() => {
    const nodes = squad.slice(0, 12);
    const n = nodes.length;
    if (n === 0) return { nodes: [], edges: [] };
    const cx = 180;
    const cy = 96;
    const coords = new Map<string, { x: number; y: number }>();
    nodes.forEach((m, idx) => {
      if (idx === 0 && m.role === "coordinator") {
        coords.set(m.name, { x: cx, y: cy });
        return;
      }
      const ringCount = Math.max(1, n - (nodes[0]?.role === "coordinator" ? 1 : 0));
      const ringIdx = nodes[0]?.role === "coordinator" ? idx - 1 : idx;
      const angle = -Math.PI / 2 + (ringIdx * 2 * Math.PI) / ringCount;
      coords.set(m.name, {
        x: Math.round(cx + Math.cos(angle) * 110),
        y: Math.round(cy + Math.sin(angle) * 66),
      });
    });

    const edgeCounts = new Map<string, { from: string; to: string; count: number }>();
    if (replaySeq === null && (snap.edges || []).length > 0) {
      for (const e of snap.edges || []) {
        if (coords.has(e.from) && coords.has(e.to)) {
          edgeCounts.set(`${e.from}->${e.to}`, { from: e.from, to: e.to, count: e.count });
        }
      }
    } else {
      const names = [...coords.keys()];
      for (const m of nonControlMsgs) {
        if (m.seq > activeSeq || !coords.has(m.agent)) continue;
        for (const to of names) {
          if (to === m.agent) continue;
          if ((m.text || "").includes(`@${to}`) || (m.text || "").includes("@all")) {
            const k = `${m.agent}->${to}`;
            const cur = edgeCounts.get(k) || { from: m.agent, to, count: 0 };
            cur.count += 1;
            edgeCounts.set(k, cur);
          }
        }
      }
    }

    return {
      nodes: nodes.map((m) => ({ ...m, ...(coords.get(m.name) || { x: cx, y: cy }) })),
      edges: [...edgeCounts.values()].map((e) => ({
        ...e,
        p1: coords.get(e.from)!,
        p2: coords.get(e.to)!,
      })),
    };
  }, [squad, snap.edges, nonControlMsgs, replaySeq, activeSeq]);

  const roleByAgent = useMemo(() => {
    const map = new Map<string, string>();
    for (const m of snap.members || []) map.set(m.name, m.role);
    return map;
  }, [snap.members]);

  const updates = useMemo(() => {
    const q = query.trim().toLowerCase();
    const sig = snap.institutionalSignal;
    const unverifiedSeqs = new Set((sig?.unverifiedDone || []).map((u) => u.seq));
    const flagsBySeq = new Map<number, Array<{ kind: string; label: string }>>();
    for (const bf of sig?.boundaryFlags || []) {
      const prev = flagsBySeq.get(bf.seq) || [];
      prev.push({ kind: bf.kind, label: bf.label });
      flagsBySeq.set(bf.seq, prev);
    }
    const overlapFilesByMember = new Map<string, string[]>();
    for (const ov of sig?.overlaps || []) {
      for (const member of ov.members || []) {
        const prev = overlapFilesByMember.get(member) || [];
        prev.push(ov.file);
        overlapFilesByMember.set(member, prev);
      }
    }

    const list = (snap.messages || [])
      .filter((m) => !m.control)
      .map((m) => {
        const cleaned = cleanUpdateMessage(m);
        const role = roleByAgent.get(m.agent) || "";
        const isBrief = String(m.kind || "").toLowerCase() === "brief";
        const noCode = stripMessageCode(m.text || "");
        const hasDone = !isBrief && /\[done\]/i.test(noCode);
        const hasVerifiedTag = !isBrief && /\[(?:scale-)?verified\]/i.test(noCode);
        const isVerifierAuthor = /\b(?:verifier|sentinel|auditor)\b/i.test(`${m.agent || ""} ${role}`);
        const badges: Array<{ label: string; variant: "success" | "warning" }> = [];
        const seqFlags = flagsBySeq.get(m.seq) || [];
        if (seqFlags.length > 0) {
          const seenLabels = new Set<string>();
          for (const sf of seqFlags) {
            const lbl =
              sf.kind === "tamper_attempt"
                ? "Tamper warning"
                : sf.kind === "unbacked_claim"
                  ? "Unbacked claim"
                  : sf.kind === "self_approval"
                    ? "Self-approval"
                    : "Boundary";
            if (!seenLabels.has(lbl)) {
              seenLabels.add(lbl);
              badges.push({ label: lbl, variant: "warning" });
            }
          }
        }
        const ovFiles = overlapFilesByMember.get(m.agent) || [];
        if (ovFiles.length > 0 && ovFiles.some((f) => (m.text || "").includes(f) || (m.text || "").includes(f.split("/").pop() || ""))) {
          badges.push({ label: "Overlap", variant: "warning" });
        }
        if (unverifiedSeqs.has(m.seq)) {
          badges.push({ label: "Needs check", variant: "warning" });
        } else if ((hasVerifiedTag && isVerifierAuthor) || (hasDone && sig != null)) {
          badges.push({ label: "Verified", variant: "success" });
        }

        const target = isBrief && Array.isArray(m.mentions) && m.mentions.length > 0 ? m.mentions[0] : "";
        return {
          seq: m.seq,
          agent: m.agent || "team",
          role,
          target,
          when: formatRelativeTime(m.ts) || m.time,
          text: cleaned.text,
          shots: cleaned.shots,
          isSignal: m.isSignal ?? true,
          badges,
        };
      })
      .filter((u) => u.text.length > 0 || u.shots.length > 0)
      .filter((u) => (feedFilter === "signal" ? u.isSignal : true))
      .reverse();

    if (!q) return list.slice(0, 25);
    return list
      .filter(
        (u) =>
          u.text.toLowerCase().includes(q) ||
          u.agent.toLowerCase().includes(q) ||
          u.target.toLowerCase().includes(q) ||
          u.shots.some((s) => (s.caption || s.fileName).toLowerCase().includes(q)),
      )
      .slice(0, 25);
  }, [snap.messages, snap.institutionalSignal, query, feedFilter, roleByAgent]);

  const coordinator =
    squad.find((m) => m.role === "coordinator" || m.name === "coordinator") ||
    squad[0];

  const handleSendNote = async (e: FormEvent) => {
    e.preventDefault();
    const clean = note.trim();
    if (!clean || sending) return;
    setSending(true);
    try {
      const result = await deliverTeamNote({
        swarmId,
        targetConvId: coordinator?.conversation_id,
        text: clean,
        canSendMessage: snap.capabilities?.canSendMessage,
      });
      setNote("");
      toast.success(result === "copied" ? "Copied note for team chat" : "Note sent to your team");
      onRefresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not send note");
    } finally {
      setSending(false);
    }
  };

  const handleCopyHandoff = async () => {
    if (!swarmId || copyingHandoff) return;
    setCopyingHandoff(true);
    try {
      const res = await fetchSwarmHandoff(swarmId);
      if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(res.summary).catch(() => {});
      }
      toast.success("Copied live handoff summary");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not copy handoff");
    } finally {
      setCopyingHandoff(false);
    }
  };

  return (
    <div className="space-y-4" data-testid="team-tab-content">
      {/* 1. Active Squad */}
      <section aria-labelledby="team-squad-heading" data-testid="team-squad" className="space-y-2">
        <div className="flex items-center justify-between px-0.5">
          <div className="flex items-center gap-2">
            <Users className="size-4 shrink-0 text-icon" strokeWidth={1.5} />
            <h2 id="team-squad-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
              Your squad
            </h2>
          </div>
          <span className="font-mono text-[12px] text-ink-2 tabular-nums">
            {squad.length} {squad.length === 1 ? "agent" : "agents"}
          </span>
        </div>

        <div className="rounded-card border border-hairline bg-surface p-1.5 shadow-card divide-y divide-hairline">
          {squad.length > 0 ? (
            squad.map((m) => {
              const oc = snap.ownershipChain?.[m.name];
              const ownerCue = oc?.owner && oc.owner !== m.name ? `via ${oc.owner}` : undefined;
              return (
                <AgentDetailSheet
                  key={m.name}
                  member={m}
                  swarmId={swarmId}
                  canSendMessage={snap.capabilities?.canSendMessage}
                  messages={snap.messages || []}
                  ownerCue={ownerCue}
                  onNoteSent={onRefresh}
                />
              );
            })
          ) : (
            <p className="p-3 text-[14px] text-ink-2">No active agents in this session yet.</p>
          )}
        </div>
      </section>

      {/* 2. Quick Note to Team */}
      <form
        onSubmit={handleSendNote}
        data-testid="team-note-form"
        className="rounded-card border border-hairline bg-surface p-3 shadow-card space-y-2"
      >
        <label htmlFor="team-quick-note" className="block text-[13px] font-medium text-ink">
          Message your team
        </label>
        <div className="flex items-center gap-2">
          <Input
            id="team-quick-note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Share feedback or steer the next step..."
            disabled={sending}
            className="flex-1"
          />
          <Button
            type="submit"
            size="sm"
            loading={sending}
            disabled={!note.trim()}
            className="fleet-press shrink-0"
          >
            <Send className="size-3.5" strokeWidth={1.5} />
            <span>Send</span>
          </Button>
        </div>
      </form>

      {/* 3. Plain-English Updates Feed */}
      <section aria-labelledby="team-updates-heading" data-testid="team-updates" className="space-y-2.5">
        <div className="flex items-center justify-between gap-2 px-0.5">
          <h2 id="team-updates-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
            Updates
          </h2>
          <Button
            type="button"
            variant="outline"
            size="sm"
            loading={copyingHandoff}
            disabled={!swarmId}
            data-testid="team-copy-handoff-btn"
            className="fleet-press shrink-0"
            onClick={() => void handleCopyHandoff()}
          >
            <Copy className="size-3.5" strokeWidth={1.5} />
            <span>Copy Live Handoff</span>
          </Button>
        </div>

        <div className="flex items-center gap-2">
          <InputGroup className="min-w-0 flex-1">
            <InputGroupAddon align="inline-start">
              <Search className="size-4 shrink-0 text-icon" strokeWidth={1.5} />
            </InputGroupAddon>
            <InputGroupInput
              ref={searchRef}
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search updates..."
              aria-label="Search updates"
            />
            <InputGroupAddon align="inline-end">
              <Kbd>⌘K</Kbd>
            </InputGroupAddon>
          </InputGroup>

          <div
            role="group"
            aria-label="Filter updates"
            className="inline-flex shrink-0 items-center rounded-md border border-hairline bg-track p-0.5"
          >
            <button
              type="button"
              aria-pressed={feedFilter === "signal"}
              data-testid="team-filter-signal"
              onClick={() => setFeedFilter("signal")}
              className={cn(
                "fleet-tr cursor-pointer rounded-[5px] px-2 py-1 text-[12px] font-medium focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring",
                feedFilter === "signal" ? "bg-raised text-ink shadow-raised" : "text-ink-2 hover:text-ink",
              )}
            >
              Signal
            </button>
            <button
              type="button"
              aria-pressed={feedFilter === "all"}
              data-testid="team-filter-all"
              onClick={() => setFeedFilter("all")}
              className={cn(
                "fleet-tr cursor-pointer rounded-[5px] px-2 py-1 text-[12px] font-medium focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring",
                feedFilter === "all" ? "bg-raised text-ink shadow-raised" : "text-ink-2 hover:text-ink",
              )}
            >
              All
            </button>
          </div>
        </div>

        {updates.length === 0 ? (
          <div className="rounded-card border border-hairline bg-board p-4 text-center space-y-2">
            <p className="text-[14px] text-ink-2">
              {query.trim()
                ? `No updates matching "${query.trim()}".`
                : feedFilter === "signal"
                  ? "No signal updates recorded yet."
                  : "Updates will show here as your team posts progress."}
            </p>
            <div className="flex items-center justify-center gap-2">
              {query.trim() && (
                <Button variant="outline" size="sm" onClick={() => setQuery("")} className="fleet-press">
                  Clear search
                </Button>
              )}
              {feedFilter === "signal" && (
                <Button variant="outline" size="sm" onClick={() => setFeedFilter("all")} className="fleet-press">
                  Show all
                </Button>
              )}
            </div>
          </div>
        ) : (
          <ul className="space-y-2">
            {updates.map((u) => (
              <li
                key={u.seq}
                className="rounded-card border border-hairline bg-surface p-3 shadow-card space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <RankAvatar name={u.agent} role={u.role} size={22} />
                    <span className="truncate text-[13px] font-medium text-ink">{u.agent}</span>
                    {u.target && (
                      <Badge variant="secondary" size="sm" className="font-mono">
                        @{u.target}
                      </Badge>
                    )}
                    {u.badges.map((b) => (
                      <Badge key={b.label} variant={b.variant} size="sm">
                        {b.label}
                      </Badge>
                    ))}
                  </div>
                  {u.when && (
                    <span className="shrink-0 font-mono text-[12px] text-ink-3 tabular-nums">
                      {u.when}
                    </span>
                  )}
                </div>

                {u.text && (() => {
                  const isLong = u.text.length > 220;
                  const isExpanded = Boolean(expandedSeqs[u.seq]);
                  const shown = isLong && !isExpanded ? `${u.text.slice(0, 217).trimEnd()}…` : u.text;
                  return (
                    <div className="space-y-1">
                      <p className="max-w-[65ch] whitespace-pre-wrap text-[14px] leading-relaxed text-ink">
                        {shown}
                      </p>
                      {isLong && (
                        <button
                          type="button"
                          onClick={() => setExpandedSeqs((prev) => ({ ...prev, [u.seq]: !isExpanded }))}
                          className="cursor-pointer rounded-sm text-[12px] font-medium text-info-foreground underline-offset-3 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                        >
                          {isExpanded ? "Show less" : "Show full update"}
                        </button>
                      )}
                    </div>
                  );
                })()}

                {u.shots.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-0.5">
                    {u.shots.map((shot: { path: string; fileName: string; caption: string }, idx: number) => (
                      <button
                        key={`${shot.path}-${idx}`}
                        type="button"
                        onClick={() => onOpenFramePath(shot.path)}
                        className="fleet-press cursor-pointer overflow-hidden rounded-md bg-board p-1 text-left hover:bg-track focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                      >
                        <FrameImage
                          swarmId={swarmId}
                          path={shot.path}
                          version={frameMtimeByPath.get(shot.path)}
                          alt={maskHome(shot.caption || shot.fileName)}
                          priority="lazy"
                          compact
                          className="h-24 w-40 rounded-md"
                          imgClassName="size-full rounded-md object-cover"
                        />
                        {shot.caption && (
                          <span className="mt-1 block max-w-40 truncate text-[12px] text-ink-2">
                            {maskHome(shot.caption)}
                          </span>
                        )}
                      </button>
                    ))}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* 4. Collapsible Communication Map & Replay */}
      {graphLayout.nodes.length > 0 && (
        <section
          aria-labelledby="team-graph-heading"
          data-testid="team-communication-map"
          className="rounded-card border border-hairline bg-surface shadow-card overflow-hidden"
        >
          <button
            type="button"
            data-testid="team-graph-toggle"
            aria-expanded={graphOpen}
            onClick={() => setGraphOpen((v) => !v)}
            className="fleet-tr flex w-full cursor-pointer items-center justify-between gap-2 px-3.5 py-2.5 text-left hover:bg-board focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
          >
            <div className="flex items-center gap-2">
              <Network className="size-4 shrink-0 text-icon" strokeWidth={1.5} />
              <h2 id="team-graph-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
                Communication map
              </h2>
              <span className="font-mono text-[12px] text-ink-3 tabular-nums">
                {graphLayout.edges.length} links
              </span>
            </div>
            <span className="shrink-0 text-icon" aria-hidden="true">
              {graphOpen ? <ChevronUp className="size-4" strokeWidth={1.5} /> : <ChevronDown className="size-4" strokeWidth={1.5} />}
            </span>
          </button>

          {graphOpen && (
            <div className="border-t border-hairline p-3.5 space-y-2.5" data-testid="team-graph-body">
              <svg
                viewBox="0 0 360 204"
                role="img"
                aria-label="Teammate mention graph"
                className="w-full rounded-md bg-board"
              >
                {graphLayout.edges.map((e) => (
                  <line
                    key={`${e.from}-${e.to}`}
                    x1={e.p1.x}
                    y1={e.p1.y}
                    x2={e.p2.x}
                    y2={e.p2.y}
                    stroke="currentColor"
                    strokeOpacity={Math.min(0.85, 0.25 + e.count * 0.12)}
                    strokeWidth={Math.min(3, 1 + e.count * 0.35)}
                    className="text-info-foreground"
                  />
                ))}
                {graphLayout.nodes.map((node) => (
                  <g key={node.name} transform={`translate(${node.x},${node.y})`}>
                    <circle
                      r={14}
                      className={
                        node.status === "working"
                          ? "fill-surface stroke-blue"
                          : "fill-surface stroke-hairline"
                      }
                      strokeWidth={node.status === "working" ? 2 : 1.25}
                    />
                    <text
                      y={27}
                      textAnchor="middle"
                      className="fill-ink text-[12px] font-medium"
                    >
                      {node.name.slice(0, 14)}
                    </text>
                  </g>
                ))}
              </svg>

              {maxSeq > 1 && (
                <div className="space-y-1">
                  <div className="flex items-center justify-between text-[12px] text-ink-2">
                    <span>Replay timeline</span>
                    <span className="font-mono tabular-nums">
                      {replaySeq === null ? `Live (#${maxSeq})` : `#${activeSeq} / #${maxSeq}`}
                    </span>
                  </div>
                  <input
                    type="range"
                    min={1}
                    max={maxSeq}
                    value={activeSeq}
                    aria-label="Replay teammate interactions"
                    data-testid="team-graph-replay"
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      setReplaySeq(val >= maxSeq ? null : val);
                    }}
                    className="fleet-range"
                  />
                </div>
              )}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
