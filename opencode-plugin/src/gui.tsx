import { Command, MenuItem, Panel, Plugin, usePlugin, type PanelTab } from "@opencode/plugin/gui"
import { Show, createEffect, createSignal, on } from "solid-js"
import { WebContentsView } from "electron"
import { FleetIdePane, FleetPane } from "./contract"
import { registerUsagePill } from "./usage-pill"
import { registerUpdaterMain, registerUpdaterUI } from "./updater"

const UI_BASE = "http://127.0.0.1:18430"
const uiUrl = (sessionID: string) => `${UI_BASE}/?conversationId=${encodeURIComponent(sessionID)}`
const IDE_BASE = "http://127.0.0.1:4780"
const ideUrl = () => `${IDE_BASE}/`
const RETRY_DELAYS_MS = [500, 1000, 1500, 2500, 4000, 6000]

function FleetView(props: { session: { id: string } }) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const ctx: any = usePlugin()
  const [embedId, setEmbedId] = createSignal<string | undefined>(undefined)
  createEffect(
    on(
      () => props.session?.id,
      (sessionID) => {
        if (!sessionID) return
        void ctx
          .main(FleetPane)
          .show(sessionID)
          .then((id: string) => setEmbedId(id))
          .catch(() => setEmbedId(undefined))
      },
    ),
  )
  return (
    <div style="height:100%;width:100%">
      <Show when={embedId()} fallback={<div style="padding:12px">Starting Fleet preview…</div>}>
        <ctx.embeds.View id={embedId()} visible page={uiUrl(props.session?.id ?? "")} radius={8} class="h-full w-full" />
      </Show>
    </div>
  )
}

function FleetIdeView(props: { session: { id: string } }) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const ctx: any = usePlugin()
  const [embedId, setEmbedId] = createSignal<string | undefined>(undefined)
  createEffect(
    on(
      () => props.session?.id,
      (sessionID) => {
        if (!sessionID) return
        void ctx
          .main(FleetIdePane)
          .show(sessionID)
          .then((id: string) => setEmbedId(id))
          .catch(() => setEmbedId(undefined))
      },
    ),
  )
  return (
    <div style="height:100%;width:100%">
      <Show when={embedId()} fallback={<div style="padding:12px">Starting Fleet IDE…</div>}>
        <ctx.embeds.View id={embedId()} visible page={ideUrl()} radius={8} class="h-full w-full" />
      </Show>
    </div>
  )
}

