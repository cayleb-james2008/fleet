import { BookOpen, CheckCircle2, Compass, Layers, RefreshCw } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Pill } from "@/components/kibo-ui/pill";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatRelativeTime, maskHome } from "@/lib/humanize";
import { refreshSotaRadar, syncAllHarnesses } from "@/sidecar";
import type { HarnessStateResponse } from "@/types";

interface HarnessTabProps {
  state: HarnessStateResponse | null;
  onStateUpdated: (next: HarnessStateResponse) => void;
}

const DEFAULT_HIGHLIGHTS = [
  "Keep plans concise, ordered by impact, and verified live.",
  "Run isolated subagents cleanly before changing shared code.",
  "Capture reusable lessons so tools and skills improve over time.",
];

export function HarnessTab({ state, onStateUpdated }: HarnessTabProps) {
  const [syncing, setSyncing] = useState(false);
  const [updatingRadar, setUpdatingRadar] = useState(false);

  const sync = state?.sync;
  const sota = state?.sota;
  const lessons = state?.harnessSquared?.recentEntries || [];
  const allSynced = Boolean(sync?.ok);

  const handleSyncAll = async () => {
    if (syncing) return;
    setSyncing(true);
    try {
      const res = await syncAllHarnesses();
      if (state && res.sync) {
        onStateUpdated({ ...state, sync: res.sync });
      }
      toast.success("All harnesses synced");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Harness sync failed");
    } finally {
      setSyncing(false);
    }
  };

  const handleCheckUpdates = async () => {
    if (updatingRadar) return;
    setUpdatingRadar(true);
    try {
      const res = await refreshSotaRadar();
      if (state && res.sota) {
        onStateUpdated({ ...state, sota: res.sota });
      }
      toast.success("Baseline refreshed from latest research");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not check updates");
    } finally {
      setUpdatingRadar(false);
    }
  };

  const highlights = (() => {
    const pillars = sota?.architecture?.pillars || [];
    if (pillars.length > 0) {
      return pillars.slice(0, 4).map((p) => {
        const cleanTitle = maskHome(p.title).replace(/\s*\([^)]*\)/g, "").trim();
        const firstDetail = maskHome(p.bullets?.[0]?.detail || p.bullets?.[0]?.title || "")
          .replace(/\b[A-Z0-9_-]+\.md\b/g, "the baseline")
          .replace(/\b(?:ponytail|ultra-loop|house-frontend)\b/gi, "simple workflow")
          .replace(/\s+/g, " ")
          .trim();
        const shortDetail = firstDetail.length > 130 ? `${firstDetail.slice(0, 127).trimEnd()}…` : firstDetail;
        return shortDetail ? `${cleanTitle}: ${shortDetail}` : cleanTitle;
      });
    }
    return DEFAULT_HIGHLIGHTS;
  })();

  return (
    <div className="space-y-3" data-testid="harness-tab-content">
      {/* 1. Synced Everywhere Card */}
      <section
        aria-labelledby="harness-sync-heading"
        data-testid="harness-sync-card"
        className="rounded-card border border-hairline bg-surface p-3.5 shadow-card space-y-3"
      >
        <div className="flex items-start justify-between gap-2">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <Layers className="size-4 text-info-foreground" strokeWidth={1.5} />
              <h2 id="harness-sync-heading" className="text-[14px] font-medium text-ink">
                Synced everywhere
              </h2>
            </div>
            <p className="text-[13px] text-ink-2">
              Your rules and skills stay identical across every assistant.
            </p>
          </div>
          <Badge variant={allSynced ? "success" : "warning"} size="lg" className="shrink-0">
            {allSynced ? "Synced" : "Needs sync"}
          </Badge>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {(sync?.harnesses || []).map((h) => (
            <Pill key={h.id} variant={h.synced ? "success" : "secondary"}>
              <CheckCircle2 className="size-3" strokeWidth={1.5} />
              <span>{h.label}</span>
            </Pill>
          ))}
          {(!sync?.harnesses || sync.harnesses.length === 0) && (
            <>
              <Pill variant="secondary">Antigravity</Pill>
              <Pill variant="secondary">OpenCode</Pill>
              <Pill variant="secondary">Claude Code</Pill>
              <Pill variant="secondary">Hermes</Pill>
            </>
          )}
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-hairline pt-2.5">
          <span className="font-mono text-[12px] text-ink-3 tabular-nums">
            {sync?.checkedAt ? `Checked ${formatRelativeTime(sync.checkedAt)}` : "Ready"}
          </span>
          <Button
            variant="outline"
            size="sm"
            loading={syncing}
            data-testid="harness-sync-all-btn"
            className="fleet-press"
            onClick={handleSyncAll}
          >
            <RefreshCw className="size-3.5" strokeWidth={1.5} />
            <span>Sync all</span>
          </Button>
        </div>
      </section>

      {/* 2. Research Baseline Card */}
      <section
        aria-labelledby="harness-baseline-heading"
        data-testid="harness-baseline-card"
        className="rounded-card border border-hairline bg-surface p-3.5 shadow-card space-y-3"
      >
        <div className="flex items-start justify-between gap-2">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <Compass className="size-4 text-icon" strokeWidth={1.5} />
              <h2 id="harness-baseline-heading" className="text-[14px] font-medium text-ink">
                Research baseline
              </h2>
            </div>
            <p className="text-[13px] text-ink-2">
              {sota?.generatedAt
                ? `Updated ${formatRelativeTime(sota.generatedAt) || sota.generatedAt}`
                : "Grounded in current agent engineering standards"}
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            loading={updatingRadar}
            data-testid="harness-check-updates-btn"
            className="fleet-press shrink-0"
            onClick={handleCheckUpdates}
          >
            <span>Check for updates</span>
          </Button>
        </div>

        <ul className="space-y-1.5 text-[14px] text-ink">
          {highlights.map((line, i) => (
            <li key={i} className="leading-snug text-ink-2">
              {line}
            </li>
          ))}
        </ul>

        {sota?.baselinePrompt && (
          <details className="border-t border-hairline pt-2.5 text-[13px]">
            <summary className="cursor-pointer font-medium text-ink select-none">
              Read full baseline
            </summary>
            <p className="mt-2 whitespace-pre-wrap leading-relaxed text-ink-2">
              {maskHome(sota.baselinePrompt)}
            </p>
          </details>
        )}
      </section>

      {/* 3. Lessons Learned Card */}
      <section
        aria-labelledby="harness-lessons-heading"
        data-testid="harness-lessons-card"
        className="rounded-card border border-hairline bg-surface p-3.5 shadow-card space-y-2.5"
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <BookOpen className="size-4 text-icon" strokeWidth={1.5} />
            <h2 id="harness-lessons-heading" className="text-[14px] font-medium text-ink">
              Lessons learned
            </h2>
          </div>
          <span className="text-[12px] text-ink-3">
            <span className="font-mono tabular-nums">
              {state?.harnessSquared?.totalEntries ?? lessons.length}
            </span>{" "}
            saved
          </span>
        </div>

        {lessons.length > 0 ? (
          <ul className="divide-y divide-hairline">
            {lessons.slice(0, 5).map((entry) => (
              <li key={`${entry.domain}-${entry.slug}`} className="py-2 first:pt-0 last:pb-0 space-y-0.5">
                <p className="text-[14px] font-medium text-ink">{maskHome(entry.title)}</p>
                <p className="text-[13px] text-ink-2">{maskHome(entry.lesson || entry.cue)}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-[13px] text-ink-2">
            Lessons captured from completed runs appear here automatically.
          </p>
        )}
      </section>
    </div>
  );
}
