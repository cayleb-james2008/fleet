import { useCallback, useEffect, useRef, useState } from "./hooks";
import {
  Activity,
  BookOpen,
  ClipboardCopy,
  Command as CommandIcon,
  GitBranch,
  Inbox,
  Layers,
  Network,
  Plus,
  RefreshCw,
  Rocket,
  Search,
  Settings,
  Shield,
} from "./icons";
import { BoardView, type BoardQuickFilter } from "./components/BoardView";
import { CommandPalette } from "./components/CommandPalette";
import { GraphView } from "./components/GraphView";
import { HarnessView } from "./components/HarnessView";
import { OverviewView } from "./components/OverviewView";
import { PixelCrownLogo } from "./components/RankAvatar";
import { RanksView } from "./components/RanksView";
import { WorktreesView } from "./components/WorktreesView";
import {
  ackTriageItem,
  applyTheme,
  archiveSwarm,
  fetchCheckpoints,
  fetchHarnessState,
  fetchPortfolio,
  fetchSwarmDelta,
  fetchSwarmSnapshot,
  fetchSwarms,
  fetchWorktrees,
  getOps,
  inferThemeFromCssColor,
  isEmbeddedHost,
  isTriageItemAcked,
  mergeSwarmDelta,
  openWorkerConversation,
  postPin,
  readStoredTheme,
  startSwarmPreset,
} from "./sidecar";
import type { HarnessStateResponse, OperatorCommand, PortfolioResponse, SwarmCheckpoint, SwarmSnapshot, SwarmSummary, TabId, ThemeMode, TriageAckAction, TriageItem, WorktreesPayload } from "./types";
import {
  Badge,
  Button,
  Card,
  FleetToaster,
  Input,
  Modal,
  PortfolioDrawer,
  SegmentControl,
  StatusDot,
  Textarea,
  cn,
  copyText,
  downloadTextFile,
  fmtTokens,
  fmtUsd,
  formatSwarmArchive,
  formatSwarmDigest,
  hasControlChars,
  safeFiniteNonNeg,
  toast,
} from "./ui";

const SWARM_PRESETS = [
  ["feature-verifier", "Feature and verifier", "Isolated worktree + verifier check", "/fleet Build on worktree, test, @verifier [done]."],
  ["audit-harden", "Audit and harden", "Run tests and security checks", "/fleet Audit tests, security, UI craft."],
  ["multi-lane", "Parallel lanes", "Shard worktrees with a monitor", "/fleet Shard worktrees with monitor + plan.json."],
].map(([id, title, summary, prompt]) => ({ id, title, summary, prompt }));

const TABS: Array<{ id: TabId; label: string; Icon: typeof Inbox }> = [
  ["overview", "Overview", Inbox],
  ["board", "Board", Activity],
  ["ranks", "Ranks", Shield],
  ["graph", "Graph", Network],
  ["harness", "Harness", BookOpen],
  ["git", "Git", GitBranch],
].map(([id, label, Icon]) => ({ id: id as TabId, label: label as string, Icon: Icon as typeof Inbox }));

const isHostSidecar = (): boolean =>
  typeof window !== "undefined" &&
  !window.sidecar?.standalone &&
  (isEmbeddedHost() || window.sidecar?.conversationId !== undefined);

const readHostConvId = (): string | null => {
  if (typeof window === "undefined") return null;
  const q = new URLSearchParams(window.location.search).get("conversationId");
  return window.sidecar?.conversationId || q || null;
};

