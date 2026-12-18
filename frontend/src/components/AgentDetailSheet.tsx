import { ChevronRight, ExternalLink, Send } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { FocusSheet, type Slots } from "@/chrome/FocusSheet";
import { RANK_META, RankAvatar, inferRank } from "@/components/RankAvatar";
import { Pill } from "@/components/kibo-ui/pill";
import { AnimatedGroup } from "@/components/ui/animated-group";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { TextShimmer } from "@/components/ui/text-shimmer";
import { cleanUpdateMessage, deliverTeamNote, formatRelativeTime, humanizeActivity } from "@/lib/humanize";
import { openWorkerConversation } from "@/sidecar";
import type { BoardMessage, SwarmMember } from "@/types";

interface AgentDetailSheetProps {
  member: SwarmMember;
  swarmId: string;
  canSendMessage?: boolean;
  messages: BoardMessage[];
  ownerCue?: string;
  onNoteSent?: () => void;
}

export function AgentDetailSheet({ member, swarmId, canSendMessage, messages, ownerCue, onNoteSent }: AgentDetailSheetProps) {
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);

  const rank = inferRank(member.name, member.role);
  const rankMeta = RANK_META[rank];
  const activity = humanizeActivity(member);
  const isWorking = !member.killed && member.status === "working";
  const lastActive = formatRelativeTime(member.transcriptMtime || member.lastStepAt);

  const recentUpdates = messages
    .filter((m) => m.agent === member.name)
    .slice(-3)
    .reverse()
    .map((m) => ({
      seq: m.seq,
      when: formatRelativeTime(m.ts) || m.time,
      text: cleanUpdateMessage(m).text,
    }))
    .filter((u) => u.text.length > 0);

  const handleSendNote = async (e: FormEvent) => {
    e.preventDefault();
    const clean = note.trim();
    if (!clean || sending) return;
    setSending(true);
    try {
      const result = await deliverTeamNote({
        swarmId,
        targetConvId: member.conversation_id,
        targetAgent: member.name,
        text: clean,
        canSendMessage,
      });
      setNote("");
      toast.success(result === "copied" ? `Copied note for ${member.name}` : `Sent note to ${member.name}`);
      onNoteSent?.();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not send note");
    } finally {
      setSending(false);
    }
  };

  const trigger = (
    <div
      data-testid={`agent-row-${member.name}`}
      className="fleet-tr flex w-full items-center justify-between gap-2.5 rounded-card px-2.5 py-2 text-left hover:bg-board"
    >
      <div className="flex min-w-0 flex-1 items-center gap-2.5">
        <RankAvatar name={member.name} role={member.role} size={30} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="truncate text-[14px] font-medium text-ink">{member.name}</span>
            <Pill variant="secondary">{rankMeta.label}</Pill>
            {member.runtime === "opencode" && (
              <Pill variant="outline">OpenCode</Pill>
            )}
            {ownerCue && (
              <span className="truncate text-[12px] text-ink-3">{ownerCue}</span>
            )}
            {isWorking && (
              <TextShimmer as="span" className="text-[12px] font-medium">
                Working
              </TextShimmer>
            )}
          </div>
          <p className="truncate text-[13px] text-ink-2">{activity}</p>
        </div>
      </div>
      <ChevronRight className="size-4 shrink-0 text-icon" strokeWidth={1.5} />
    </div>
  );

  const body = (slots: Slots) => (
    <div className="space-y-4 p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <RankAvatar name={member.name} role={member.role} size={38} />
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <slots.Title className="text-[16px] font-medium tracking-[-0.02em] text-balance text-ink">
                {member.name}
              </slots.Title>
              <Pill variant="secondary">{rankMeta.label}</Pill>
              {member.runtime === "opencode" && (
                <Pill variant="outline">OpenCode</Pill>
              )}
            </div>
            <slots.Sub className="text-[13px] text-ink-2 tabular-nums">
              {isWorking ? "Working right now" : "Standing by"}
              {lastActive ? ` (${lastActive})` : ""}
            </slots.Sub>
          </div>
        </div>
        <slots.Close />
      </div>

      <AnimatedGroup preset="slide" className="space-y-3">
        <div className="rounded-card bg-board p-3">
          <p className="text-[12px] font-medium text-ink-2">Current focus</p>
          <p className="mt-1 max-w-[65ch] text-[14px] leading-snug text-ink">{activity}</p>
        </div>

        <slots.Desc className="sr-only">
          Details and recent progress updates for {member.name}
        </slots.Desc>

        {recentUpdates.length > 0 && (
          <div className="space-y-2">
            <p className="text-[13px] font-medium text-ink">Recent updates</p>
            <ul className="divide-y divide-hairline rounded-card bg-board px-3">
              {recentUpdates.map((u) => (
                <li
                  key={u.seq}
                  className="py-2.5 text-[13px] text-ink"
                >
                  <p className="line-clamp-3 max-w-[65ch] leading-relaxed">{u.text}</p>
                  {u.when && (
                    <span className="mt-1 block font-mono text-[12px] text-ink-3 tabular-nums">
                      {u.when}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}

        <form onSubmit={handleSendNote} className="space-y-2 border-t border-hairline pt-3">
          <label htmlFor={`note-${member.name}`} className="block text-[13px] font-medium text-ink">
            Send guidance
          </label>
          <div className="flex items-center gap-2">
            <Input
              id={`note-${member.name}`}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={`Message ${member.name}...`}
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

        {member.conversation_id && typeof window !== "undefined" && typeof window.sidecar?.ui?.toggleConversation === "function" && (
          <div className="flex justify-end pt-1">
            <Button
              variant="outline"
              size="sm"
              className="fleet-press"
              onClick={() => openWorkerConversation(member.conversation_id)}
            >
              <ExternalLink className="size-3.5" strokeWidth={1.5} />
              <span>Open chat</span>
            </Button>
          </div>
        )}
      </AnimatedGroup>
    </div>
  );

  return (
    <FocusSheet
      thing={`agent-${member.name}`}
      trigger={trigger}
      body={body}
      radius={9}
      triggerClassName="block w-full text-left rounded-card cursor-pointer focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
    />
  );
}
