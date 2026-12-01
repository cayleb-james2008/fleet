import { useEffect, useMemo, useState } from "../hooks";
import {
  ArrowUpRight,
  BookOpen,
  CheckCircle2,
  ClipboardCopy,
  Compass,
  RefreshCw,
  Search,
  Send,
  Wrench,
} from "../icons";
import {
  fetchHarnessState,
  recallHarnessLessons,
  refreshSotaRadar,
  sendSwarmControl,
  syncAllHarnesses,
} from "../sidecar";
import type {
  HarnessExperienceEntry,
  HarnessStateResponse,
  SwarmSnapshot,
} from "../types";
import { Badge, Button, Card, Input, Pill, canLiveNudge, copyText, maskHome, notifyDispatch, toast } from "../ui";

function isSafeExternalUrl(raw?: string): boolean {
  if (!raw) return false;
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

export function HarnessView({
  snap,
  harnessStateProp,
  onHarnessStateChange,
  onJumpToBoardSeq,
  onRefreshSwarm,
}: {
  snap: SwarmSnapshot | null;
  harnessStateProp?: HarnessStateResponse | null;
  onHarnessStateChange?: (state: HarnessStateResponse) => void;
  onJumpToBoardSeq?: (seq: number, agent?: string) => void;
  onRefreshSwarm?: () => void;
}) {
  const swarmId = snap?.swarm || snap?.conversationId || null;
  const [state, setState] = useState<HarnessStateResponse | null>(harnessStateProp ?? null);
  const [loading, setLoading] = useState(!harnessStateProp);
  const [error, setError] = useState("");

  const [syncing, setSyncing] = useState(false);
  const [syncReportText, setSyncReportText] = useState("");
  const [refreshingRadar, setRefreshingRadar] = useState(false);
  const [selectedDomain, setSelectedDomain] = useState<string>("all");

  const [recallQuery, setRecallQuery] = useState("");
  const [recallTop, setRecallTop] = useState<number>(6);
  const [recalling, setRecalling] = useState(false);
  const [recallResults, setRecallResults] = useState<HarnessExperienceEntry[] | null>(null);
  const [recallSource, setRecallSource] = useState("");
  const [domainFilter, setDomainFilter] = useState<string>("all");
  const [postingId, setPostingId] = useState<string>("");

  useEffect(() => {
    if (harnessStateProp) {
      setState(harnessStateProp);
      setLoading(false);
    }
  }, [harnessStateProp]);

  const loadState = async () => {
    setLoading(true);
    setError("");
    try {
      const next = await fetchHarnessState(swarmId);
      setState(next);
      onHarnessStateChange?.(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load harness status");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const propSwarm = harnessStateProp?.harnessSquared?.swarmTrace?.swarmId ?? null;
    if (harnessStateProp?.ok && propSwarm === (swarmId ?? null)) return;
    void loadState();
  }, [swarmId]);

  const handleSyncAll = async () => {
    if (syncing) return;
    setSyncing(true);
    setSyncReportText("");
    try {
      const res = await syncAllHarnesses();
      if (res.report) {
        setSyncReportText(
          `Synced ${res.report.canonicalSkillCount} canonical skills across ${res.report.adaptersUpdated} harness adapters (${res.report.createdCount} created, ${res.report.updatedCount} updated).`,
        );
      } else {
        setSyncReportText(res.ok ? "Cross-harness sync complete." : res.error || "Sync reported warnings.");
      }
      if (res.sync && state) {
        const next: HarnessStateResponse = { ...state, sync: res.sync };
        setState(next);
        onHarnessStateChange?.(next);
      } else {
        await loadState();
      }
      if (res.ok) toast.success("All harnesses synced");
      else toast.error(res.error || "Harness sync reported warnings");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Harness sync failed");
    } finally {
      setSyncing(false);
    }
  };

  const handleRefreshRadar = async () => {
    if (refreshingRadar) return;
    setRefreshingRadar(true);
    try {
      const topic = selectedDomain !== "all" ? selectedDomain : "";
      const res = await refreshSotaRadar(topic);
      if (res.sota && state) {
        const next: HarnessStateResponse = { ...state, sota: res.sota };
        setState(next);
        onHarnessStateChange?.(next);
      } else {
        await loadState();
      }
      if (res.ok) toast.success("SOTA radar refreshed");
      else toast.error(res.error || "Radar refresh failed");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Radar refresh failed");
    } finally {
      setRefreshingRadar(false);
    }
  };

  const handleRecall = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const q = recallQuery.trim();
    if (!q || recalling) return;
    setRecalling(true);
    try {
      const res = await recallHarnessLessons(q, recallTop);
      setRecallResults(res.results || []);
      setRecallSource(res.source || "");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Harness² recall failed");
    } finally {
      setRecalling(false);
    }
  };

  const canPost = Boolean(swarmId && snap && canLiveNudge(snap));

  const postToBoard = async (id: string, message: string, copyLabel: string) => {
    if (!canPost || !swarmId) {
      await copyText(message, copyLabel);
      return;
    }
    setPostingId(id);
    try {
      const res = await sendSwarmControl({
        op: "board_post",
        conversationId: swarmId,
        text: message,
      });
      notifyDispatch(res, "post to board");
      onRefreshSwarm?.();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to post to board");
    } finally {
      setPostingId("");
    }
  };

  const sync = state?.sync;
  const sota = state?.sota;
  const h2 = state?.harnessSquared;
  const harnesses = sync?.harnesses || [];
  const pillars = sota?.architecture?.pillars || [];
  const radarDomains = sota?.radar?.domains || [];

  const filteredRadarDomains = useMemo(() => {
    return selectedDomain === "all" ? radarDomains : radarDomains.filter((d) => d.id === selectedDomain);
  }, [radarDomains, selectedDomain]);

  const filteredExperiences = useMemo(() => {
    const items = h2?.recentEntries || [];
    if (domainFilter === "all") return items;
    return items.filter((item) => item.domain === domainFilter);
  }, [h2?.recentEntries, domainFilter]);

  const baselinePromptText = useMemo(() => {
    if (sota?.baselinePrompt) return sota.baselinePrompt;
    const lines = [
      `## SOTA Research Architecture Baseline${sota?.generatedAt ? ` (${sota.generatedAt})` : ""}`,
      ...pillars.slice(0, 6).map((p) => `- **${p.title}**: ${(p.bullets?.[0]?.detail || "").trim()}`),
    ];
    return lines.join("\n");
  }, [sota?.baselinePrompt, sota?.generatedAt, pillars]);

  const formatLessonPost = (l: Pick<HarnessExperienceEntry, "domain" | "slug" | "cue" | "lesson">) =>
    `Harness²: Recall [${l.domain}/${l.slug}] — ${l.cue ? `${l.cue}: ` : ""}${l.lesson}`;

  return (
    <div className="space-y-4" data-testid="harness-view">
      {/* Header Row */}
      <div className="row flex-wrap gap-2">
        <div className="f1 gap-2">
          <Wrench className="h-4 w-4 text-info" />
          <h2 className="h2">Cross-Harness, SOTA Baseline &amp; Harness²</h2>
        </div>
        <Button variant="outline" onClick={() => void loadState()} disabled={loading} data-testid="harness-refresh-btn">
          <RefreshCw className={loading ? "motion-safe:animate-spin" : undefined} />
          Refresh
        </Button>
      </div>

      {error && (
        <Card role="alert" className="p-3 border-danger bg-bad-soft text-[13px] text-danger">
          {maskHome(error)}
        </Card>
      )}

      {/* 1. Cross-Harness Sync Strip */}
      <section aria-labelledby="harness-sync-heading" className="space-y-2" data-testid="harness-sync-section">
        <div className="row flex-wrap gap-2">
          <div className="f1 gap-2">
            <h3 id="harness-sync-heading" className="h2">Cross-Harness Sync</h3>
            {(() => {
              const installed = harnesses.filter((h) => h.installed);
              const allInstalledSynced = installed.length > 0 && installed.every((h) => h.synced);
              const green = Boolean(sync?.ok || allInstalledSynced);
              return (
                <Badge tone={green ? "success" : "neutral"}>
                  {sync?.available === false ? "Portable fallback" : sync?.ok ? "Doctor green" : allInstalledSynced ? `${installed.length}/${installed.length} synced` : "Check sync"}
                </Badge>
              );
            })()}
            {typeof sync?.canonicalSkillsCount === "number" && (
              <span className="t3 num">{sync.canonicalSkillsCount} canonical skills</span>
            )}
            {sync?.checkedAt && <span className="t3 mono num">{sync.checkedAt.slice(0, 19).replace("T", " ")}</span>}
          </div>
          <Button variant="primary" disabled={syncing} onClick={() => void handleSyncAll()} data-testid="harness-sync-btn">
            <RefreshCw className={syncing ? "motion-safe:animate-spin" : undefined} />
            {syncing ? "Syncing..." : "Sync All"}
          </Button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
          {harnesses.map((h) => {
            const tone = !h.installed ? "neutral" : h.synced ? "success" : "warning";
            const statusText = !h.installed ? "Not installed" : h.synced ? "Synced" : "Needs sync";
            return (
              <Card key={h.id} data-testid={`harness-card-${h.id}`} className="p-3 space-y-1.5">
                <div className="row gap-1.5">
                  <span className="text-[14px] font-semibold text-ink">{h.label || h.id}</span>
                  <Badge tone={tone}>{statusText}</Badge>
                </div>
                <div className="text-[12px] text-ink-2 num space-y-0.5">
                  <p>{h.skillCount} skills · {h.symlinkCount} links</p>
                  <p>{h.fleetSkillLinked ? "Fleet skill linked" : "Fleet skill unlinked"}</p>
                  {h.skillDir && (
                    <p className="t3 mono truncate" title={maskHome(h.skillDir)}>
                      {maskHome(h.skillDir)}
                    </p>
                  )}
                </div>
              </Card>
            );
          })}
        </div>

        {sync?.error && (
          <Card className="p-2.5 bg-warn-soft border-warn text-[12px] text-ink-2">
            {maskHome(sync.error)}
          </Card>
        )}

        {syncReportText && (
          <Card className="p-2.5 bg-board text-[12px] text-ink-2 mono whitespace-pre-wrap break-words" data-testid="harness-sync-report">
            {maskHome(syncReportText)}
          </Card>
        )}
      </section>

      {/* 2. SOTA Research Baseline */}
      <section aria-labelledby="sota-heading" className="space-y-2" data-testid="harness-sota-section">
        <div className="row flex-wrap gap-2">
          <div className="f1 gap-2">
            <Compass className="h-4 w-4 text-info" />
            <h3 id="sota-heading" className="h2">SOTA Research Baseline</h3>
            {sota?.generatedAt && <span className="t3 mono num">Updated {sota.generatedAt.slice(0, 10)}</span>}
          </div>
          <div className="f1 flex-wrap">
            <Button variant="outline" onClick={() => void copyText(baselinePromptText, "Baseline prompt copied")} data-testid="harness-copy-baseline">
              <ClipboardCopy />
              Copy Baseline Prompt
            </Button>
            <Button variant="outline" disabled={refreshingRadar} onClick={() => void handleRefreshRadar()} data-testid="harness-radar-btn">
              <RefreshCw className={refreshingRadar ? "motion-safe:animate-spin" : undefined} />
              {refreshingRadar ? "Refreshing..." : "Refresh Radar"}
            </Button>
          </div>
        </div>

        {pillars.length > 0 && (
          <Card className="p-3 space-y-2" data-testid="sota-pillars-card">
            <div className="row flex-wrap gap-2">
              <span className="text-[13px] font-semibold text-ink">Architecture Pillars ({pillars.length})</span>
              <span className="t3">Planner, evaluator, context hygiene, and tool verification</span>
            </div>
            <div className="divide-y divide-hairline">
              {pillars.slice(0, 6).map((p) => (
                <div key={p.id || p.title} className="py-1.5 first:pt-0 last:pb-0 space-y-0.5">
                  <p className="text-[13px] font-medium text-ink">{p.title}</p>
                  {(p.bullets || []).slice(0, 2).map((b, idx) => (
                    <p key={idx} className="text-[12px] text-ink-2">
                      {b.title ? <span className="font-medium text-ink">{b.title}: </span> : null}
                      {maskHome(b.detail)}
                    </p>
                  ))}
                </div>
              ))}
            </div>
          </Card>
        )}

        {radarDomains.length > 0 && (
          <div className="space-y-2">
            <div className="wrap gap-1.5" role="group" aria-label="Filter radar domains">
              <Pill active={selectedDomain === "all"} onClick={() => setSelectedDomain("all")}>
                All domains ({radarDomains.length})
              </Pill>
              {radarDomains.map((d) => (
                <Pill key={d.id} active={selectedDomain === d.id} onClick={() => setSelectedDomain(d.id)}>
                  {d.label || d.id.replace(/_/g, " ")}
                </Pill>
              ))}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {filteredRadarDomains.flatMap((d) =>
                (d.repos || []).slice(0, 4).map((r) => (
                  <Card key={`${d.id}:${r.fullName}`} className="p-3 space-y-1.5">
                    <div className="row gap-2">
                      <span className="text-[13px] font-semibold text-ink truncate">{r.fullName}</span>
                      <div className="f1 shrink-0">
                        {typeof r.stars === "number" && r.stars > 0 && (
                          <Badge tone="neutral" className="num">★ {r.stars.toLocaleString()}</Badge>
                        )}
                        <Badge tone="info">{d.label || d.id.replace(/_/g, " ")}</Badge>
                      </div>
                    </div>
                    {r.description && <p className="text-[12px] text-ink-2 line-clamp-2">{r.description}</p>}
                    {isSafeExternalUrl(r.url) && (
                      <a
                        href={r.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[12px] font-medium text-info hover:underline"
                      >
                        View repository
                        <ArrowUpRight className="h-3 w-3" />
                      </a>
                    )}
                  </Card>
                )),
              )}
            </div>
          </div>
        )}
      </section>

      {/* 3. Harness² Recursive Self-Improvement (RSI) */}
      <section aria-labelledby="h2-heading" className="space-y-3" data-testid="harness-squared-section">
        <div className="row flex-wrap gap-2">
          <div className="f1 gap-2">
            <BookOpen className="h-4 w-4 text-info" />
            <h3 id="h2-heading" className="h2">Harness² Recursive Self-Improvement</h3>
            <Badge tone="violet" className="num">{h2?.totalEntries ?? 0} lessons</Badge>
            <Badge tone={(h2?.proposals?.length ?? 0) > 0 ? "warning" : "neutral"} className="num">
              {h2?.proposals?.length ?? 0} proposals
            </Badge>
          </div>
        </div>

        {/* Interactive Recall Bar */}
        <Card className="p-3 space-y-2.5">
          <form onSubmit={(e) => void handleRecall(e)} className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="h-3.5 w-3.5 text-ink-3 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <Input
                value={recallQuery}
                onChange={(e) => setRecallQuery(e.target.value)}
                placeholder="Recall lessons across domains (e.g. sidecar, worktree, verification)"
                aria-label="Recall lessons query"
                data-testid="harness-recall-input"
                className="pl-8"
              />
            </div>
            <select
              aria-label="Maximum recall results"
              value={recallTop}
              onChange={(e) => setRecallTop(Number(e.target.value) || 6)}
              className="h-8 rounded-chip border border-hairline-s bg-surface px-2 text-[13px] text-ink cursor-pointer"
            >
              <option value={4}>Top 4</option>
              <option value={6}>Top 6</option>
              <option value={12}>Top 12</option>
            </select>
            <Button type="submit" variant="primary" disabled={recalling || !recallQuery.trim()} data-testid="harness-recall-btn">
              <Search />
              {recalling ? "Recalling..." : "Recall"}
            </Button>
          </form>

          {recallResults && (
            <div className="space-y-2 pt-1 border-t border-hairline" data-testid="harness-recall-results">
              <div className="row text-[12px] text-ink-2">
                <span className="font-medium text-ink">
                  {recallResults.length} matching {recallResults.length === 1 ? "lesson" : "lessons"}
                </span>
                {recallSource && <span className="t3 mono">source: {recallSource}</span>}
              </div>
              {recallResults.length === 0 ? (
                <p className="text-[13px] text-ink-2">No lessons matched &ldquo;{recallQuery}&rdquo;.</p>
              ) : (
                <div className="divide-y divide-hairline">
                  {recallResults.map((r, i) => {
                    const postId = `recall-${i}`;
                    const msg = formatLessonPost(r);
                    return (
                      <div key={`${r.domain}:${r.slug}:${i}`} className="py-2 first:pt-0 last:pb-0 space-y-1">
                        <div className="row flex-wrap gap-1.5">
                          <div className="f1 gap-1.5 min-w-0">
                            <Badge tone="violet">{r.domain}</Badge>
                            <span className="text-[13px] font-semibold text-ink truncate">{r.slug}</span>
                            {typeof r.score === "number" && <span className="t3 num">score {r.score.toFixed(2)}</span>}
                          </div>
                          <Button
                            variant="outline"
                            disabled={postingId === postId}
                            data-testid={`harness-post-lesson-${i}`}
                            onClick={() => void postToBoard(postId, msg, "Lesson copied")}
                          >
                            {canPost ? <Send /> : <ClipboardCopy />}
                            {canPost ? "Post to Swarm Board" : "Copy lesson"}
                          </Button>
                        </div>
                        {r.cue && <p className="text-[12px] font-medium text-ink-2">Cue: {maskHome(r.cue)}</p>}
                        <p className="text-[13px] text-ink break-words">{maskHome(r.lesson)}</p>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </Card>

        {/* Active Swarm Recall/Reflect Trace */}
        {(h2?.swarmTrace?.lines?.length || 0) > 0 && (
          <Card className="p-3 space-y-2" data-testid="harness-swarm-traces">
            <div className="row">
              <span className="text-[13px] font-semibold text-ink">Active Swarm Recall &amp; Reflect Trace</span>
              <Badge tone="info" className="num">{h2!.swarmTrace.lines.length}</Badge>
            </div>
            <div className="divide-y divide-hairline">
              {h2!.swarmTrace.lines.map((tr, i) => (
                <div key={i} className="py-1.5 first:pt-0 last:pb-0 flex items-center justify-between gap-2 text-[12px]">
                  <span className="text-ink truncate min-w-0">
                    {tr.author && <span className="font-semibold">@{tr.author} </span>}
                    {maskHome(tr.text)}
                  </span>
                  {tr.seq > 0 && onJumpToBoardSeq && (
                    <Button variant="ghost" className="num shrink-0" onClick={() => onJumpToBoardSeq(tr.seq)}>
                      #{tr.seq}
                      <ArrowUpRight />
                    </Button>
                  )}
                </div>
              ))}
            </div>
          </Card>
        )}

        {/* Recent EXPERIENCE.md Lessons */}
        {(h2?.recentEntries?.length || 0) > 0 && (
          <div className="space-y-2" data-testid="harness-experience-list">
            <div className="row flex-wrap gap-2">
              <span className="text-[13px] font-semibold text-ink">Recent Experience Library</span>
              <div className="wrap gap-1">
                <Pill active={domainFilter === "all"} onClick={() => setDomainFilter("all")}>
                  All ({h2!.domains.length} domains)
                </Pill>
                {h2!.domains.slice(0, 8).map((d) => (
                  <Pill key={d.domain} active={domainFilter === d.domain} onClick={() => setDomainFilter(d.domain)}>
                    {d.domain} ({d.count})
                  </Pill>
                ))}
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {filteredExperiences.map((l, idx) => {
                const postId = `exp-${idx}`;
                const msg = formatLessonPost(l);
                return (
                  <Card key={`${l.domain}:${l.slug}:${idx}`} className="p-3 space-y-1.5">
                    <div className="row flex-wrap gap-1.5">
                      <div className="f1 gap-1.5 min-w-0">
                        <Badge tone="violet">{l.domain}</Badge>
                        {l.confidence && <Badge tone="success">{l.confidence}</Badge>}
                        {l.date && <span className="t3 mono num">{l.date}</span>}
                      </div>
                      <Button
                        variant="ghost"
                        disabled={postingId === postId}
                        onClick={() => void postToBoard(postId, msg, "Lesson copied")}
                      >
                        {canPost ? <Send /> : <ClipboardCopy />}
                        {canPost ? "Post" : "Copy"}
                      </Button>
                    </div>
                    <p className="text-[13px] font-semibold text-ink truncate">{l.title || l.slug}</p>
                    {l.cue && <p className="text-[12px] text-ink-2">Cue: {maskHome(l.cue)}</p>}
                    <p className="text-[12px] text-ink-2 line-clamp-3">{maskHome(l.lesson)}</p>
                  </Card>
                );
              })}
            </div>
          </div>
        )}

        {/* Proposals Queue */}
        {(h2?.proposals?.length || 0) > 0 && (
          <Card className="p-3 space-y-2" data-testid="harness-proposals-list">
            <div className="row">
              <div className="f1 gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-ok" />
                <span className="text-[13px] font-semibold text-ink">Pending Promotion Proposals</span>
              </div>
              <Badge tone="warning" className="num">{h2!.proposals.length}</Badge>
            </div>
            <div className="divide-y divide-hairline">
              {h2!.proposals.map((p, idx) => (
                <div key={`${p.id}:${idx}`} className="py-2 first:pt-0 last:pb-0 space-y-1">
                  <div className="row flex-wrap gap-1.5">
                    <div className="f1 gap-1.5 min-w-0">
                      <span className="text-[13px] font-medium text-ink truncate">{p.title}</span>
                      {p.status && <Badge tone="neutral">{p.status}</Badge>}
                      {p.target && <Badge tone="info">{p.target}</Badge>}
                    </div>
                    <Button
                      variant="outline"
                      disabled={postingId === `prop-${idx}`}
                      onClick={() =>
                        void postToBoard(
                          `prop-${idx}`,
                          `Harness²: Proposal [${p.target || "rule"}] — ${p.title}: ${p.change}`,
                          "Proposal copied",
                        )
                      }
                    >
                      {canPost ? <Send /> : <ClipboardCopy />}
                      {canPost ? "Post to Swarm Board" : "Copy"}
                    </Button>
                  </div>
                  {p.change && <p className="text-[12px] text-ink-2">{maskHome(p.change)}</p>}
                </div>
              ))}
            </div>
          </Card>
        )}
      </section>
    </div>
  );
}