export function App() {
  const [theme, setTheme] = useState<ThemeMode>(() => readStoredTheme());
  const [hostSynced, setHostSynced] = useState(false);
  const [tab, setTab] = useState<TabId>("overview");
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const [harnessState, setHarnessState] = useState<HarnessStateResponse | null>(null);
  const [pollMs, setPollMs] = useState<"2000" | "5000" | "0">("2000");

  const [selectedSwarmId, setSelectedSwarmId] = useState<string | null>(() => readHostConvId());
  const [sidebarLocked, setSidebarLocked] = useState<boolean>(() => isHostSidecar());
  const [swarms, setSwarms] = useState<SwarmSummary[]>([]);
  const [snap, setSnap] = useState<SwarmSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const etagRef = useRef<string>("");
  const snapRef = useRef<SwarmSnapshot | null>(null);
  snapRef.current = snap;
  const selectedSwarmIdRef = useRef<string | null>(selectedSwarmId);
  selectedSwarmIdRef.current = selectedSwarmId;
  const refreshAbortRef = useRef<AbortController | null>(null);
  const portfolioAbortRef = useRef<AbortController | null>(null);
  const wtAbortRef = useRef<AbortController | null>(null);
  const cpAbortRef = useRef<AbortController | null>(null);
  const lastSwarmsFetchRef = useRef<number>(0);

  const [workspaceUris, setWorkspaceUris] = useState<string[]>([]);
  const [manualRoots, setManualRoots] = useState<string[]>([]);
  const [worktrees, setWorktrees] = useState<WorktreesPayload | null>(null);
  const [wtLoading, setWtLoading] = useState(false);
  const [wtError, setWtError] = useState("");

  const [highlightSeq, setHighlightSeq] = useState<number | null>(null);
  const [boardQuickFilter, setBoardQuickFilter] = useState<BoardQuickFilter>("all");
  const [boardAgentFilter, setBoardAgentFilter] = useState<string>("all");
  const [selectedTriageIdx, setSelectedTriageIdx] = useState(0);
  const [triageReplyNonce, setTriageReplyNonce] = useState(0);
  const [boardComposeNonce, setBoardComposeNonce] = useState(0);
  const [rosterSpawnNonce, setRosterSpawnNonce] = useState(0);
  const [sseConnected, setSseConnected] = useState(false);
  const [deltaLive, setDeltaLive] = useState(false);
  const [sseStatus, setSseStatus] = useState<"idle" | "live" | "reconnecting">("idle");
  const [sseNonce, setSseNonce] = useState(0);
  const [lastSyncAt, setLastSyncAt] = useState(0);
  const [nowTick, setNowTick] = useState(() => Date.now());
  const [pinnedMap, setPinnedMap] = useState<Record<string, number[]>>(() => {
    try {
      const raw = localStorage.getItem("fleet-pinned-v1");
      return raw ? JSON.parse(raw) : {};
    } catch {
      return {};
    }
  });
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [launcherOpen, setLauncherOpen] = useState(false);
  const [launchTitle, setLaunchTitle] = useState("");
  const [launchPrompt, setLaunchPrompt] = useState("/fleet ");
  const [launching, setLaunching] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [portfolio, setPortfolio] = useState<PortfolioResponse | null>(null);
  const [portfolioOpen, setPortfolioOpen] = useState(false);
  const [portfolioLoading, setPortfolioLoading] = useState(false);
  const [portfolioError, setPortfolioError] = useState("");
  const [checkpoints, setCheckpoints] = useState<SwarmCheckpoint[]>([]);
  const [checkpointCreateNonce, setCheckpointCreateNonce] = useState(0);

  const embedded = isEmbeddedHost();

  useEffect(() => {
    applyTheme(theme, !hostSynced);
  }, [theme, hostSynced]);

  useEffect(() => {
    const syncHostConversation = () => {
      const hostManaged = isHostSidecar();
      setSidebarLocked((prev) => (prev === hostManaged ? prev : hostManaged));
      if (!hostManaged) return;
      const nextId = window.sidecar?.conversationId || null;
      if (nextId !== selectedSwarmIdRef.current) {
        selectedSwarmIdRef.current = nextId;
        etagRef.current = "";
        snapRef.current = null;
        setSnap(null);
        setError("");
        setLoading(true);
        setHighlightSeq(null);
        setBoardAgentFilter("all");
        setSelectedSwarmId(nextId);
      }
    };
    syncHostConversation();
    const timerId = setInterval(syncHostConversation, 1000);
    window.addEventListener("focus", syncHostConversation);
    document.addEventListener("visibilitychange", syncHostConversation);
    return () => {
      clearInterval(timerId);
      window.removeEventListener("focus", syncHostConversation);
      document.removeEventListener("visibilitychange", syncHostConversation);
    };
  }, []);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.data?.type !== "theme-change") return;
      const vars = event.data?.payload?.cssVariables;
      if (!vars || typeof vars !== "object") return;
      const bg = vars["--background"] || vars["--vscode-editor-background"] || vars["--surface"];
      const detected = inferThemeFromCssColor(String(bg || ""));
      if (detected) {
        setHostSynced(true);
        setTheme(detected);
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  useEffect(() => {
    let active = true;
    const onUris = (uris: unknown) => active && Array.isArray(uris) && setWorkspaceUris(uris);
    window.sidecar?.getWorkspaceUris?.().then(onUris);
    const unsub = window.sidecar?.onWorkspaceChange?.(onUris);
    return () => {
      active = false;
      unsub?.();
    };
  }, []);

  const swarmScopeId = selectedSwarmId || snap?.swarm || "";
  useEffect(() => {
    if (loading && !swarmScopeId) return;
    const ac = new AbortController();
    fetchHarnessState(swarmScopeId || null, ac.signal)
      .then((res) => setHarnessState(res))
      .catch(() => {});
    return () => ac.abort();
  }, [swarmScopeId, loading]);

  const membersSigOf = (s: SwarmSnapshot | null) =>
    (s?.members || []).map((m) => `${m.name}:${m.status}:${m.killed ? 1 : 0}`).join(",");

  const refreshPortfolio = useCallback(async (signal?: AbortSignal) => {
    portfolioAbortRef.current?.abort();
    const ac = new AbortController();
    portfolioAbortRef.current = ac;
    const onOuterAbort = () => ac.abort();
    signal?.addEventListener("abort", onOuterAbort, { once: true });
    setPortfolioLoading(true);
    try {
      const p = await fetchPortfolio(ac.signal);
      if (ac.signal.aborted) return;
      if (p && Array.isArray(p.swarms)) {
        setPortfolio(p);
        setPortfolioError("");
      }
    } catch (err) {
      if (ac.signal.aborted || (err instanceof DOMException && err.name === "AbortError")) return;
      setPortfolioError(err instanceof Error ? err.message : "Failed to load portfolio");
    } finally {
      signal?.removeEventListener("abort", onOuterAbort);
      if (portfolioAbortRef.current === ac) portfolioAbortRef.current = null;
      if (!ac.signal.aborted) setPortfolioLoading(false);
    }
  }, []);

  const maybeRefreshSwarmsList = useCallback((force = false) => {
    if (sidebarLocked) return;
    const now = Date.now();
    if (!force && now - lastSwarmsFetchRef.current < 30000) return;
    lastSwarmsFetchRef.current = now;
    void fetchSwarms()
      .then((listData) => {
        if (listData?.swarms) setSwarms(listData.swarms);
      })
      .catch(() => {});
    void refreshPortfolio();
  }, [refreshPortfolio, sidebarLocked]);

  const refreshSwarm = useCallback(
    async (force = false) => {
      refreshAbortRef.current?.abort();
      const ac = new AbortController();
      refreshAbortRef.current = ac;
      const hostManaged = isHostSidecar();
      const targetSwarmId = hostManaged ? window.sidecar?.conversationId || null : selectedSwarmId;
      try {
        if (force) etagRef.current = "";
        const [data, listData, portfolioData] = await Promise.all([
          fetchSwarmSnapshot(targetSwarmId, force ? "" : etagRef.current, ac.signal),
          hostManaged ? Promise.resolve(null) : fetchSwarms(ac.signal).catch(() => null),
          hostManaged ? Promise.resolve(null) : fetchPortfolio(ac.signal).catch(() => null),
        ]);
        if (ac.signal.aborted || selectedSwarmIdRef.current !== targetSwarmId) return;
        if (listData?.swarms) {
          setSwarms(listData.swarms);
          lastSwarmsFetchRef.current = Date.now();
        }
        if (portfolioData && Array.isArray(portfolioData.swarms)) {
          setPortfolio(portfolioData);
          setPortfolioError("");
        }
        if (data && !data.unchanged) {
          const prevSnap = snapRef.current;
          const sameSwarm = Boolean(prevSnap && (prevSnap.swarm === data.swarm || prevSnap.conversationId === data.conversationId));
          const mergedSnap =
            sameSwarm && data.ops === undefined && prevSnap?.ops !== undefined
              ? { ...data, ops: prevSnap.ops }
              : data;
          etagRef.current = mergedSnap.etag || "";
          snapRef.current = mergedSnap;
          setSnap(mergedSnap);
        }
        setLastSyncAt(Date.now());
        setError("");
      } catch (err) {
        if (
          ac.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError") ||
          selectedSwarmIdRef.current !== targetSwarmId
        ) {
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load swarm");
      } finally {
        if (refreshAbortRef.current === ac) refreshAbortRef.current = null;
        if (!ac.signal.aborted && selectedSwarmIdRef.current === targetSwarmId) setLoading(false);
      }
    },
    [selectedSwarmId],
  );

  const syncSwarmDelta = useCallback(
    async (convId: string, signal?: AbortSignal) => {
      const curSnap = snapRef.current;
      if (!curSnap || !convId || (curSnap.swarm !== convId && curSnap.conversationId !== convId)) {
        await refreshSwarm(false);
        return;
      }
      const prevHead = curSnap.head ?? 0;
      const prevMembersSig = membersSigOf(curSnap);
      const prevEtag = etagRef.current || curSnap.etag || "";
      const delta = await fetchSwarmDelta(convId, {
        since: prevHead > 0 ? prevHead : 0,
        etag: prevEtag,
        waitMs: 0,
        signal,
      });
      if (signal?.aborted) return;
      const latestSnap = snapRef.current;
      if (!latestSnap || (latestSnap.swarm !== convId && latestSnap.conversationId !== convId)) return;
      setLastSyncAt(Date.now());
      setError("");
      const isNoop =
        delta.unchanged ||
        (Boolean(delta.etag) &&
          delta.etag === prevEtag &&
          delta.mode !== "full" &&
          delta.ops === undefined &&
          !(delta.messagesDelta && delta.messagesDelta.length > 0));
      if (isNoop) {
        maybeRefreshSwarmsList(false);
        return;
      }
      const merged = mergeSwarmDelta(latestSnap, delta);
      if (merged) {
        etagRef.current = merged.etag || "";
        snapRef.current = merged;
        setSnap(merged);
        const listChanged = (merged.head ?? 0) !== prevHead || membersSigOf(merged) !== prevMembersSig;
        maybeRefreshSwarmsList(listChanged);
      }
    },
    [maybeRefreshSwarmsList, refreshSwarm],
  );

  useEffect(() => {
    etagRef.current = "";
    void refreshSwarm(true);
    return () => {
      refreshAbortRef.current?.abort();
    };
  }, [refreshSwarm]);

  useEffect(() => {
    if (!snap?.swarm) return;
    const id = setInterval(() => {
      if (!document.hidden) setNowTick(Date.now());
    }, 30000);
    return () => clearInterval(id);
  }, [snap?.swarm]);

  const refreshRef = useRef(refreshSwarm);
  refreshRef.current = refreshSwarm;
  const syncDeltaRef = useRef(syncSwarmDelta);
  syncDeltaRef.current = syncSwarmDelta;
  const canSse = Boolean(snap?.capabilities?.sseStream);
  const canDelta = Boolean(snap?.capabilities?.deltaStream);
  const activeConvId = selectedSwarmId || snap?.swarm || "";
  const deltaTargetId =
    !canSse &&
    canDelta &&
    !loading &&
    snap?.swarm &&
    (!selectedSwarmId || snap.swarm === selectedSwarmId || snap.conversationId === selectedSwarmId)
      ? activeConvId
      : "";

  // Continuous abort-safe GET /api/swarm/delta?waitMs=20000 long-poll loop when !canSse (SidecarApp & live-web).
  useEffect(() => {
    const ms = Number(pollMs);
    if (canSse || !canDelta || !ms || !deltaTargetId) {
      setDeltaLive(false);
      return;
    }

    let cancelled = false;
    let controller: AbortController | null = null;
    let sleepTimer: ReturnType<typeof setTimeout> | null = null;
    let sleepResolve: (() => void) | null = null;

    const sleepAbortable = (delayMs: number) =>
      new Promise<void>((resolve) => {
        if (cancelled) {
          resolve();
          return;
        }
        sleepResolve = () => {
          if (sleepTimer) {
            clearTimeout(sleepTimer);
            sleepTimer = null;
          }
          sleepResolve = null;
          resolve();
        };
        sleepTimer = setTimeout(() => {
          sleepTimer = null;
          sleepResolve = null;
          resolve();
        }, delayMs);
      });

    const onVisibility = () => {
      if (!document.hidden) sleepResolve?.();
    };
    document.addEventListener("visibilitychange", onVisibility);

    const runLoop = async () => {
      let consecutiveErrors = 0;
      setDeltaLive(true);
      while (!cancelled) {
        if (document.hidden) {
          await sleepAbortable(Math.max(ms, 2000));
          continue;
        }
        const curSnap = snapRef.current;
        if (!curSnap || (curSnap.swarm !== deltaTargetId && curSnap.conversationId !== deltaTargetId)) {
          await sleepAbortable(ms);
          continue;
        }
        const since = typeof curSnap.head === "number" && curSnap.head > 0 ? curSnap.head : 0;
        const reqEtag = etagRef.current || curSnap?.etag || "";
        controller = new AbortController();
        const startedAt = Date.now();
        try {
          const delta = await fetchSwarmDelta(deltaTargetId, {
            since,
            etag: reqEtag,
            waitMs: 20000,
            signal: controller.signal,
          });
          if (cancelled || controller.signal.aborted) break;

          consecutiveErrors = 0;
          const elapsed = Date.now() - startedAt;
          setDeltaLive(true);
          setLastSyncAt(Date.now());
          setError("");

          const isNoop =
            delta.unchanged ||
            (Boolean(delta.etag) &&
              delta.etag === reqEtag &&
              delta.mode !== "full" &&
              delta.ops === undefined &&
              !(delta.messagesDelta && delta.messagesDelta.length > 0));
          if (isNoop) {
            maybeRefreshSwarmsList(false);
            if (elapsed < 250) {
              await sleepAbortable(ms);
            }
            continue;
          }

          const latestSnap = snapRef.current;
          if (!latestSnap || (latestSnap.swarm !== deltaTargetId && latestSnap.conversationId !== deltaTargetId)) {
            continue;
          }
          const prevHead = latestSnap?.head ?? 0;
          const prevMembersSig = membersSigOf(latestSnap);
          if (delta.etag && delta.etag === etagRef.current && delta.ops === undefined) {
            maybeRefreshSwarmsList(false);
            if (elapsed < 250) {
              await sleepAbortable(ms);
            }
            continue;
          }
          const merged = mergeSwarmDelta(latestSnap, delta);
          if (merged) {
            etagRef.current = merged.etag || "";
            snapRef.current = merged;
            setSnap(merged);
            const listChanged = (merged.head ?? 0) !== prevHead || membersSigOf(merged) !== prevMembersSig;
            maybeRefreshSwarmsList(listChanged);
          }
        } catch (err) {
          if (cancelled || controller?.signal.aborted || (err instanceof DOMException && err.name === "AbortError")) break;
          consecutiveErrors += 1;
          const baseBackoff = Math.min(Math.max(ms, 1000), 5000);
          const backoffMs = Math.min(30_000, baseBackoff * Math.pow(2, Math.min(consecutiveErrors - 1, 4)));
          const msg = err instanceof Error ? err.message : "";
          if (msg.includes("(404)")) {
            await refreshRef.current(false);
            if (cancelled) break;
            await sleepAbortable(consecutiveErrors === 1 ? ms : backoffMs);
          } else {
            setDeltaLive(false);
            setError(msg || "Failed to load swarm delta");
            await sleepAbortable(backoffMs);
          }
        } finally {
          controller = null;
        }
      }
    };

    void runLoop();

    return () => {
      cancelled = true;
      setDeltaLive(false);
      document.removeEventListener("visibilitychange", onVisibility);
      controller?.abort();
      sleepResolve?.();
    };
  }, [canSse, canDelta, pollMs, deltaTargetId, sseNonce, maybeRefreshSwarmsList]);

  // Safety-net polling for SSE mode (uses /api/swarm/delta when snapshot exists) or empty workspace discovery.
  useEffect(() => {
    const ms = Number(pollMs);
    if (!ms) return;
    if (!canSse && canDelta && deltaTargetId) return;
    const pollController = new AbortController();
    const effectiveMs = sseConnected ? Math.max(ms, 15000) : ms;
    const id = setInterval(() => {
      if (document.hidden || pollController.signal.aborted) return;
      if (canSse && canDelta && activeConvId && snapRef.current) {
        void syncDeltaRef.current(activeConvId, pollController.signal).catch((err) => {
          if (pollController.signal.aborted || (err instanceof DOMException && err.name === "AbortError")) return;
          return refreshRef.current(false);
        });
      } else {
        void refreshRef.current(false);
      }
    }, effectiveMs);
    return () => {
      pollController.abort();
      clearInterval(id);
    };
  }, [pollMs, canSse, canDelta, sseConnected, deltaTargetId, activeConvId]);

  // Live SSE push stream when running on standalone HTTP server (delta long-poll inside SidecarApp).
  useEffect(() => {
    if (!canSse || pollMs === "0" || !activeConvId || typeof EventSource === "undefined") {
      setSseConnected(false);
      setSseStatus("idle");
      return;
    }
    const sseController = new AbortController();
    let pingSyncPending = false;
    const q = `?conversationId=${encodeURIComponent(activeConvId)}`;
    const es = new EventSource(`/api/swarm/stream${q}`);
    es.onopen = () => {
      if (sseController.signal.aborted) return;
      setSseConnected(true);
      setSseStatus("live");
      setLastSyncAt(Date.now());
    };
    es.addEventListener("swarm", (ev) => {
      if (sseController.signal.aborted) return;
      setSseConnected(true);
      setSseStatus("live");
      setLastSyncAt(Date.now());
      try {
        const d = JSON.parse((ev as MessageEvent).data || "{}");
        if (d?.etag && d.etag !== etagRef.current) {
          if (canDelta) {
            void syncDeltaRef.current(activeConvId, sseController.signal).catch((err) => {
              if (sseController.signal.aborted) return;
              if (err instanceof Error && err.message.includes("(404)")) {
                return refreshRef.current(false);
              }
              return refreshRef.current(false);
            });
          } else {
            void refreshRef.current(false);
          }
        }
      } catch {
        if (!sseController.signal.aborted) void refreshRef.current(false);
      }
    });
    es.addEventListener("ping", () => {
      if (sseController.signal.aborted) return;
      setSseConnected(true);
      setSseStatus("live");
      setLastSyncAt(Date.now());
      if (canDelta && !document.hidden && snapRef.current && !pingSyncPending) {
        pingSyncPending = true;
        void syncDeltaRef.current(activeConvId, sseController.signal)
          .catch((err) => {
            if (sseController.signal.aborted) return;
            if (err instanceof Error && err.message.includes("(404)")) {
              return refreshRef.current(false);
            }
          })
          .finally(() => {
            pingSyncPending = false;
          });
      }
    });
    es.onerror = () => {
      if (sseController.signal.aborted) return;
      setSseConnected(false);
      setSseStatus("reconnecting");
    };
    return () => {
      sseController.abort();
      setSseConnected(false);
      setSseStatus("idle");
      es.close();
    };
  }, [canSse, canDelta, pollMs, activeConvId, sseNonce]);

  const swarmMemberRoots = [
    ...new Set([
      ...(snap?.members || [])
        .map((m) => (typeof m.workspace === "string" ? m.workspace.trim() : ""))
        .filter(Boolean),
      ...(typeof (snap?.plan as { repo?: string } | null)?.repo === "string"
        ? [String((snap?.plan as { repo?: string }).repo).trim()].filter(Boolean)
        : []),
    ]),
  ];
  const allRoots = [...new Set([...workspaceUris, ...swarmMemberRoots, ...manualRoots])];
  const allRootsKey = allRoots.join("\0");

  const refreshWorktrees = useCallback(async () => {
    const convId = activeConvId || "";
    wtAbortRef.current?.abort();
    if (!allRootsKey && !convId) {
      wtAbortRef.current = null;
      setWorktrees(null);
      setWtError("");
      setWtLoading(false);
      return;
    }
    const ac = new AbortController();
    wtAbortRef.current = ac;
    setWtLoading(true);
    try {
      const next = await fetchWorktrees(allRootsKey ? allRootsKey.split("\0") : [], convId || undefined, ac.signal);
      if (ac.signal.aborted) return;
      setWorktrees(next);
      setWtError("");
    } catch (err) {
      if (ac.signal.aborted || (err instanceof DOMException && err.name === "AbortError")) return;
      setWtError(err instanceof Error ? err.message : "Failed to inspect worktrees");
    } finally {
      if (wtAbortRef.current === ac) wtAbortRef.current = null;
      if (!ac.signal.aborted) setWtLoading(false);
    }
  }, [allRootsKey, activeConvId]);

  useEffect(() => {
    refreshWorktrees();
    return () => {
      wtAbortRef.current?.abort();
    };
  }, [refreshWorktrees]);

  const members = snap?.members || [];
  const activeCount = members.filter((m) => !m.killed && m.status === "working").length;
  const waitingCount = members.filter((m) => !m.killed && m.status === "waiting").length;
  const triageItems = snap?.triage || [];
  const triageCount = triageItems.filter((it) => !isTriageItemAcked(it, snap)).length;
  const hasSwarm = Boolean(snap?.swarm);

  const activeSwarmKey = snap?.swarm || selectedSwarmId || "default";
  const serverPins = Array.isArray(snap?.pinnedSeqs) ? snap.pinnedSeqs : Array.isArray(snap?.pins) ? snap.pins : null;
  const pinnedSeqs = serverPins !== null ? serverPins : (pinnedMap[activeSwarmKey] || []);
  const unackedTriageItems = triageItems.filter((it) => !isTriageItemAcked(it, snap));

  const refreshCheckpoints = useCallback(async (convId?: string) => {
    const id = convId || snapRef.current?.swarm || snapRef.current?.conversationId || selectedSwarmIdRef.current || "";
    cpAbortRef.current?.abort();
    if (!id) {
      cpAbortRef.current = null;
      setCheckpoints([]);
      return;
    }
    const ac = new AbortController();
    cpAbortRef.current = ac;
    try {
      const res = await fetchCheckpoints(id, ac.signal);
      if (ac.signal.aborted || (selectedSwarmIdRef.current || snapRef.current?.swarm || "") !== id) return;
      if (res && Array.isArray(res.checkpoints)) {
        setCheckpoints(res.checkpoints);
      }
    } catch (err) {
      if (ac.signal.aborted || (err instanceof DOMException && err.name === "AbortError")) return;
      if ((selectedSwarmIdRef.current || snapRef.current?.swarm || "") === id) setCheckpoints([]);
    } finally {
      if (cpAbortRef.current === ac) cpAbortRef.current = null;
    }
  }, []);

  useEffect(() => {
    if (!activeConvId) {
      cpAbortRef.current?.abort();
      setCheckpoints([]);
      return;
    }
    void refreshCheckpoints(activeConvId);
    return () => {
      cpAbortRef.current?.abort();
    };
  }, [activeConvId, snap?.head, refreshCheckpoints]);

  useEffect(() => {
    setSelectedTriageIdx((idx) => (unackedTriageItems.length ? Math.min(idx, unackedTriageItems.length - 1) : 0));
  }, [unackedTriageItems.length, activeSwarmKey]);

  const applyPinnedList = useCallback((swarmKey: string, list: number[]) => {
    const normalized = [...new Set(list.filter((x) => Number.isInteger(x) && x > 0))].sort((a, b) => a - b);
    setSnap((prev) => {
      if (!prev || (prev.swarm !== swarmKey && prev.conversationId !== swarmKey && swarmKey !== "default")) return prev;
      const updated = { ...prev, pinnedSeqs: normalized };
      snapRef.current = updated;
      return updated;
    });
    setPinnedMap((prev) => {
      const next = { ...prev, [swarmKey]: normalized };
      try {
        localStorage.setItem("fleet-pinned-v1", JSON.stringify(next));
      } catch {}
      return next;
    });
  }, []);

  const handleTogglePin = useCallback(
    (seq: number) => {
      const convId = snapRef.current?.swarm || snapRef.current?.conversationId || selectedSwarmIdRef.current || "";
      const prevList =
        (Array.isArray(snapRef.current?.pinnedSeqs)
          ? snapRef.current?.pinnedSeqs
          : Array.isArray(snapRef.current?.pins)
            ? snapRef.current?.pins
            : pinnedMap[activeSwarmKey]) || [];
      const wasPinned = prevList.includes(seq);
      const nextPinned = !wasPinned;
      const optimisticList = nextPinned ? [...prevList, seq].sort((a, b) => a - b) : prevList.filter((x) => x !== seq);
      applyPinnedList(activeSwarmKey, optimisticList);

      if (!convId) return;
      void postPin({ conversationId: convId, seq, pinned: nextPinned })
        .then((res) => {
          const synced = Array.isArray(res?.pinnedSeqs) ? res.pinnedSeqs : Array.isArray(res?.pins) ? res.pins : null;
          if (synced) applyPinnedList(activeSwarmKey, synced);
        })
        .catch((err) => {
          const status = (err as { status?: number })?.status;
          if (status === 404) return;
          applyPinnedList(activeSwarmKey, prevList);
          toast.error(err instanceof Error ? err.message : "Failed to update pin");
        });
    },
    [activeSwarmKey, applyPinnedList, pinnedMap],
  );

  const handleAckTriage = useCallback(
    async (item: TriageItem, action: TriageAckAction, note?: string) => {
      const convId = snapRef.current?.swarm || snapRef.current?.conversationId || item.conversationId || selectedSwarmIdRef.current || "";
      if (!convId) return;
      const untilSeq = action === "snooze" ? Math.max(snapRef.current?.head || 0, item.seq || 0) + 5 : undefined;
      try {
        const res = await ackTriageItem({
          conversationId: convId,
          triageId: item.id,
          action,
          ...(untilSeq !== undefined ? { untilSeq } : {}),
          ...(note ? { note } : {}),
        });
        setSnap((prev) => {
          if (!prev) return prev;
          const nextAcks = { ...(prev.triageAcks || prev.ackedTriage || {}) };
          if (action === "unack") {
            delete nextAcks[item.id];
          } else {
            nextAcks[item.id] = { triageId: item.id, action, untilSeq: untilSeq ?? null, ackedAt: Date.now() };
          }
          const serverAckMap = res.acks || res.ackedTriage || nextAcks;
          const nextTriage = Array.isArray(res.triage)
            ? res.triage
            : (prev.triage || []).map((t) =>
                t.id !== item.id
                  ? t
                  : {
                      ...t,
                      acked: action !== "unack",
                      snoozed: action === "snooze",
                      ackAction: action === "unack" ? null : action,
                      ackState: action === "unack" ? null : action,
                      untilSeq: action === "snooze" ? (untilSeq ?? null) : null,
                      ackUntilSeq: action === "snooze" ? (untilSeq ?? null) : null,
                    },
              );
          const updated = {
            ...prev,
            triage: nextTriage,
            triageAcks: serverAckMap,
            ackedTriage: serverAckMap,
          };
          snapRef.current = updated;
          return updated;
        });
        toast.success(action === "snooze" ? "Snoozed triage item" : action === "unack" ? "Restored triage item" : "Acknowledged triage item");
        void refreshPortfolio();
      } catch (err) {
        toast.error(err instanceof Error ? err.message : "Failed to update triage status");
      }
    },
    [refreshPortfolio],
  );

  const handleArchiveSwarm = useCallback(
    async (id: string, archived: boolean) => {
      try {
        await archiveSwarm({ conversationId: id, archived });
        setSwarms((prev) => prev.map((s) => (s.id === id ? { ...s, archived } : s)));
        setPortfolio((prev) => {
          if (!prev) return prev;
          const nextSwarms = prev.swarms.map((s) => (s.id === id ? { ...s, archived } : s));
          const activeList = nextSwarms.filter((s) => !s.archived);
          return {
            ...prev,
            swarms: nextSwarms,
            activeSwarms: activeList.length,
            totalCostUsd: activeList.reduce((sum, s) => sum + safeFiniteNonNeg(s.costUsd), 0),
            totalTokens: activeList.reduce((sum, s) => sum + safeFiniteNonNeg(s.totalTokens), 0),
          };
        });
        toast.success(archived ? "Swarm archived" : "Swarm unarchived");
        void refreshPortfolio();
        void fetchSwarms()
          .then((listData) => {
            if (listData?.swarms) setSwarms(listData.swarms);
          })
          .catch(() => {});
      } catch (err) {
        toast.error(err instanceof Error ? err.message : "Archive action failed");
      }
    },
    [refreshPortfolio],
  );

  const handleOpsChange = useCallback((nextOps: OperatorCommand[]) => {
    setSnap((prev) => {
      if (!prev) return prev;
      const updated = { ...prev, ops: nextOps };
      snapRef.current = updated;
      return updated;
    });
  }, []);

  const handleOpDispatched = useCallback((op: OperatorCommand) => {
    setSnap((prev) => {
      if (!prev) return prev;
      const existing = prev.ops || [];
      if (existing.some((x) => x.opId === op.opId)) return prev;
      const updated = { ...prev, ops: [op, ...existing].slice(0, 50) };
      snapRef.current = updated;
      return updated;
    });
  }, []);

  const refreshOps = useCallback(async () => {
    const convId = snapRef.current?.swarm || snapRef.current?.conversationId || selectedSwarmIdRef.current || "";
    if (!convId) return;
    try {
      const res = await getOps(convId);
      if (res && Array.isArray(res.ops)) {
        handleOpsChange(res.ops);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to refresh command queue");
    }
  }, [handleOpsChange]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || paletteOpen || settingsOpen || portfolioOpen) return;
      const target = e.target as HTMLElement | null;
      if (target && /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) || target?.isContentEditable) return;
      if (e.key === "?") {
        e.preventDefault();
        setShortcutsOpen((v) => !v);
        return;
      }
      if (shortcutsOpen) return;
      if (e.key >= "1" && e.key <= "6") {
        const nextTab = TABS[Number(e.key) - 1];
        if (nextTab) { e.preventDefault(); setTab(nextTab.id); }
        return;
      }
      if (e.key === "f" && tab === "board") {
        e.preventDefault();
        const order: BoardQuickFilter[] = ["all", "needs_reply", "done", "blocked"];
        setBoardQuickFilter((cur) => order[(order.indexOf(cur) + 1) % order.length]);
        return;
      }
      if (tab !== "overview" || unackedTriageItems.length === 0) return;
      const item = unackedTriageItems[selectedTriageIdx];
      if (e.key === "j" || e.key === "k") {
        e.preventDefault();
        setSelectedTriageIdx((i) => Math.max(0, Math.min(unackedTriageItems.length - 1, i + (e.key === "j" ? 1 : -1))));
      } else if (e.key === "r") {
        e.preventDefault();
        setTriageReplyNonce((n) => n + 1);
      } else if (e.key === "o" || (e.key === "Enter" && !target?.closest("button,a,select,input,textarea"))) {
        if (!item?.conversationId) return;
        e.preventDefault();
        if (!openWorkerConversation(item.conversationId)) toast.message(`@${item.member} chat unavailable standalone`);
      } else if (e.key === "p" && item && item.seq > 0) {
        e.preventDefault();
        const was = pinnedSeqs.includes(item.seq);
        handleTogglePin(item.seq);
        toast.success(`${was ? "Unpinned" : "Pinned"} #${item.seq}`);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [tab, unackedTriageItems, selectedTriageIdx, paletteOpen, settingsOpen, portfolioOpen, shortcutsOpen, pinnedSeqs, handleTogglePin]);

  const handleSelectSwarm = (id: string) => {
    etagRef.current = "";
    setLoading(true);
    setSelectedSwarmId(id);
    setHighlightSeq(null);
    setBoardAgentFilter("all");
  };

  const handleJumpToBoard = (seq: number, agent = "all") => {
    setHighlightSeq(seq > 0 ? seq : null);
    setBoardAgentFilter(agent || "all");
    if (agent && agent !== "all") setBoardQuickFilter("all");
    setTab("board");
  };

  const handleCopyDigest = () => {
    if (snap?.swarm) void copyText(formatSwarmDigest(snap, pinnedSeqs, worktrees), "Handoff digest copied");
  };

  const handleExportArchive = (format: "md" | "json") => {
    if (!snap?.swarm) return;
    const slug = (snap.title || snap.swarm || "fleet").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "fleet";
    const body = formatSwarmArchive(snap, pinnedSeqs, worktrees, format);
    downloadTextFile(
      `fleet-archive-${slug}.${format}`,
      body,
      format === "json" ? "application/json;charset=utf-8" : "text/markdown;charset=utf-8",
      `Exported ${format.toUpperCase()} swarm archive`,
    );
  };

  const isStaleSync = hasSwarm && lastSyncAt > 0 && nowTick - lastSyncAt > 45000;
  const showResyncBanner = hasSwarm && (sseStatus === "reconnecting" || pollMs === "0" || isStaleSync);
  const handleResync = () => {
    if (pollMs === "0") setPollMs("2000");
    setSseStatus(canSse ? "live" : "idle");
    setSseNonce((n) => n + 1);
    void refreshSwarm(true);
    void refreshWorktrees();
  };

  const handleTabKeyDown = (e: React.KeyboardEvent, idx: number) => {
    const next =
      e.key === "ArrowRight" ? (idx + 1) % TABS.length
      : e.key === "ArrowLeft" ? (idx - 1 + TABS.length) % TABS.length
      : e.key === "Home" ? 0
      : e.key === "End" ? TABS.length - 1
      : -1;
    if (next >= 0) {
      e.preventDefault();
      setTab(TABS[next].id);
      requestAnimationFrame(() => {
        const el = tabRefs.current[next];
        el?.focus();
        el?.scrollIntoView({ block: "nearest", inline: "nearest" });
      });
    }
  };

  const handleLaunchPreset = async (preset: (typeof SWARM_PRESETS)[number]) => {
    try {
      if (await startSwarmPreset(preset.prompt, preset.title)) {
        toast.success(`Started "${preset.title}"`);
        setLauncherOpen(false);
        setTimeout(() => refreshSwarm(true), 400);
        return;
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Launch failed");
      return;
    }
    void copyText(preset.prompt, `Copied "${preset.title}" prompt`);
  };

  const handleLaunchCustom = async () => {
    const prompt = launchPrompt.trim();
    const title = launchTitle.trim() || "Fleet swarm";
    if (!prompt || prompt.length > 4000 || hasControlChars(prompt) || hasControlChars(title)) {
      toast.error("Enter a valid swarm prompt without control characters");
      return;
    }
    setLaunching(true);
    try {
      if (await startSwarmPreset(prompt, title)) {
        toast.success(`Started "${title}"`);
        setLauncherOpen(false);
        setLaunchTitle("");
        setLaunchPrompt("/fleet ");
        setTimeout(() => refreshSwarm(true), 400);
        return;
      }
      await copyText(prompt, `Copied "${title}" prompt`);
      setLauncherOpen(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Launch failed");
    } finally {
      setLaunching(false);
    }
  };

  const activeSwarmId = selectedSwarmId || snap?.swarm || "";
  const portfolioSwarms = portfolio?.swarms?.length ? portfolio.swarms : swarms;
  const activePortfolioSwarms = portfolioSwarms.filter((sw) => !sw.archived);
  const portfolioSwarmCount = portfolio?.activeSwarms ?? activePortfolioSwarms.length;
  const portfolioUrgentCount = Math.round(
    safeFiniteNonNeg(
      portfolio?.urgentCount,
      activePortfolioSwarms.reduce((sum, sw) => sum + safeFiniteNonNeg(sw.triageCount), 0),
    ),
  );
  const portfolioCostUsd = safeFiniteNonNeg(
    portfolio?.totalCostUsd,
    activePortfolioSwarms.reduce((sum, sw) => sum + safeFiniteNonNeg(sw.costUsd), 0),
  );
  const showPortfolioPill = !sidebarLocked && Boolean(hasSwarm || portfolio || swarms.length > 0);

  const tabCounts: Partial<Record<TabId, number>> = {
    overview: triageCount,
    ranks: activeCount,
    git: worktrees?.worktrees?.length || 0,
  };

  return (
    <div className="min-h-screen bg-canvas text-ink flex flex-col">
      <FleetToaster theme={theme} />

      {/* Sticky Compact Sidecar Header */}
      <header className="sticky top-0 z-20 border-b border-hairline bg-surface">
        <div className="mx-auto w-full max-w-[960px] px-3 pt-2">
          {/* Row 1: Pixel Crown Brand + Active Session Title + Controls */}
          <div className="row pb-2">
            <div className="flex items-center gap-2 min-w-0 flex-1">
              <PixelCrownLogo size={28} />
              <div className="min-w-0 flex-1">
                <h1 className="h2 truncate">{snap?.title || "Fleet"}</h1>
              </div>
            </div>

            <div className="f1 shrink-0">
              {([
                ["New swarm", Plus, () => setLauncherOpen(true), false, "open-swarm-launcher"] as const,
                ...(hasSwarm ? [["Copy swarm digest", ClipboardCopy, handleCopyDigest, false, undefined] as const] : []),
                ["Open command palette", Search, () => setPaletteOpen(true), false, undefined] as const,
                ["Refresh swarm", RefreshCw, () => { refreshSwarm(true); refreshWorktrees(); }, loading, undefined] as const,
                ["Open settings", Settings, () => setSettingsOpen(true), false, undefined] as const,
              ]).map(([label, Icon, fn, spin, tid]) => (
                <Button key={label} variant="ghost" size="icon" aria-label={label} data-testid={tid} onClick={fn}>
                  <Icon className={cn("h-4 w-4", spin && "motion-safe:animate-spin")} />
                </Button>
              ))}
            </div>
          </div>

          {(hasSwarm || showPortfolioPill) && (
            <div className="wrap justify-between gap-2 pb-2 text-[12px] text-ink-2 min-w-0">
              {hasSwarm ? (
                <div className="wrap gap-2 min-w-0 num">
                  <StatusDot state={activeCount > 0 ? "working" : waitingCount > 0 ? "waiting" : "killed"} />
                  {activeCount} working · {waitingCount} waiting <span className="text-ink-3">#{snap?.head || 0}</span>
                </div>
              ) : (
                <span className="text-ink-3">Portfolio overview</span>
              )}
              <div className="wrap gap-1.5 min-w-0">
                {showPortfolioPill && (
                  <button
                    type="button"
                    data-testid="portfolio-pill-btn"
                    onClick={() => {
                      setPortfolioOpen(true);
                      void refreshPortfolio();
                    }}
                    className="inline-flex items-center gap-1 rounded-chip border border-hairline bg-board px-2 py-0.5 text-[12px] font-medium text-ink hover:bg-track cursor-pointer fleet-tr num max-w-full"
                  >
                    <Layers className="h-3 w-3 text-info shrink-0" />
                    <span className="truncate">
                      {portfolioSwarmCount} {portfolioSwarmCount === 1 ? "swarm" : "swarms"} · {portfolioUrgentCount} urgent · {fmtUsd(portfolioCostUsd)}
                    </span>
                  </button>
                )}
                {hasSwarm && (sseConnected || deltaLive) && <Badge tone="success">Live</Badge>}
                {hasSwarm && snap?.member && <Badge>you: {snap.member}</Badge>}
                {hasSwarm && (
                  <span className="inline-flex items-center rounded-chip bg-board px-2 py-0.5 num font-medium text-ink-2">
                    {fmtTokens(snap?.usage?.totalTokens)} tok
                  </span>
                )}
              </div>
            </div>
          )}

          {/* Row 3: Accessible Underline Tabs */}
          <nav aria-label="Primary views" className="-mb-px">
            <div
              role="tablist"
              aria-label="Fleet views"
              className="fleet-tabs flex items-center justify-between sm:justify-start sm:gap-1.5 w-full overflow-x-auto"
            >
              {TABS.map(({ id, label, Icon }, idx) => {
                const selected = tab === id;
                const count = tabCounts[id];
                return (
                  <button
                    key={id}
                    ref={(el) => {
                      tabRefs.current[idx] = el;
                    }}
                    id={`tab-${id}`}
                    role="tab"
                    type="button"
                    aria-selected={selected}
                    aria-controls={`panel-${id}`}
                    tabIndex={selected ? 0 : -1}
                    onClick={() => setTab(id)}
                    onKeyDown={(e) => handleTabKeyDown(e, idx)}
                    className={cn(
                      "fleet-tab fleet-tr relative inline-flex items-center justify-center gap-0.5 sm:gap-1 whitespace-nowrap px-1 sm:px-2 py-2 text-[12px] sm:text-[13px] font-medium cursor-pointer shrink-0",
                      selected ? "text-ink" : "text-ink-2 hover:text-ink",
                    )}
                  >
                    <Icon className="h-3.5 w-3.5 shrink-0 hidden sm:inline-block" />
                    {label}
                    {typeof count === "number" && count > 0 && (
                      <span className={cn("rounded-full px-1 text-[12px] leading-4 num", id === "overview" ? "bg-bad-soft text-danger" : "bg-track text-ink-2")}>
                        {count}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </nav>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 mx-auto w-full max-w-[960px] px-3 py-3">
        {error && (
          <Card className="mb-3 border-danger bg-bad-soft p-3 text-[13px] text-danger">
            {error}
          </Card>
        )}

        {showResyncBanner && (
          <Card
            data-testid="sse-resync-banner"
            className="mb-3 border-warn bg-warn-soft p-2.5 row flex-wrap gap-2 text-[12px]"
          >
            <div className="min-w-0">
              <span className="font-semibold text-ink">
                {pollMs === "0" ? "Live updates paused" : sseStatus === "reconnecting" ? "Stream reconnecting" : "Swarm sync stale"}
              </span>
              <span className="ml-2 text-ink-2">
                {pollMs === "0" ? "Resume 2s updates or resync now." : "Refreshing stream or manual resync available."}
              </span>
            </div>
            <Button variant="outline" data-testid="sse-resync-btn" onClick={handleResync}>
              <RefreshCw />
              Resync
            </Button>
          </Card>
        )}

        {tab === "git" ? (
          <div id="panel-git" role="tabpanel" aria-labelledby="tab-git">
            <WorktreesView
              workspaceUris={workspaceUris}
              swarmRoots={swarmMemberRoots}
              conversationId={activeConvId}
              canPostControl={Boolean(snap?.capabilities?.canSendMessage)}
              payload={worktrees}
              loading={wtLoading}
              error={wtError}
              manualRoots={manualRoots}
              members={members}
              onAddManualRoot={(r) => setManualRoots((prev) => (prev.includes(r) ? prev : [...prev, r]))}
              onRefresh={refreshWorktrees}
              onSwarmRefresh={() => refreshSwarm(true)}
              onOpDispatched={handleOpDispatched}
            />
          </div>
        ) : tab === "harness" ? (
          <div id="panel-harness" role="tabpanel" aria-labelledby="tab-harness">
            <HarnessView
              snap={snap}
              harnessStateProp={harnessState}
              onHarnessStateChange={setHarnessState}
              onJumpToBoardSeq={handleJumpToBoard}
              onRefreshSwarm={() => refreshSwarm(true)}
            />
          </div>
        ) : !hasSwarm ? (
          <div className="space-y-4">
            <div className="space-y-2">
              <h2 className="text-[16px] font-semibold text-ink">Start a swarm</h2>
              <p className="text-[14px] text-ink-2">
                {sidebarLocked
                  ? "Swarms started in this conversation appear here automatically. Start one with /fleet or pick a preset below."
                  : "Pick a preset or open a recent swarm."}
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
                {SWARM_PRESETS.map((p) => (
                  <Card key={p.id} className="p-3 flex flex-col justify-between gap-2">
                    <div>
                      <p className="h2">{p.title}</p>
                      <p className="text-[13px] text-ink-2">{p.summary}</p>
                    </div>
                    <Button variant="primary" onClick={() => handleLaunchPreset(p)}>
                      {window.sidecar?.agent?.startConversation ? <><Rocket />Launch swarm</> : <><ClipboardCopy />Copy /fleet prompt</>}
                    </Button>
                  </Card>
                ))}
              </div>
            </div>

            {!sidebarLocked && swarms.length > 0 && (
              <section aria-labelledby="recent-swarms-heading" className="space-y-2">
                <h2 id="recent-swarms-heading" className="h2">Recent swarms ({swarms.length})</h2>
                <div className="space-y-2">
                  {swarms.map((sw) => (
                    <Card key={sw.id} className="p-3 row">
                      <div className="min-w-0">
                        <p className="h2 truncate">{sw.title || sw.id}</p>
                        <div className="wrap gap-2 text-[12px] text-ink-2 num">
                          <span>{sw.activeCount} active</span><span>{sw.memberCount} members</span><span>#{sw.head}</span><span>{fmtTokens(sw.totalTokens)} tok</span>
                        </div>
                      </div>
                      <Button onClick={() => handleSelectSwarm(sw.id)}>Open</Button>
                    </Card>
                  ))}
                </div>
              </section>
            )}
          </div>
        ) : (
          <div id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`}>
            {tab === "overview" && (
              <OverviewView
                snap={snap!}
                harnessState={harnessState}
                pinnedSeqs={pinnedSeqs}
                worktrees={worktrees}
                checkpoints={checkpoints}
                createCheckpointNonce={checkpointCreateNonce}
                selectedIdx={selectedTriageIdx}
                replyNonce={triageReplyNonce}
                onSelectIdx={setSelectedTriageIdx}
                onTogglePin={handleTogglePin}
                onAckTriage={handleAckTriage}
                onCheckpointsChange={setCheckpoints}
                onJumpToBoardSeq={handleJumpToBoard}
                onOpenHarness={() => setTab("harness")}
                onOpenRanks={() => setTab("ranks")}
                onCopyHandoffDigest={handleCopyDigest}
                onExportArchive={handleExportArchive}
                onRefresh={() => refreshSwarm(true)}
                onOpDispatched={handleOpDispatched}
              />
            )}
            {tab === "board" && (
              <BoardView
                snap={snap!}
                highlightSeq={highlightSeq}
                pinnedSeqs={pinnedSeqs}
                quickFilter={boardQuickFilter}
                agentFilter={boardAgentFilter}
                composeNonce={boardComposeNonce}
                onQuickFilterChange={setBoardQuickFilter}
                onAgentFilterChange={setBoardAgentFilter}
                onCopyWaveDigest={handleCopyDigest}
                onTogglePin={handleTogglePin}
                onClearHighlight={() => setHighlightSeq(null)}
                onRefresh={() => refreshSwarm(true)}
                onOpsUpdate={handleOpsChange}
                onOpDispatched={handleOpDispatched}
                onRefreshOps={refreshOps}
              />
            )}
            {tab === "ranks" && (
              <RanksView
                snap={snap!}
                spawnNonce={rosterSpawnNonce}
                onJumpToBoardSeq={handleJumpToBoard}
                onRefresh={() => refreshSwarm(true)}
                onOpsUpdate={handleOpsChange}
                onOpDispatched={handleOpDispatched}
                onRefreshOps={refreshOps}
              />
            )}
            {tab === "graph" && <GraphView snap={snap!} onJumpToBoardSeq={handleJumpToBoard} />}
          </div>
        )}
      </main>

      <CommandPalette
        open={paletteOpen}
        onOpenChange={setPaletteOpen}
        snap={snap}
        swarms={swarms}
        sidebarLocked={sidebarLocked}
        worktrees={worktrees}
        checkpoints={checkpoints}
        onSelectTab={setTab}
        onJumpToBoard={handleJumpToBoard}
        onSelectSwarm={handleSelectSwarm}
        onCopyDigest={handleCopyDigest}
        onOpenSettings={() => setSettingsOpen(true)}
        onOpenShortcuts={() => setShortcutsOpen(true)}
        onOpenLauncher={() => setLauncherOpen(true)}
        onOpenPortfolio={
          sidebarLocked
            ? undefined
            : () => {
                setPortfolioOpen(true);
                void refreshPortfolio();
              }
        }
        onCreateCheckpoint={() => {
          setTab("overview");
          setCheckpointCreateNonce((n) => n + 1);
        }}
        onAckTriage={handleAckTriage}
        onOpenBoardPost={() => {
          setTab("board");
          setBoardComposeNonce((n) => n + 1);
        }}
        onOpenSpawnWorker={() => {
          setTab("ranks");
          setRosterSpawnNonce((n) => n + 1);
        }}
      />

      {!sidebarLocked && (
        <PortfolioDrawer
          open={portfolioOpen}
          portfolio={portfolio}
          swarms={swarms}
          activeSwarmId={activeSwarmId || null}
          loading={portfolioLoading}
          error={portfolioError}
          onClose={() => setPortfolioOpen(false)}
          onRefresh={() => void refreshPortfolio()}
          onSelectSwarm={(id, nextTab) => {
            handleSelectSwarm(id);
            if (nextTab) setTab(nextTab);
          }}
          onArchiveSwarm={handleArchiveSwarm}
        />
      )}

      {/* New Swarm Launcher Modal */}
      <Modal open={launcherOpen} onClose={() => setLauncherOpen(false)} title="New swarm">
        <div className="space-y-4" data-testid="swarm-launcher-modal">
          <div className="space-y-2">
            <p className="text-[12px] font-medium text-ink-2">Presets</p>
            <div className="space-y-2">
              {SWARM_PRESETS.map((p) => (
                <Card key={p.id} className="p-2.5 space-y-2 bg-board">
                  <div className="row gap-2">
                    <div className="min-w-0">
                      <p className="text-[13px] font-semibold text-ink">{p.title}</p>
                      <p className="text-[12px] text-ink-2">{p.summary}</p>
                    </div>
                    <Button
                      variant="primary"
                      data-testid={`launcher-preset-${p.id}`}
                      onClick={() => handleLaunchPreset(p)}
                      className="shrink-0"
                    >
                      {window.sidecar?.agent?.startConversation ? <><Rocket />Launch</> : <><ClipboardCopy />Copy</>}
                    </Button>
                  </div>
                </Card>
              ))}
            </div>
          </div>

          <div className="space-y-2 border-t border-hairline pt-3">
            <p className="text-[12px] font-medium text-ink-2">Custom swarm</p>
            <Input
              aria-label="Swarm title"
              data-testid="launcher-title-input"
              placeholder="Swarm title (optional)"
              value={launchTitle}
              onChange={(e) => setLaunchTitle(e.target.value)}
            />
            <Textarea
              aria-label="Swarm prompt"
              data-testid="launcher-prompt-input"
              rows={3}
              maxLength={4000}
              placeholder="/fleet Describe the goal, units, and verification gate"
              value={launchPrompt}
              onChange={(e) => setLaunchPrompt(e.target.value)}
            />
            <div className="row">
              <span className="t3 num">{launchPrompt.length}/4000</span>
              <div className="f1">
                <Button variant="ghost" onClick={() => setLauncherOpen(false)}>Close</Button>
                <Button
                  variant="primary"
                  data-testid="launcher-submit-btn"
                  disabled={launching || !launchPrompt.trim() || hasControlChars(launchPrompt) || hasControlChars(launchTitle)}
                  onClick={handleLaunchCustom}
                >
                  {window.sidecar?.agent?.startConversation ? <Rocket /> : <ClipboardCopy />}
                  {launching ? "Starting…" : window.sidecar?.agent?.startConversation ? "Launch swarm" : "Copy prompt"}
                </Button>
              </div>
            </div>
          </div>
        </div>
      </Modal>

      {/* Keyboard Shortcuts Cheatsheet (?) */}
      <Modal open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} title="Keyboard shortcuts">
        <dl className="divide-y divide-hairline text-[13px]">
          {"j / k:Overview cards,o / Enter:Chat,p:Pin,r:Reply,f:Filter,1 - 6:Tab,Ctrl/Cmd+K:Palette,?:Help".split(",").map((row) => {
            const [key, desc] = row.split(":");
            return (
              <div key={key} className="row py-2 first:pt-0 last:pb-0">
                <dt className="text-ink-2">{desc}</dt>
                <dd className="rounded-chip border border-hairline bg-board px-2 py-0 text-[12px] text-ink mono shrink-0">{key}</dd>
              </div>
            );
          })}
        </dl>
      </Modal>

      {/* Settings Dialog (Theme switch lives strictly inside Settings) */}
      <Modal open={settingsOpen} onClose={() => setSettingsOpen(false)} title="Settings">
        <div className="space-y-4">
          <div className="space-y-1">
            <div className="row">
              <span className="text-[13px] font-medium text-ink">Appearance</span>
              {embedded && hostSynced && <Badge tone="info">Synced to host</Badge>}
            </div>
            <SegmentControl
              label="Appearance theme"
              value={theme}
              onChange={(next) => { setHostSynced(false); setTheme(next); }}
              options={[{ value: "light", label: "Light" }, { value: "dark", label: "Dark" }]}
            />
          </div>
          <div className="space-y-1">
            <span className="block text-[13px] font-medium text-ink">Poll cadence</span>
            <SegmentControl
              label="Poll cadence"
              value={pollMs}
              onChange={setPollMs}
              options={[{ value: "2000", label: "2s" }, { value: "5000", label: "5s" }, { value: "0", label: "Paused" }]}
            />
          </div>
          <div className="rounded-card bg-board p-3 text-[12px] text-ink-2 space-y-1">
            <div className="f1 font-medium text-ink">
              <CommandIcon />
              <span>Fleet Multi-Agent Command v2.0.0</span>
            </div>
            <p>Reads local swarm, git worktree, and harness files over loopback with zero telemetry.</p>
          </div>
        </div>
      </Modal>
    </div>
  );
}
