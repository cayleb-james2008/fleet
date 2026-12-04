import { Copy, Search, Send, Users } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { AgentDetailSheet } from "@/components/AgentDetailSheet";
import { RANK_ORDER, RankAvatar, inferRank } from "@/components/RankAvatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group";
import { Kbd } from "@/components/ui/kbd";
import { cleanUpdateMessage, deliverTeamNote, formatRelativeTime, frameUrl, maskHome } from "@/lib/humanize";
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

        return {
          seq: m.seq,
          agent: m.agent || "team",
          role,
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
            <Users className="size-4 text-icon" strokeWidth={1.5} />
            <h2 id="team-squad-heading" className="text-[14px] font-medium text-ink">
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
          <h2 id="team-updates-heading" className="text-[14px] font-medium text-ink">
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
              <Search className="size-4 text-icon" strokeWidth={1.5} />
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
                "cursor-pointer rounded-[5px] px-2 py-1 text-[12px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-ring",
                feedFilter === "signal" ? "bg-surface text-ink shadow-raised" : "text-ink-2 hover:text-ink",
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
                "cursor-pointer rounded-[5px] px-2 py-1 text-[12px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-ring",
                feedFilter === "all" ? "bg-surface text-ink shadow-raised" : "text-ink-2 hover:text-ink",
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
                      <p className="whitespace-pre-wrap text-[14px] leading-relaxed text-ink">
                        {shown}
                      </p>
                      {isLong && (
                        <button
                          type="button"
                          onClick={() => setExpandedSeqs((prev) => ({ ...prev, [u.seq]: !isExpanded }))}
                          className="cursor-pointer text-[12px] font-medium text-info-foreground hover:underline focus-visible:outline-2 focus-visible:outline-ring"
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
                        className="cursor-pointer overflow-hidden rounded-md bg-board p-1 text-left transition-colors hover:bg-track focus-visible:outline-2 focus-visible:outline-ring"
                      >
                        <img
                          src={frameUrl(swarmId, shot.path)}
                          alt={maskHome(shot.caption || shot.fileName)}
                          className="h-24 w-40 rounded-md object-cover"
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
    </div>
  );
}
