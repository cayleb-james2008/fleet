import {
  BarChart3,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Compass,
  FileText,
  Layers,
  RefreshCw,
  Send,
  TrendingUp,
  Wrench,
} from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Pill } from "@/components/kibo-ui/pill";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { deliverTeamNote, formatRelativeTime, maskHome } from "@/lib/humanize";
import { refreshSotaRadar, syncAllHarnesses, synthesizeContextPortfolio } from "@/sidecar";
import type { HarnessStateResponse, SkillRecommendation, SwarmSnapshot } from "@/types";

interface HarnessTabProps {
  state: HarnessStateResponse | null;
  onStateUpdated: (next: HarnessStateResponse) => void;
  snap?: SwarmSnapshot | null;
  onRefresh?: () => void;
}

const DEFAULT_HIGHLIGHTS = [
  "Keep plans concise, ordered by impact, and verified live.",
  "Run isolated subagents cleanly before changing shared code.",
  "Capture reusable lessons so tools and skills improve over time.",
];

export function HarnessTab({ state, onStateUpdated, snap, onRefresh }: HarnessTabProps) {
  const [syncing, setSyncing] = useState(false);
  const [updatingRadar, setUpdatingRadar] = useState(false);
  const [checkingParity, setCheckingParity] = useState(false);
  const [refreshingContext, setRefreshingContext] = useState(false);
  const [briefOpen, setBriefOpen] = useState(false);
  const [sharingSkill, setSharingSkill] = useState<string | null>(null);

  const sync = state?.sync;
  const swarmUpstream = state?.swarmUpstream;
  const sota = state?.sota;
  const contextPortfolio = state?.contextPortfolio;
  const promotionHealth = state?.promotionHealth;
  const maturityScore = state?.maturityScore;
  const recommendedSkills = state?.recommendedSkills || [];
  const lessons = state?.harnessSquared?.recentEntries || [];
  const allSynced = Boolean(sync?.ok);

  const swarmId = snap?.conversationId || snap?.swarm || "";
  const activeMembers = (snap?.members || []).filter((m) => !m.killed);
  const coordinator =
    activeMembers.find((m) => m.role === "coordinator" || m.name === "coordinator") || activeMembers[0];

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
      if (state) {
        onStateUpdated({
          ...state,
          ...(res.sota ? { sota: res.sota } : {}),
          ...(res.swarmUpstream ? { swarmUpstream: res.swarmUpstream } : {}),
        });
      }
      toast.success("Baseline refreshed from latest research");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not check updates");
    } finally {
      setUpdatingRadar(false);
    }
  };

  const handleCheckSwarmParity = async () => {
    if (checkingParity) return;
    setCheckingParity(true);
    try {
      const res = await refreshSotaRadar("swarm");
      if (state && res.swarmUpstream) {
        onStateUpdated({ ...state, swarmUpstream: res.swarmUpstream });
      }
      toast.success(
        res.swarmUpstream?.drifted
          ? "Built-in Swarm updates detected"
          : "Built-in Swarm parity checked",
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not check Swarm parity");
    } finally {
      setCheckingParity(false);
    }
  };

  const handleRefreshContext = async () => {
    if (refreshingContext) return;
    setRefreshingContext(true);
    try {
      const res = await synthesizeContextPortfolio();
      if (state && res.contextPortfolio) {
        onStateUpdated({ ...state, contextPortfolio: res.contextPortfolio });
      }
      toast.success("Personal context refreshed");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not refresh context");
    } finally {
      setRefreshingContext(false);
    }
  };

  const handleShareSkill = async (skill: SkillRecommendation) => {
    if (sharingSkill) return;
    setSharingSkill(skill.name);
    try {
      const text = `Suggested skill: ${skill.name} (${skill.kind}) — ${maskHome(skill.reason)}`;
      const result = await deliverTeamNote({
        swarmId,
        targetConvId: coordinator?.conversation_id,
        text,
        canSendMessage: snap?.capabilities?.canSendMessage,
      });
      toast.success(
        result === "copied"
          ? `Copied "${skill.name}" suggestion for team chat`
          : `Shared "${skill.name}" with your team`,
      );
      onRefresh?.();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not share skill");
    } finally {
      setSharingSkill(null);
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
              <Layers className="size-4 shrink-0 text-info-foreground" strokeWidth={1.5} />
              <h2 id="harness-sync-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
                Synced everywhere
              </h2>
            </div>
            <p className="max-w-[65ch] text-[13px] text-ink-2">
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
              <Pill variant="secondary">Codex</Pill>
            </>
          )}
          {sync?.runtimeHealth?.memory && (
            <Pill
              variant={sync.runtimeHealth.memory.ok ? "success" : "secondary"}
              title={maskHome(sync.runtimeHealth.memory.detail)}
            >
              <span>Memory</span>
            </Pill>
          )}
          {sync?.runtimeHealth?.updates && (
            <Pill
              variant={sync.runtimeHealth.updates.ok ? "success" : "secondary"}
              title={maskHome(sync.runtimeHealth.updates.detail)}
            >
              <span>Auto-update</span>
            </Pill>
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

      {/* 1b. Swarm Upstream Parity Card */}
      <section
        aria-labelledby="harness-swarm-upstream-heading"
        data-testid="harness-swarm-upstream-card"
        className="rounded-card border border-hairline bg-surface p-3.5 shadow-card space-y-2.5"
      >
        <div className="flex items-start justify-between gap-2">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <TrendingUp className="size-4 shrink-0 text-info-foreground" strokeWidth={1.5} />
              <h2 id="harness-swarm-upstream-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
                Swarm upstream parity
              </h2>
            </div>
            <p className="max-w-[65ch] text-[13px] text-ink-2">
              {maskHome(
                swarmUpstream?.summary ||
                  "Watches Antigravity's built-in Swarm sidecar for upstream routes, flags, or UI changes.",
              )}
            </p>
          </div>
          <Badge
            variant={
              swarmUpstream?.status === "drift"
                ? "warning"
                : swarmUpstream?.status === "synced"
                  ? "success"
                  : "secondary"
            }
            size="lg"
            className="shrink-0"
          >
            {swarmUpstream?.status === "drift"
              ? "Updates detected"
              : swarmUpstream?.status === "synced"
                ? "In sync"
                : "Unavailable"}
          </Badge>
        </div>

        {swarmUpstream?.drifted && (
          <div className="flex flex-wrap gap-1.5">
            {swarmUpstream.changedFiles.map((f) => (
              <Badge key={`chg-${f}`} variant="warning" size="sm" className="font-mono">
                {f}
              </Badge>
            ))}
            {swarmUpstream.addedFiles.map((f) => (
              <Badge key={`add-${f}`} variant="info" size="sm" className="font-mono">
                +{f}
              </Badge>
            ))}
            {swarmUpstream.newRoutes.map((r) => (
              <Badge key={`rt-${r}`} variant="info" size="sm" className="font-mono">
                {r}
              </Badge>
            ))}
          </div>
        )}

        <div className="flex items-center justify-between gap-2 border-t border-hairline pt-2.5">
          <span className="font-mono text-[12px] text-ink-3 tabular-nums">
            {swarmUpstream?.checkedAt ? `Checked ${formatRelativeTime(swarmUpstream.checkedAt)}` : "Baseline loaded"}
          </span>
          <Button
            variant="outline"
            size="sm"
            loading={checkingParity}
            data-testid="harness-check-parity-btn"
            className="fleet-press"
            onClick={handleCheckSwarmParity}
          >
            <RefreshCw className="size-3.5" strokeWidth={1.5} />
            <span>Check parity</span>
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
              <Compass className="size-4 shrink-0 text-icon" strokeWidth={1.5} />
              <h2 id="harness-baseline-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
                Research baseline
              </h2>
            </div>
            <p className="text-[13px] text-ink-2 tabular-nums">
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
            <li key={i} className="max-w-[65ch] leading-snug text-ink-2">
              {line}
            </li>
          ))}
        </ul>

        {sota?.baselinePrompt && (
          <details className="border-t border-hairline pt-2.5 text-[13px]">
            <summary className="cursor-pointer rounded-sm font-medium text-ink select-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
              Read full baseline
            </summary>
            <p className="mt-2 max-w-[65ch] whitespace-pre-wrap leading-relaxed text-ink-2">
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
            <BookOpen className="size-4 shrink-0 text-icon" strokeWidth={1.5} />
            <h2 id="harness-lessons-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
              Lessons learned
            </h2>
          </div>
          <span className="text-[12px] text-ink-3 tabular-nums">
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
                <p className="max-w-[65ch] text-[14px] font-medium text-ink">{maskHome(entry.title)}</p>
                <p className="max-w-[65ch] text-[13px] text-ink-2">{maskHome(entry.lesson || entry.cue)}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="max-w-[65ch] text-[13px] text-ink-2">
            Lessons captured from completed runs appear here automatically.
          </p>
        )}
      </section>

      {/* 4. Personal Context (7-Layer Read-Only Portfolio) */}
      <section
        aria-labelledby="harness-context-heading"
        data-testid="harness-context-card"
        className="rounded-card border border-hairline bg-surface p-3.5 shadow-card space-y-3"
      >
        <div className="flex items-start justify-between gap-2">
          <div className="space-y-0.5 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <FileText className="size-4 shrink-0 text-info-foreground" strokeWidth={1.5} />
              <h2 id="harness-context-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
                Personal context
              </h2>
              <Badge variant={contextPortfolio?.ok ? "success" : "secondary"} size="sm" className="tabular-nums">
                {`${contextPortfolio?.layersPresent ?? 0}/${contextPortfolio?.layersExpected ?? 7} layers (read-only)`}
              </Badge>
            </div>
            <p className="max-w-[65ch] text-[13px] text-ink-2 tabular-nums">
              {contextPortfolio?.synthesizedAt
                ? `Updated ${formatRelativeTime(contextPortfolio.synthesizedAt) || contextPortfolio.synthesizedAt}${contextPortfolio.stale ? " (stale)" : " (fresh)"}`
                : "7-layer read-only context across active projects and standards."}
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            loading={refreshingContext}
            data-testid="harness-refresh-context-btn"
            className="fleet-press shrink-0"
            onClick={handleRefreshContext}
          >
            <RefreshCw className="size-3.5" strokeWidth={1.5} />
            <span>Refresh Context</span>
          </Button>
        </div>

        {contextPortfolio?.briefPreview && (
          <div className="border-t border-hairline pt-2.5 space-y-2">
            <button
              type="button"
              aria-expanded={briefOpen}
              data-testid="harness-context-preview-toggle"
              onClick={() => setBriefOpen((v) => !v)}
              className="flex w-full cursor-pointer items-center justify-between gap-2 rounded-sm text-left text-[13px] font-medium text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <span>Living brief preview</span>
              <span className="shrink-0 text-icon" aria-hidden="true">
                {briefOpen ? <ChevronUp className="size-4" strokeWidth={1.5} /> : <ChevronDown className="size-4" strokeWidth={1.5} />}
              </span>
            </button>
            {briefOpen && (
              <p
                data-testid="harness-context-preview-body"
                className="max-w-[65ch] whitespace-pre-wrap text-[13px] leading-relaxed text-ink-2"
              >
                {maskHome(contextPortfolio.briefPreview)}
              </p>
            )}
          </div>
        )}
      </section>

      {/* 5. Memory Promotion Health */}
      <section
        aria-labelledby="harness-promotion-heading"
        data-testid="harness-promotion-card"
        className="rounded-card border border-hairline bg-surface p-3.5 shadow-card space-y-3"
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <TrendingUp className="size-4 shrink-0 text-icon" strokeWidth={1.5} />
            <h2 id="harness-promotion-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
              Memory promotion health
            </h2>
          </div>
          <span className="font-mono text-[12px] text-ink-2 tabular-nums">
            {promotionHealth
              ? `${promotionHealth.promotedSkills}/${promotionHealth.totalEntries} promoted`
              : "0/0 promoted"}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <Pill variant="secondary" className="tabular-nums">
            <span>
              Rate {promotionHealth ? `${(promotionHealth.promotionRate * 100).toFixed(1)}%` : "0.0%"}
            </span>
          </Pill>
          <Pill variant={(promotionHealth?.pendingProposals || 0) > 0 ? "warning" : "secondary"} className="tabular-nums">
            <span>{`${promotionHealth?.pendingProposals ?? 0} pending proposals`}</span>
          </Pill>
          <Pill variant="secondary" className="tabular-nums">
            <span>{`${promotionHealth?.taxonomyCounts?.capabilityUplift ?? 0} capability`}</span>
          </Pill>
          <Pill variant="secondary" className="tabular-nums">
            <span>{`${promotionHealth?.taxonomyCounts?.encodedPreference ?? 0} preference`}</span>
          </Pill>
        </div>
      </section>

      {/* 6. Suggested Skills for This Swarm */}
      <section
        aria-labelledby="harness-recommended-skills-heading"
        data-testid="harness-recommended-skills-card"
        className="rounded-card border border-hairline bg-surface p-3.5 shadow-card space-y-2.5"
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Wrench className="size-4 shrink-0 text-icon" strokeWidth={1.5} />
            <h2 id="harness-recommended-skills-heading" className="text-[14px] font-medium tracking-[-0.02em] text-balance text-ink">
              Suggested skills for this swarm
            </h2>
          </div>
          <span className="font-mono text-[12px] text-ink-3 tabular-nums">
            {recommendedSkills.length}
          </span>
        </div>

        {recommendedSkills.length > 0 ? (
          <ul className="divide-y divide-hairline">
            {recommendedSkills.slice(0, 3).map((sk) => (
              <li key={sk.name} className="flex items-start justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[14px] font-medium text-ink">{sk.name}</span>
                    <Badge variant="secondary" size="sm">
                      {sk.kind}
                    </Badge>
                  </div>
                  <p className="max-w-[65ch] text-[13px] text-ink-2">{maskHome(sk.reason)}</p>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  loading={sharingSkill === sk.name}
                  data-testid={`share-skill-${sk.name}`}
                  className="fleet-press shrink-0"
                  onClick={() => void handleShareSkill(sk)}
                >
                  <Send className="size-3.5" strokeWidth={1.5} />
                  <span>Share to team</span>
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="max-w-[65ch] text-[13px] text-ink-2">
            Skill suggestions appear automatically when an active goal is matched against local skills.
          </p>
        )}
      </section>

      {/* 7. Workspace Readiness (6-Dimension Maturity Bar Card) */}
      <section
        aria-labelledby="harness-maturity-heading"
        data-testid="harness-maturity-card"
        className="rounded-card border border-hairline bg-surface p-3.5 shadow-card space-y-3"
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <BarChart3 className="size-4 shrink-0 text-info-foreground" strokeWidth={1.5} />
            <h2 id="harness-maturity-heading" className="text-[14px] font-medium tracking-[-0.02em] text-ink truncate">
              Workspace readiness
            </h2>
            {maturityScore?.workspace && (
              <Badge variant="secondary" size="sm">
                {maskHome(maturityScore.workspace)}
              </Badge>
            )}
          </div>
          <span className="shrink-0 font-mono text-[13px] font-medium text-ink tabular-nums">
            {`${maturityScore?.overall ?? 0}/100`}
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2.5">
          {[
            { label: "Context", value: maturityScore?.dimensions?.contextReadiness ?? 0 },
            { label: "Contracts", value: maturityScore?.dimensions?.verificationContracts ?? 0 },
            { label: "Skills", value: maturityScore?.dimensions?.skillCoverage ?? 0 },
            { label: "Guardrails", value: maturityScore?.dimensions?.runtimeGuardrails ?? 0 },
            { label: "Cost & routing", value: maturityScore?.dimensions?.costAndRouting ?? 0 },
            { label: "Loops", value: maturityScore?.dimensions?.autonomousLoops ?? 0 },
          ].map((dim) => {
            const pct = Math.max(0, Math.min(100, Math.round(dim.value)));
            return (
              <div key={dim.label} className="space-y-1">
                <div className="flex items-center justify-between text-[12px]">
                  <span className="text-ink-2">{dim.label}</span>
                  <span className="font-mono text-ink tabular-nums">{pct}</span>
                </div>
                <div
                  role="progressbar"
                  aria-label={`${dim.label} readiness`}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={pct}
                  className="h-1.5 w-full overflow-hidden rounded-full bg-track"
                >
                  <div
                    className={pct >= 75 ? "h-full rounded-full bg-success" : "h-full rounded-full bg-blue"}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