export default Plugin.define({
  i18n: {
    en: {
      title: "Fleet",
      "panel.title": "Fleet",
      "command.toggle": "Toggle Fleet pane",
    },
  },
  setup(ctx) {
    const mainTab: PanelTab = {
      id: "main",
      title: "Fleet",
      pinned: true,
      closable: false,
      fallback: true,
    }
    const ideTab: PanelTab = {
      id: "ide",
      title: "IDE",
      closable: false,
      draggable: false,
    }
    try {
      ctx.add(Panel, {
        id: "main",
        region: "side",
        mobile: {
          title: "Fleet",
          order: 45,
          kind: "menu",
        },
        list: () => [mainTab, ideTab],
        render: (props) => (props.tab.id === "ide" ? <FleetIdeView session={props.session} /> : <FleetView session={props.session} />),
      })
    } catch (err) {
      console.error("fleet gui: panel registration failed", err)
    }
    try {
      ctx.add(MenuItem, {
        menu: "session.panel",
        id: "open",
        get title() {
          return ctx.t("panel.title")
        },
        icon: "sessions-stack",
        keybind: `${ctx.id}.toggle`,
        order: 45,
        get opened() {
          const session = ctx.sessions.current()
          return session ? ctx.layout.state(`${ctx.id}:main`, session) !== "closed" : false
        },
        run: () => {
          const cur = ctx.sessions.current()
          if (cur) ctx.layout.open(`${ctx.id}:main`, cur)
        },
      })
    } catch (err) {
      console.error("fleet gui: menu registration failed", err)
    }
    try {
      ctx.add(
        Command,
        (): Command => ({
          id: "toggle",
          title: "Toggle Fleet pane",
          keywords: "swarm live preview watch fleet",
          run: () => {
            const session = ctx.sessions.current()
            if (session) ctx.layout.toggle(`${ctx.id}:main`, session)
          },
        }),
      )
    } catch (err) {
      console.error("fleet gui: command registration failed", err)
    }
    try {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      ;(registerUsagePill as (c: any) => void)(ctx)
    } catch (err) {
      console.error("fleet gui: usage pill registration failed", err)
    }
    try {
      registerUpdaterUI(ctx)
    } catch (err) {
      console.error("fleet gui: updater UI registration failed", err)
    }
  },
  main(ctx) {
    try {
      registerUpdaterMain(ctx)
    } catch (err) {
      console.error("fleet gui: updater main registration failed", err)
    }
    type PaneRec = {
      view: WebContentsView
      embed: { id: string; show: (v: boolean) => void; dispose: () => void }
      url: string
      retryTimer: ReturnType<typeof setTimeout> | null
      retries: number
    }
    const panes = new Map<string, Map<number, PaneRec>>()
    const clearRetry = (rec: { retryTimer: ReturnType<typeof setTimeout> | null }) => {
      if (rec.retryTimer) {
        clearTimeout(rec.retryTimer)
        rec.retryTimer = null
      }
    }
    const registerPane = (kind: string, base: string, urlOf: (sid: string) => string) => {
      const views = new Map<number, PaneRec>()
      panes.set(kind, views)
      return {
        show: (sessionID: unknown, caller: { window: number }) => {
          const sid = typeof sessionID === "string" ? sessionID : ""
          const win = ctx.windows.get(caller.window)
          if (!win) throw new Error(kind + " pane: window gone")
          const url = urlOf(sid)
          let rec = views.get(caller.window)
          if (!rec) {
            const view = new WebContentsView()
            const embed = ctx.embeds.create(view, win)
            rec = { view, embed, url, retryTimer: null, retries: 0 }
            views.set(caller.window, rec)
            const ownRec = rec
            view.webContents.on("did-finish-load", () => {
              if (views.get(caller.window) !== ownRec) return
              ownRec.retries = 0
              clearRetry(ownRec)
            })
            view.webContents.on(
              "did-fail-load",
              (_ev: unknown, errorCode: number, _desc: string, validatedURL: string, isMainFrame: boolean) => {
                if (views.get(caller.window) !== ownRec || !isMainFrame || errorCode === -3) return
                if (!String(validatedURL || "").startsWith(base)) return
                if (ownRec.retries >= RETRY_DELAYS_MS.length) return
                const delay = RETRY_DELAYS_MS[ownRec.retries++]
                clearRetry(ownRec)
                ownRec.retryTimer = setTimeout(() => {
                  if (views.get(caller.window) !== ownRec) return
                  ownRec.retryTimer = null
                  void ownRec.view.webContents.loadURL(ownRec.url).catch(() => undefined)
                }, delay)
              },
            )
            void view.webContents.loadURL(url).catch(() => undefined)
          } else if (rec.url !== url) {
            rec.url = url
            rec.retries = 0
            clearRetry(rec)
            void rec.view.webContents.loadURL(url).catch(() => undefined)
          }
          rec.embed.show(true)
          return rec.embed.id
        },
      }
    }
    ctx.provide(FleetPane, registerPane("fleet", UI_BASE, uiUrl) as any)
    ctx.provide(FleetIdePane, registerPane("ide", IDE_BASE, () => ideUrl()) as any)
    const offClose = ctx.windows.on("close", (win) => {
      for (const views of panes.values()) {
        const rec = views.get(win.id)
        if (rec) {
          clearRetry(rec)
          rec.embed.dispose()
          rec.view.webContents.close()
          views.delete(win.id)
        }
      }
    })
    ctx.onCleanup(() => {
      offClose()
      for (const views of panes.values()) {
        for (const rec of views.values()) {
          clearRetry(rec)
          rec.embed.dispose()
          rec.view.webContents.close()
        }
        views.clear()
      }
    })
  },
})