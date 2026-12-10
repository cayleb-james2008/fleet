import { motion } from "motion/react";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Toaster, toast } from "sonner";
import { HarnessTab } from "@/components/HarnessTab";
import { HeaderBar } from "@/components/HeaderBar";
import { LightboxDialog } from "@/components/LightboxDialog";
import { ProgressTab } from "@/components/ProgressTab";
import { PixelCrownLogo } from "@/components/RankAvatar";
import { SettingsSheet } from "@/components/SettingsSheet";
import { TeamTab } from "@/components/TeamTab";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { TransitionPanel } from "@/components/ui/transition-panel";
import { useSwarmSync } from "@/hooks/useSwarmSync";
import { deriveNeedsInput, extractTaskItems } from "@/lib/humanize";
import { cn } from "@/lib/utils";
import * as preset from "@/motion";
import { applyTheme } from "@/sidecar";
import type { FrameAsset, TabId } from "@/types";

const TABS: Array<{ id: TabId; label: string }> = [
  { id: "progress", label: "Progress" },
  { id: "team", label: "Team" },
  { id: "harness", label: "Harness" },
];

export function App() {
  const { snap, harnessState, setHarnessState, loading, error, refreshSwarm } = useSwarmSync();
  const [tab, setTab] = useState<TabId>("progress");
  const [instantSwap, setInstantSwap] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [lightboxFrames, setLightboxFrames] = useState<FrameAsset[] | null>(null);
  const [lightboxIdx, setLightboxIdx] = useState<number | null>(null);

  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  // Dark only: light mode was removed by the owner (2026-12-10).
  useEffect(() => {
    applyTheme("dark", false);
  }, []);

  const selectTab = (next: TabId, fromKeyboard = false) => {
    setInstantSwap(fromKeyboard);
    setTab(next);
  };

  const onTabKeyDown = (e: KeyboardEvent<HTMLButtonElement>, idx: number) => {
    if (e.key === "ArrowRight") {
      e.preventDefault();
      const next = TABS[(idx + 1) % TABS.length];
      selectTab(next.id, true);
      tabRefs.current[(idx + 1) % TABS.length]?.focus();
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      const prevIdx = (idx - 1 + TABS.length) % TABS.length;
      const prev = TABS[prevIdx];
      selectTab(prev.id, true);
      tabRefs.current[prevIdx]?.focus();
    } else if (e.key === "Home") {
      e.preventDefault();
      selectTab(TABS[0].id, true);
      tabRefs.current[0]?.focus();
    } else if (e.key === "End") {
      e.preventDefault();
      selectTab(TABS[TABS.length - 1].id, true);
      tabRefs.current[TABS.length - 1]?.focus();
    }
  };

  const swarmId = snap?.conversationId || snap?.swarm || "";
  const activeMembers = useMemo(() => (snap?.members || []).filter((m) => !m.killed), [snap?.members]);
  const workingCount = activeMembers.filter((m) => m.status === "working").length;
  const needsInput = useMemo(() => deriveNeedsInput(snap), [snap]);
  const tasks = useMemo(() => extractTaskItems(snap), [snap]);
  const allDone = tasks.length > 0 && tasks.every((t) => t.status === "done") && workingCount === 0;

  const statusMeta: { label: "Working" | "Needs input" | "Waiting" | "Done"; variant: "info" | "warning" | "secondary" | "success" } =
    needsInput.length > 0
      ? { label: "Needs input", variant: "warning" }
      : workingCount > 0
        ? { label: "Working", variant: "info" }
        : allDone
          ? { label: "Done", variant: "success" }
          : { label: "Waiting", variant: "secondary" };

  const handleOpenLightboxIndex = useCallback(
    (idx: number) => {
      setLightboxFrames(null);
      setLightboxIdx(idx);
    },
    [],
  );

  const handleOpenFramePath = useCallback(
    (path: string) => {
      const existing = snap?.frames || [];
      const idx = existing.findIndex((f) => f.path === path);
      if (idx >= 0) {
        setLightboxFrames(null);
        setLightboxIdx(idx);
        return;
      }
      setLightboxFrames([{ path, seq: 0, caption: path.split("/").pop() || "Screenshot" }]);
      setLightboxIdx(0);
    },
    [snap?.frames],
  );

  const hasSwarm = Boolean(snap?.swarm);
  const tabIdx = Math.max(0, TABS.findIndex((t) => t.id === tab));
  const resolvedLightboxFrames = lightboxFrames || snap?.frames || [];

  return (
    <div className="mx-auto flex min-h-dvh w-full max-w-[760px] flex-col bg-canvas text-ink">
      <HeaderBar
        title={snap?.title || "Fleet"}
        statusLabel={statusMeta.label}
        statusVariant={statusMeta.variant}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      {/* Sticky single-row 3-tab underline bar */}
      <nav
        role="tablist"
        aria-label="Fleet sections"
        className="sticky top-13 z-10 flex items-center gap-1 border-b border-hairline bg-surface px-3"
      >
        {TABS.map((t, idx) => {
          const selected = tab === t.id;
          const badgeCount =
            t.id === "progress" && needsInput.length > 0
              ? needsInput.length
              : t.id === "team" && activeMembers.length > 0
                ? activeMembers.length
                : 0;
          return (
            <button
              key={t.id}
              ref={(el) => {
                tabRefs.current[idx] = el;
              }}
              id={`tab-${t.id}`}
              role="tab"
              type="button"
              aria-selected={selected}
              aria-controls={`panel-${t.id}`}
              tabIndex={selected ? 0 : -1}
              onClick={() => selectTab(t.id, false)}
              onKeyDown={(e) => onTabKeyDown(e, idx)}
              className={cn(
                "fleet-tr relative flex h-10 cursor-pointer items-center gap-1.5 px-2.5 text-[14px] font-medium focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
                selected ? "text-ink" : "text-ink-2 hover:text-ink",
              )}
            >
              <span>{t.label}</span>
              {badgeCount > 0 && (
                <Badge
                  variant={t.id === "progress" && needsInput.length > 0 ? "warning" : "secondary"}
                  size="sm"
                  className="font-mono tabular-nums"
                >
                  {badgeCount}
                </Badge>
              )}
              {selected && (
                <motion.span
                  layoutId="fleet-tab-indicator"
                  transition={instantSwap ? preset.instant : preset.glide}
                  className="absolute inset-x-1 bottom-0 h-0.5 rounded-full bg-blue"
                />
              )}
            </button>
          );
        })}
      </nav>

      <main className="flex-1 px-3 py-3.5">
        {error && (
          <div className="mb-3 flex items-center justify-between gap-2 rounded-card border border-destructive/30 bg-destructive/8 px-3 py-2.5 text-[13px] text-destructive-foreground">
            <span>{error}</span>
            <Button variant="outline" size="sm" onClick={() => void refreshSwarm(true)}>
              Try again
            </Button>
          </div>
        )}

        {loading && !hasSwarm ? (
          <div className="rounded-card border border-hairline bg-surface p-5 text-[14px] text-ink-2">
            Checking session…
          </div>
        ) : !hasSwarm ? (
          tab === "harness" ? (
            <div id="panel-harness" role="tabpanel" aria-labelledby="tab-harness">
              <HarnessTab
                state={harnessState}
                onStateUpdated={setHarnessState}
                snap={snap}
                onRefresh={() => void refreshSwarm(true)}
              />
            </div>
          ) : (
            <div
              data-testid="empty-swarm-state"
              className="rounded-card border border-hairline bg-surface p-6 text-center shadow-card space-y-2.5"
            >
              <div className="flex justify-center">
                <PixelCrownLogo size={36} />
              </div>
              <h2 className="text-[16px] font-medium tracking-[-0.02em] text-balance text-ink">
                No active team in this chat
              </h2>
              <p className="mx-auto max-w-[46ch] text-[14px] leading-relaxed text-ink-2">
                Start a goal with a team in the chat sidebar, and live progress, teammates, and visual updates will show here automatically.
              </p>
            </div>
          )
        ) : (
          <TransitionPanel
            activeIndex={tabIdx}
            transition={instantSwap ? preset.instant : preset.reveal}
          >
            <div id="panel-progress" role="tabpanel" aria-labelledby="tab-progress">
              {snap && (
                <ProgressTab
                  snap={snap}
                  onRefresh={() => void refreshSwarm(true)}
                  onOpenLightbox={handleOpenLightboxIndex}
                />
              )}
            </div>

            <div id="panel-team" role="tabpanel" aria-labelledby="tab-team">
              {snap && (
                <TeamTab
                  snap={snap}
                  onRefresh={() => void refreshSwarm(true)}
                  onOpenFramePath={handleOpenFramePath}
                />
              )}
            </div>

            <div id="panel-harness" role="tabpanel" aria-labelledby="tab-harness">
              <HarnessTab
                state={harnessState}
                onStateUpdated={setHarnessState}
                snap={snap}
                onRefresh={() => void refreshSwarm(true)}
              />
            </div>
          </TransitionPanel>
        )}
      </main>

      <SettingsSheet
        open={settingsOpen}
        onRefresh={() => {
          void refreshSwarm(true);
          toast.success("Updated");
        }}
        onClose={() => setSettingsOpen(false)}
      />

      <LightboxDialog
        swarmId={swarmId}
        frames={resolvedLightboxFrames}
        messages={snap?.messages || []}
        activeIndex={lightboxIdx}
        onStep={(next) => setLightboxIdx(next)}
        onClose={() => {
          setLightboxIdx(null);
          setLightboxFrames(null);
        }}
      />

      <Toaster position="bottom-center" />
    </div>
  );
}
