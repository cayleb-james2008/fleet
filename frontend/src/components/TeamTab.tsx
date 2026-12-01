import { Search, Send, Users } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { AgentDetailSheet } from "@/components/AgentDetailSheet";
import { RANK_ORDER, RankAvatar, inferRank } from "@/components/RankAvatar";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group";
import { Kbd } from "@/components/ui/kbd";
import { cleanUpdateMessage, deliverTeamNote, formatRelativeTime, frameUrl, maskHome } from "@/lib/humanize";
import type { SwarmSnapshot } from "@/types";

interface TeamTabProps {
  snap: SwarmSnapshot;
  onRefresh: () => void;
  onOpenFramePath: (path: string) => void;
}

export function TeamTab({ snap, onRefresh, onOpenFramePath }: TeamTabProps) {
  const swarmId = snap.conversationId || snap.swarm || "";
  const [query, setQuery] = useState("");
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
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
    const list = (snap.messages || [])
      .filter((m) => !m.control)
      .map((m) => {
        const cleaned = cleanUpdateMessage(m);
        return {
          seq: m.seq,
          agent: m.agent || "team",
          role: roleByAgent.get(m.agent) || "",
          when: formatRelativeTime(m.ts) || m.time,
          text: cleaned.text,
          shots: cleaned.shots,
        };
      })
      .filter((u) => u.text.length > 0 || u.shots.length > 0)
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
  }, [snap.messages, query, roleByAgent]);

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
            squad.map((m) => (
              <AgentDetailSheet
                key={m.name}
                member={m}
                swarmId={swarmId}
                canSendMessage={snap.capabilities?.canSendMessage}
                messages={snap.messages || []}
                onNoteSent={onRefresh}
              />
            ))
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
        <div className="flex items-center justify-between px-0.5">
          <h2 id="team-updates-heading" className="text-[14px] font-medium text-ink">
            Updates
          </h2>
        </div>

        <InputGroup>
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

        {updates.length === 0 ? (
          <div className="rounded-card border border-hairline bg-board p-4 text-center space-y-2">
            <p className="text-[14px] text-ink-2">
              {query.trim() ? `No updates matching "${query.trim()}".` : "Updates will show here as your team posts progress."}
            </p>
            {query.trim() && (
              <Button variant="outline" size="sm" onClick={() => setQuery("")} className="fleet-press">
                Clear search
              </Button>
            )}
          </div>
        ) : (
          <ul className="space-y-2">
            {updates.map((u) => (
              <li
                key={u.seq}
                className="rounded-card border border-hairline bg-surface p-3 shadow-card space-y-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <RankAvatar name={u.agent} role={u.role} size={22} />
                    <span className="truncate text-[13px] font-medium text-ink">{u.agent}</span>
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
