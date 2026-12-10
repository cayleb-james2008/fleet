import { ComposerPill, createKeyed, type ComposerPillProps } from "@opencode/plugin/gui"
import { lastAssistantWithUsage } from "@opencode/client/solid"
import { onCleanup } from "solid-js"
import { createStore } from "solid-js/store"
import { buildPlanUsageView } from "./usage-format.mjs"

const STATS_TTL_MS = 60_000
const DAY_MS = 24 * 3600 * 1000

type StatsStore = Record<
  string,
  {
    today?: unknown
    month?: unknown
    fetchedAt: number
    pending?: boolean
  }
>

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function registerUsagePill(ctx: any): void {
  const [statsByServer, setStatsByServer] = createStore<StatsStore>({})
  const syncedLocations = new Set<string>()
  let debounceTimer: ReturnType<typeof setTimeout> | null = null

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const refreshServer = (server: any, location?: any, force = false) => {
    if (!server?.client?.experimental?.session?.stats) return
    const key = String(server.id || server.url || "default")
    const cur = statsByServer[key]
    const now = Date.now()
    if (!force && cur && (cur.pending || now - cur.fetchedAt < STATS_TTL_MS)) {
      return
    }
    const syncUsage = server.data?.location?.usage?.sync
    if (location && typeof syncUsage === "function") {
      void Promise.resolve(syncUsage(location)).catch(() => undefined)
    }
    setStatsByServer(key, { ...(cur || { fetchedAt: 0 }), pending: true })
    const startOfDay = new Date()
    startOfDay.setHours(0, 0, 0, 0)
    const todayFrom = startOfDay.getTime()
    const monthFrom = now - 30 * DAY_MS
    void Promise.all([
      server.client.experimental.session.stats({ from: todayFrom, tools: "none" }),
      server.client.experimental.session.stats({ from: monthFrom, tools: "none" }),
    ])
      .then(([today, month]) => {
        setStatsByServer(key, { today, month, fetchedAt: Date.now(), pending: false })
      })
      .catch(() => {
        setStatsByServer(key, (prev) => ({ ...(prev || { fetchedAt: 0 }), pending: false }))
      })
  }

  createKeyed(
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    () => (ctx.servers.get("sidecar") ?? ctx.sessions.current()?.server) as any,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (server: any) => {
      if (!server?.data) return
      refreshServer(server)
      const schedule = () => {
        if (debounceTimer) clearTimeout(debounceTimer)
        debounceTimer = setTimeout(() => {
          debounceTimer = null
          refreshServer(server, ctx.sessions.current()?.location, true)
        }, 1200)
      }
      const offUsage = server.data.on("session.usage.updated", schedule)
      const offStep = server.data.on("session.step.ended", schedule)
      onCleanup(() => {
        offUsage()
        offStep()
        if (debounceTimer) {
          clearTimeout(debounceTimer)
          debounceTimer = null
        }
      })
    },
  )

  ctx.add(ComposerPill, {
    id: "plan-usage",
    order: 10,
    show: (input: ComposerPillProps) => {
      const model = input.screen.composer.model()
      if (!model?.providerID) return undefined
      const session = input.session
      const server = session.server
      const data = server?.data
      const location = session.location
      const serverKey = String(server?.id || server?.url || "default")

      const syncUsage = data?.location?.usage?.sync
      if (location && typeof syncUsage === "function") {
        const locKey = `${serverKey}\0${location.directory}`
        if (!syncedLocations.has(locKey)) {
          syncedLocations.add(locKey)
          queueMicrotask(() => {
            void Promise.resolve(syncUsage(location)).catch(() => undefined)
          })
        }
      }
      if (!statsByServer[serverKey]) {
        queueMicrotask(() => refreshServer(server, location))
      }

      const limits = location ? data?.location?.usage?.limits?.(location) ?? null : null
      const providers = location ? data?.location?.provider?.list?.(location) : undefined
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const providerName = providers?.find((p: any) => p.id === model.providerID)?.name || ""

      const info = data?.session?.get?.(session.id)
      const sessionCost = data?.session?.cost?.(session.id) ?? 0
      const messages = data?.session?.message?.list?.(session.id) ?? []
      const step = lastAssistantWithUsage(messages, info?.revert?.messageID)
      const models = location ? data?.location?.model?.list?.(location) : undefined
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const modelInfo = models?.find((m: any) => m.providerID === model.providerID && m.modelID === model.modelID)
      const ctxLimit = modelInfo?.limit?.context || 0
      const stepTokens = step?.tokens
        ? (step.tokens.input || 0) + (step.tokens.cache?.read || 0)
        : 0
      const contextPct = ctxLimit > 0 && stepTokens > 0 ? Math.min(100, Math.round((stepTokens / ctxLimit) * 100)) : null

      const stats = statsByServer[serverKey]
      return buildPlanUsageView({
        model,
        providerName,
        limits,
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        todayStats: (stats?.today ?? null) as any,
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        monthStats: (stats?.month ?? null) as any,
        sessionCost,
        contextPct,
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        onRefresh: (() => refreshServer(server, location, true)) as any,
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        onOpenExternal: ((url: string) => ctx.system.openExternal(url)) as any,
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      }) as any
    },
  })
}