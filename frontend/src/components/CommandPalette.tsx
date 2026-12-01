import { useEffect, useMemo, useState } from "../hooks";
import { Search } from "../icons";
import { isTriageItemAcked, openWorkerConversation } from "../sidecar";
import type { SwarmCheckpoint, SwarmSnapshot, SwarmSummary, TabId, TriageAckAction, TriageItem, WorktreesPayload } from "../types";
import { cn, fmtUsd, maskHome } from "../ui";

interface PaletteItem {
  id: string;
  group: string;
  label: string;
  meta?: string;
  onSelect: () => void;
}

export function CommandPalette({
  open,
  onOpenChange,
  snap,
  swarms,
  sidebarLocked = false,
  worktrees,
  checkpoints = [],
  onSelectTab,
  onJumpToBoard,
  onSelectSwarm,
  onCopyDigest,
  onOpenSettings,
  onOpenShortcuts,
  onOpenLauncher,
  onOpenPortfolio,
  onCreateCheckpoint,
  onAckTriage,
  onOpenBoardPost,
  onOpenSpawnWorker,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  snap: SwarmSnapshot | null;
  swarms: SwarmSummary[];
  sidebarLocked?: boolean;
  worktrees?: WorktreesPayload | null;
  checkpoints?: SwarmCheckpoint[];
  onSelectTab: (tab: TabId) => void;
  onJumpToBoard: (seq: number, agent?: string) => void;
  onSelectSwarm: (id: string) => void;
  onCopyDigest: () => void;
  onOpenSettings: () => void;
  onOpenShortcuts: () => void;
  onOpenLauncher?: () => void;
  onOpenPortfolio?: () => void;
  onCreateCheckpoint?: () => void;
  onAckTriage?: (item: TriageItem, action: TriageAckAction) => void | Promise<void>;
  onOpenBoardPost?: () => void;
  onOpenSpawnWorker?: () => void;
}) {
  const [query, setQuery] = useState("");
  const [activeIdx, setActiveIdx] = useState(0);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        onOpenChange(!open);
      } else if (open && e.key === "Escape") {
        e.preventDefault();
        onOpenChange(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpenChange]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIdx(0);
    }
  }, [open]);

  const items = useMemo<PaletteItem[]>(() => {
    const members = (snap?.members || []).filter((m) => !m.killed);
    const recentMsgs = (snap?.messages || []).filter((m) => !m.control).slice(-20).reverse();
    const list: PaletteItem[] = [
      ...([
        ["v-overview", "Overview", () => onSelectTab("overview")],
        ["v-board", "Board", () => onSelectTab("board")],
        ["v-ranks", "Ranks & roster", () => onSelectTab("ranks")],
        ["v-graph", "Command graph", () => onSelectTab("graph")],
        ["v-harness", "Harness · SOTA & RSI", () => onSelectTab("harness")],
        ["v-git", "Git worktrees", () => onSelectTab("git")],
        ...(snap?.swarm ? [["a-digest", "Wave digest", onCopyDigest] as const] : []),
        ["a-settings", "Settings", onOpenSettings],
        ["a-keys", "Keyboard shortcuts", onOpenShortcuts, "?"],
      ] as const).map(([id, label, onSelect, meta]) => ({ id, group: "Views", label, meta, onSelect })),
      ...(onOpenPortfolio && !sidebarLocked
        ? [{ id: "act-portfolio", group: "Actions", label: "Portfolio command drawer", meta: "Portfolio", onSelect: onOpenPortfolio }]
        : []),
      ...((!sidebarLocked ? onOpenLauncher : null) || onOpenLauncher || (snap?.swarm && (onOpenBoardPost || onOpenSpawnWorker || onCreateCheckpoint))
        ? [
            ...(onOpenLauncher ? [{ id: "act-new-swarm", group: "Actions", label: "New swarm", meta: "Launcher", onSelect: onOpenLauncher }] : []),
            ...(snap?.swarm && onCreateCheckpoint ? [{ id: "act-checkpoint", group: "Actions", label: "Create checkpoint", meta: "Overview", onSelect: onCreateCheckpoint }] : []),
            ...(snap?.swarm && onOpenBoardPost ? [{ id: "act-board-post", group: "Actions", label: "Board post", meta: "Compose", onSelect: onOpenBoardPost }] : []),
            ...(snap?.swarm && onOpenSpawnWorker ? [{ id: "act-spawn-worker", group: "Actions", label: "Spawn unit", meta: "Ranks", onSelect: onOpenSpawnWorker }] : []),
          ]
        : []),
      ...members.flatMap((m) => {
        const rows: PaletteItem[] = [
          {
            id: `wf-${m.name}`,
            group: "Units",
            label: `Filter Board: @${m.name}`,
            meta: `${m.posts} posts`,
            onSelect: () => onJumpToBoard(m.lastPostSeq || 0, m.name),
          },
          {
            id: `wr-${m.name}`,
            group: "Units",
            label: `Ranks: @${m.name}`,
            meta: m.status,
            onSelect: () => onSelectTab("ranks"),
          },
        ];
        if (m.conversation_id && window.sidecar?.ui?.toggleConversation) {
          rows.push({
            id: `ch-${m.name}`,
            group: "Units",
            label: `Open chat: @${m.name}`,
            meta: m.status,
            onSelect: () => openWorkerConversation(m.conversation_id),
          });
        }
        return rows;
      }),
      ...(snap?.gateReadiness?.nextAction
        ? [{
            id: "tg-next",
            group: "Overview & gates",
            label: `Next gate: ${snap.gateReadiness.nextAction.label}`,
            meta: snap.gateReadiness.nextAction.seq ? `#${snap.gateReadiness.nextAction.seq}` : undefined,
            onSelect: () => onJumpToBoard(snap.gateReadiness?.nextAction?.seq || snap.gateReadiness?.pendingSeq || 0),
          }]
        : []),
      ...(snap?.triage || []).flatMap((it) => {
        const acked = isTriageItemAcked(it, snap);
        const rows: PaletteItem[] = [
          {
            id: `tg-${it.id}`,
            group: "Overview & gates",
            label: it.title,
            meta: acked ? "acked" : it.seq > 0 ? `#${it.seq}` : it.severity,
            onSelect: () => (it.seq > 0 ? onJumpToBoard(it.seq) : onSelectTab("overview")),
          },
        ];
        if (onAckTriage && !acked) {
          rows.push(
            {
              id: `tg-ack-${it.id}`,
              group: "Overview & gates",
              label: `Ack: ${it.title}`,
              meta: "Overview",
              onSelect: () => void onAckTriage(it, "ack"),
            },
            {
              id: `tg-snooze-${it.id}`,
              group: "Overview & gates",
              label: `Snooze: ${it.title}`,
              meta: "Overview",
              onSelect: () => void onAckTriage(it, "snooze"),
            },
          );
        }
        return rows;
      }),
      ...checkpoints.map((cp) => ({
        id: `cp-${cp.id}`,
        group: "Checkpoints",
        label: `Checkpoint: ${maskHome(cp.label)}`,
        meta: `#${cp.head}`,
        onSelect: () => onSelectTab("overview"),
      })),
      ...recentMsgs.map((m) => ({
        id: `bm-${m.seq}`,
        group: "Board posts",
        label: `#${m.seq} @${m.agent}: ${m.text.replace(/\s+/g, " ").slice(0, 56)}`,
        onSelect: () => onJumpToBoard(m.seq),
      })),
      ...(worktrees?.worktrees || []).map((wt) => ({
        id: `wt-${wt.id}`,
        group: "Git worktrees",
        label: `${wt.branch}${wt.landStatus && wt.landStatus !== "main" ? ` (${wt.landStatus})` : ""}`,
        meta: maskHome(wt.path),
        onSelect: () => onSelectTab("git"),
      })),
      ...(!sidebarLocked
        ? swarms.map((sw) => ({
            id: `sw-${sw.id}`,
            group: "Swarms",
            label: sw.title || sw.id,
            meta: `${sw.activeCount}/${sw.memberCount} · #${sw.head}${typeof sw.costUsd === "number" ? ` · ${fmtUsd(sw.costUsd)}` : ""}${sw.archived ? " · archived" : ""}`,
            onSelect: () => onSelectSwarm(sw.id),
          }))
        : []),
    ];
    const q = query.trim().toLowerCase();
    if (!q) return list;
    const terms = q.split(/\s+/);
    return list.filter((it) => {
      const hay = `${it.group} ${it.label} ${it.meta || ""}`.toLowerCase();
      return terms.every((t) => hay.includes(t));
    });
  }, [query, snap, swarms, sidebarLocked, worktrees, checkpoints, onSelectTab, onJumpToBoard, onCopyDigest, onOpenSettings, onOpenShortcuts, onSelectSwarm, onOpenLauncher, onOpenPortfolio, onCreateCheckpoint, onAckTriage, onOpenBoardPost, onOpenSpawnWorker]);

  useEffect(() => {
    setActiveIdx((i) => (items.length ? Math.min(i, items.length - 1) : 0));
  }, [items.length]);

  if (!open) return null;

  const runItem = (item?: PaletteItem) => {
    if (!item) return;
    onOpenChange(false);
    item.onSelect();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center p-3 pt-[12vh]">
      <button
        type="button"
        tabIndex={-1}
        aria-label="Close command palette"
        onClick={() => onOpenChange(false)}
        className="fixed inset-0 bg-[var(--scrim)] cursor-default"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Fleet command palette"
        className="relative z-10 w-full max-w-[440px] overflow-hidden rounded-card border border-hairline bg-surface shadow-[var(--elev-lift)]"
      >
        <div className="flex items-center gap-2 border-b border-hairline px-3">
          <Search className="h-4 w-4 text-ink-3 shrink-0" />
          <input
            autoFocus
            type="text"
            cmdk-input=""
            role="combobox"
            aria-expanded="true"
            aria-label="Fleet command palette"
            placeholder="Search tabs, @workers, #seq, worktrees, swarms"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIdx(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setActiveIdx((i) => (items.length ? (i + 1) % items.length : 0));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActiveIdx((i) => (items.length ? (i - 1 + items.length) % items.length : 0));
              } else if (e.key === "Enter") {
                e.preventDefault();
                runItem(items[activeIdx]);
              }
            }}
            className="h-11 w-full bg-transparent text-[14px] text-ink placeholder:text-ink-3 rounded-chip focus-visible:outline-2 focus-visible:outline-[var(--blue)]"
          />
        </div>
        <div role="listbox" className="max-h-[320px] overflow-y-auto p-1">
          {items.length === 0 ? (
            <p className="py-6 text-center text-[13px] text-ink-3">No matches.</p>
          ) : (
            items.map((item, idx) => (
              <div key={item.id}>
                {(idx === 0 || items[idx - 1].group !== item.group) && (
                  <div className="px-2 py-1 text-[12px] font-medium text-ink-3">{item.group}</div>
                )}
                <button
                  type="button"
                  role="option"
                  aria-selected={idx === activeIdx}
                  onMouseEnter={() => setActiveIdx(idx)}
                  onClick={() => runItem(item)}
                  className={cn(
                    "flex w-full items-center justify-between gap-2 rounded-chip px-2 py-2 text-left text-[13px] cursor-pointer",
                    idx === activeIdx ? "bg-blue-soft text-info" : "text-ink hover:bg-track",
                  )}
                >
                  <span className="truncate">{item.label}</span>
                  {item.meta && <span className="t3 num shrink-0">{item.meta}</span>}
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
