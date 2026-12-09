import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchHarnessState,
  fetchSwarmDelta,
  fetchSwarmSnapshot,
  fetchSwarms,
  isEmbeddedHost,
  mergeSwarmDelta,
} from "@/sidecar";
import type { HarnessStateResponse, SwarmSnapshot, SwarmSummary } from "@/types";

export function isHostSidecar(): boolean {
  if (typeof window === "undefined") return false;
  if (window.sidecar?.standalone) return false;
  return isEmbeddedHost() || window.sidecar?.conversationId !== undefined;
}

function readInitialConvId(): string | null {
  if (typeof window === "undefined") return null;
  const q = new URLSearchParams(window.location.search).get("conversationId");
  return window.sidecar?.conversationId || q || null;
}

export function useSwarmSync() {
  const [selectedSwarmId, setSelectedSwarmId] = useState<string | null>(() => readInitialConvId());
  const [swarms, setSwarms] = useState<SwarmSummary[]>([]);
  const [snap, setSnap] = useState<SwarmSnapshot | null>(null);
  const [harnessState, setHarnessState] = useState<HarnessStateResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [sseConnected, setSseConnected] = useState(false);

  const etagRef = useRef("");
  const snapRef = useRef<SwarmSnapshot | null>(null);
  snapRef.current = snap;
  const selectedRef = useRef<string | null>(selectedSwarmId);
  selectedRef.current = selectedSwarmId;
  const refreshAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const syncHostConversation = () => {
      if (!isHostSidecar()) return;
      const nextId = window.sidecar?.conversationId || null;
      if (nextId !== selectedRef.current) {
        selectedRef.current = nextId;
        etagRef.current = "";
        snapRef.current = null;
        setSnap(null);
        setError("");
        setLoading(true);
        setSelectedSwarmId(nextId);
      }
    };
    syncHostConversation();
    const id = setInterval(syncHostConversation, 1000);
    window.addEventListener("focus", syncHostConversation);
    document.addEventListener("visibilitychange", syncHostConversation);
    return () => {
      clearInterval(id);
      window.removeEventListener("focus", syncHostConversation);
      document.removeEventListener("visibilitychange", syncHostConversation);
    };
  }, []);

  const refreshSwarm = useCallback(
    async (force = false) => {
      refreshAbortRef.current?.abort();
      const ac = new AbortController();
      refreshAbortRef.current = ac;
      const hostManaged = isHostSidecar();
      const targetId = hostManaged ? window.sidecar?.conversationId || null : selectedRef.current;

      try {
        if (force) etagRef.current = "";
        const data = await fetchSwarmSnapshot(targetId, force ? "" : etagRef.current, ac.signal);
        if (ac.signal.aborted || selectedRef.current !== targetId) return;
        if (data && !data.unchanged) {
          etagRef.current = data.etag || "";
          snapRef.current = data;
          setSnap(data);
        }
        setError("");
      } catch (err) {
        if (
          ac.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError") ||
          selectedRef.current !== targetId
        ) {
          return;
        }
        setError(err instanceof Error ? err.message : "Could not load team status");
      } finally {
        if (refreshAbortRef.current === ac) refreshAbortRef.current = null;
        if (!ac.signal.aborted && selectedRef.current === targetId) setLoading(false);
      }
    },
    [],
  );

  const syncSwarmDelta = useCallback(
    async (convId: string, signal?: AbortSignal) => {
      const curSnap = snapRef.current;
      if (!curSnap || !convId || (curSnap.swarm !== convId && curSnap.conversationId !== convId)) {
        await refreshSwarm(false);
        return;
      }
      const prevHead = curSnap.head ?? 0;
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
      setError("");
      const isNoop =
        delta.unchanged ||
        (Boolean(delta.etag) &&
          delta.etag === prevEtag &&
          delta.mode !== "full" &&
          delta.ops === undefined &&
          !(delta.messagesDelta && delta.messagesDelta.length > 0));
      if (isNoop) return;
      const merged = mergeSwarmDelta(latestSnap, delta);
      if (merged) {
        etagRef.current = merged.etag || "";
        snapRef.current = merged;
        setSnap(merged);
      }
    },
    [refreshSwarm],
  );

  useEffect(() => {
    etagRef.current = "";
    void refreshSwarm(true);
    return () => {
      refreshAbortRef.current?.abort();
    };
  }, [selectedSwarmId, refreshSwarm]);

  useEffect(() => {
    let alive = true;
    const load = () => {
      fetchSwarms()
        .then((res) => {
          if (!alive) return;
          // Most recent activity first, so the session in use is at the top.
          const sorted = [...(res.swarms || [])].sort(
            (a, b) => (b.lastActivityTs || 0) - (a.lastActivityTs || 0),
          );
          setSwarms(sorted);
        })
        .catch(() => {});
    };
    load();
    const id = setInterval(load, 5000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  const selectSwarm = useCallback((id: string) => {
    selectedRef.current = id;
    setSelectedSwarmId(id);
    try {
      const url = new URL(window.location.href);
      url.searchParams.set("conversationId", id);
      window.history.replaceState(null, "", url);
    } catch {
      // URL update is a convenience; selection still applies
    }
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

  useEffect(() => {
    if (canSse || !canDelta || !deltaTargetId) return;
    let cancelled = false;
    let controller: AbortController | null = null;
    let sleepTimer: ReturnType<typeof setTimeout> | null = null;
    let sleepResolve: (() => void) | null = null;

    const sleepAbortable = (delayMs: number) =>
      new Promise<void>((resolve) => {
        if (cancelled) return resolve();
        sleepResolve = () => {
          if (sleepTimer) clearTimeout(sleepTimer);
          sleepTimer = null;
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
      let errCount = 0;
      while (!cancelled) {
        if (document.hidden) {
          await sleepAbortable(3000);
          continue;
        }
        const curSnap = snapRef.current;
        if (!curSnap || (curSnap.swarm !== deltaTargetId && curSnap.conversationId !== deltaTargetId)) {
          await sleepAbortable(2000);
          continue;
        }
        const since = typeof curSnap.head === "number" && curSnap.head > 0 ? curSnap.head : 0;
        const reqEtag = etagRef.current || curSnap.etag || "";
        controller = new AbortController();
        const startedAt = Date.now();
        try {
          const delta = await fetchSwarmDelta(deltaTargetId, {
            since,
            etag: reqEtag,
            waitMs: 20_000,
            signal: controller.signal,
          });
          if (cancelled || controller.signal.aborted) break;
          errCount = 0;
          setError("");
          const latestSnap = snapRef.current;
          if (!latestSnap || (latestSnap.swarm !== deltaTargetId && latestSnap.conversationId !== deltaTargetId)) {
            continue;
          }
          const isNoop =
            delta.unchanged ||
            (Boolean(delta.etag) &&
              delta.etag === reqEtag &&
              delta.mode !== "full" &&
              delta.ops === undefined &&
              !(delta.messagesDelta && delta.messagesDelta.length > 0));
          if (isNoop) {
            if (Date.now() - startedAt < 250) await sleepAbortable(2000);
            continue;
          }
          const merged = mergeSwarmDelta(latestSnap, delta);
          if (merged) {
            etagRef.current = merged.etag || "";
            snapRef.current = merged;
            setSnap(merged);
          }
        } catch (err) {
          if (cancelled || controller?.signal.aborted || (err instanceof DOMException && err.name === "AbortError")) break;
          errCount += 1;
          const backoff = Math.min(30_000, 1500 * Math.pow(2, Math.min(errCount - 1, 4)));
          const msg = err instanceof Error ? err.message : "";
          if (msg.includes("(404)")) {
            await refreshRef.current(false);
            await sleepAbortable(errCount === 1 ? 2000 : backoff);
          } else {
            setError(msg || "Lost live connection");
            await sleepAbortable(backoff);
          }
        } finally {
          controller = null;
        }
      }
    };

    void runLoop();
    return () => {
      cancelled = true;
      document.removeEventListener("visibilitychange", onVisibility);
      controller?.abort();
      sleepResolve?.();
    };
  }, [canSse, canDelta, deltaTargetId]);

  useEffect(() => {
    if (!canSse && canDelta && deltaTargetId) return;
    const ac = new AbortController();
    const intervalMs = sseConnected ? 15_000 : 2500;
    const id = setInterval(() => {
      if (document.hidden || ac.signal.aborted) return;
      if (canSse && canDelta && activeConvId && snapRef.current) {
        void syncDeltaRef.current(activeConvId, ac.signal).catch(() => refreshRef.current(false));
      } else {
        void refreshRef.current(false);
      }
    }, intervalMs);
    return () => {
      ac.abort();
      clearInterval(id);
    };
  }, [canSse, canDelta, sseConnected, deltaTargetId, activeConvId]);

  useEffect(() => {
    if (!canSse || !activeConvId || typeof EventSource === "undefined") {
      setSseConnected(false);
      return;
    }
    const ac = new AbortController();
    let pingSyncPending = false;
    const es = new EventSource(`/api/swarm/stream?conversationId=${encodeURIComponent(activeConvId)}`);
    es.onopen = () => {
      if (!ac.signal.aborted) setSseConnected(true);
    };
    es.addEventListener("swarm", (ev) => {
      if (ac.signal.aborted) return;
      setSseConnected(true);
      try {
        const d = JSON.parse((ev as MessageEvent).data || "{}");
        if (d?.etag && d.etag !== etagRef.current) {
          if (canDelta) {
            void syncDeltaRef.current(activeConvId, ac.signal).catch(() => refreshRef.current(false));
          } else {
            void refreshRef.current(false);
          }
        }
      } catch {
        if (!ac.signal.aborted) void refreshRef.current(false);
      }
    });
    es.addEventListener("ping", () => {
      if (ac.signal.aborted) return;
      setSseConnected(true);
      if (canDelta && !document.hidden && snapRef.current && !pingSyncPending) {
        pingSyncPending = true;
        void syncDeltaRef.current(activeConvId, ac.signal).finally(() => {
          pingSyncPending = false;
        });
      }
    });
    es.onerror = () => {
      if (!ac.signal.aborted) setSseConnected(false);
    };
    return () => {
      ac.abort();
      es.close();
      setSseConnected(false);
    };
  }, [canSse, canDelta, activeConvId]);

  return {
    snap,
    swarms,
    selectedSwarmId,
    selectSwarm,
    harnessState,
    setHarnessState,
    loading,
    error,
    refreshSwarm,
  };
}
