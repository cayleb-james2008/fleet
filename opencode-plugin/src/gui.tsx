import { Command, Panel, Plugin, usePlugin, type PanelTab } from "@opencode/plugin/gui"
import { Show, createEffect, createSignal, on } from "solid-js"
import { WebContentsView } from "electron"
import { FleetPane } from "./contract"

const UI_BASE = "http://127.0.0.1:18430"
const uiUrl = (sessionID: string) => `${UI_BASE}/?conversationId=${encodeURIComponent(sessionID)}`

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
    <div style="height:100%;display:flex;flex-direction:column">
      <Show when={embedId()} fallback={<div style="padding:12px">Starting Fleet preview…</div>}>
        <ctx.embeds.View id={embedId()} visible page={uiUrl(props.session?.id ?? "")} radius={8} />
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
    console.log("fleet gui: setup running")
    const mainTab: PanelTab = {
      id: "main",
      title: "Fleet",
      closable: "compact",
      fallback: true,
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
      list: (input) => (input.open.includes("main") ? [mainTab] : []),
      render: (props) => <FleetView session={props.session} />,
    })
    } catch (err) {
      console.error("fleet gui: panel registration failed", err)
    }
    console.log("fleet gui: setup done")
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
      console.log("fleet gui: command registered")
    } catch (err) {
      console.error("fleet gui: command registration failed", err)
    }
  },
  main(ctx) {
    const views = new Map<number, { view: WebContentsView; embed: { id: string; show: (v: boolean) => void; dispose: () => void }; url: string }>()
    ctx.provide(FleetPane, {
      show: (sessionID: string, caller: { window: number }) => {
        const win = ctx.windows.get(caller.window)
        if (!win) throw new Error("fleet pane: window gone")
        const url = uiUrl(sessionID)
        let rec = views.get(caller.window)
        if (!rec) {
          const view = new WebContentsView()
          const embed = ctx.embeds.create(view, win)
          rec = { view, embed, url }
          views.set(caller.window, rec)
          void view.webContents.loadURL(url).catch(() => undefined)
        } else if (rec.url !== url) {
          rec.url = url
          void rec.view.webContents.loadURL(url).catch(() => undefined)
        }
        rec.embed.show(true)
        return rec.embed.id
      },
    })
    const offClose = ctx.windows.on("close", (win) => {
      const rec = views.get(win.id)
      if (rec) {
        rec.embed.dispose()
        rec.view.webContents.close()
        views.delete(win.id)
      }
    })
    ctx.onCleanup(() => {
      offClose()
      for (const rec of views.values()) {
        rec.embed.dispose()
        rec.view.webContents.close()
      }
      views.clear()
    })
  },
})
