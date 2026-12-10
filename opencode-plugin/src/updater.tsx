import { Command, SettingsPage, TitlebarItem, type IconName } from "@opencode/plugin/gui"
import { createEffect, on, Show } from "solid-js"
import { AppUpdater, type UpdaterStateType } from "./contract"

const CHECK_INTERVAL_MS = 30 * 60_000
const INITIAL_CHECK_DELAY_MS = 4_000

function shortVer(ver: string): string {
  const m = /dev-(\d+)/.exec(ver)
  if (m) return `dev-${m[1]}`
  return ver.replace(/^v/, "")
}

// Lazy-load Node built-ins strictly inside main(ctx) so the window renderer
// bundle never evaluates top-level `require("node:*")` calls.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function loadNodeModule(name: string): any {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const req = (globalThis as any).require || (typeof require === "function" ? require : null)
  if (!req) throw new Error(`Node require unavailable for ${name}`)
  return req(name)
}

function resolveUpdaterScript(): string {
  const fs = loadNodeModule("node:fs")
  const os = loadNodeModule("node:os")
  const path = loadNodeModule("node:path")
  const home = String(os.homedir())
  const candidates = [
    path.join(home, ".local", "bin", "opencode-rune-update"),
    path.join(home, "Work", "projects", "fleet", "opencode-plugin", "scripts", "opencode-rune-update.py"),
  ]
  for (const cand of candidates) {
    if (fs.existsSync(cand)) return cand
  }
  return candidates[0]
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function registerUpdaterMain(ctx: any): void {
  const { spawn } = loadNodeModule("node:child_process")
  const scriptPath = resolveUpdaterScript()
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  let activeProc: any = null
  let state: UpdaterStateType = {
    status: "idle",
    currentVersion: String(ctx.app?.version || ""),
    latestVersion: "",
    installedVersion: "",
    updateAvailable: false,
    percent: 0,
    message: "",
    error: "",
    releaseUrl: "",
    checkedAt: 0,
  }

  let provider: { changed(): void } | null = null
  const updateState = (patch: Partial<UpdaterStateType>) => {
    state = { ...state, ...patch }
    provider?.changed()
  }

  const runCheck = (): Promise<UpdaterStateType> => {
    if (
      state.status === "downloading" ||
      state.status === "verifying" ||
      state.status === "installing" ||
      state.status === "ready"
    ) {
      return Promise.resolve(state)
    }
    updateState({ status: "checking", error: "", message: "Checking for OpenCode updates..." })
    const args = [scriptPath, "check", "--json"]
    if (state.currentVersion) args.push("--current", state.currentVersion)
    return new Promise((resolve) => {
      const child = spawn("python3", args, { stdio: ["ignore", "pipe", "pipe"] })
      let stdout = ""
      let stderr = ""
      child.stdout?.on("data", (chunk: unknown) => {
        stdout += String(chunk)
      })
      child.stderr?.on("data", (chunk: unknown) => {
        stderr += String(chunk)
      })
      child.on("error", (err: Error) => {
        updateState({
          status: "error",
          error: err.message,
          message: `Update check failed: ${err.message}`,
          checkedAt: Date.now(),
        })
        resolve(state)
      })
      child.on("close", (code: number | null) => {
        try {
          const parsed = JSON.parse(stdout.trim() || "{}")
          if (code === 0 && parsed.ok) {
            const cur = String(parsed.currentVersion || state.currentVersion || "")
            const latest = String(parsed.latestVersion || "")
            const avail = Boolean(parsed.updateAvailable)
            updateState({
              status: avail ? "available" : "up-to-date",
              currentVersion: cur,
              latestVersion: latest,
              updateAvailable: avail,
              percent: avail ? 0 : 100,
              releaseUrl: String(parsed.releaseUrl || ""),
              error: "",
              message: avail
                ? `OpenCode ${latest} is available (installed: ${cur || "unknown"}).`
                : `OpenCode ${cur || latest} is up to date.`,
              checkedAt: Date.now(),
            })
          } else {
            const errMsg = String(parsed.error || stderr.trim() || `exit ${code}`)
            updateState({
              status: "error",
              error: errMsg,
              message: `Update check failed: ${errMsg}`,
              checkedAt: Date.now(),
            })
          }
        } catch (err) {
          const errMsg = stderr.trim() || String(err)
          updateState({
            status: "error",
            error: errMsg,
            message: `Update check failed: ${errMsg}`,
            checkedAt: Date.now(),
          })
        }
        resolve(state)
      })
    })
  }

  const runInstall = (): Promise<UpdaterStateType> => {
    if (
      activeProc ||
      state.status === "downloading" ||
      state.status === "verifying" ||
      state.status === "installing"
    ) {
      return Promise.resolve(state)
    }
    if (state.status === "ready") return Promise.resolve(state)
    updateState({ status: "downloading", percent: 1, error: "", message: "Starting OpenCode update..." })
    const args = [scriptPath, "install", "--json-progress"]
    if (state.currentVersion) args.push("--current", state.currentVersion)
    return new Promise((resolve) => {
      const child = spawn("python3", args, { stdio: ["ignore", "pipe", "pipe"] })
      activeProc = child
      let buf = ""
      let stderr = ""
      const handleLine = (line: string) => {
        const trimmed = line.trim()
        if (!trimmed) return
        try {
          const ev = JSON.parse(trimmed)
          const stage = String(ev.stage || "")
          const ver = String(ev.version || state.latestVersion || "")
          const pct = typeof ev.percent === "number" ? ev.percent : state.percent
          const msg = String(ev.message || "")
          if (stage === "checking") {
            updateState({ status: "checking", percent: pct, message: msg })
          } else if (stage === "downloading") {
            updateState({ status: "downloading", latestVersion: ver || state.latestVersion, percent: pct, message: msg })
          } else if (stage === "verifying") {
            updateState({ status: "verifying", latestVersion: ver || state.latestVersion, percent: pct, message: msg })
          } else if (stage === "installing") {
            updateState({ status: "installing", latestVersion: ver || state.latestVersion, percent: pct, message: msg })
          } else if (stage === "up-to-date") {
            updateState({
              status: "up-to-date",
              currentVersion: ver || state.currentVersion,
              latestVersion: ver || state.latestVersion,
              updateAvailable: false,
              percent: 100,
              error: "",
              message: msg,
              checkedAt: Date.now(),
            })
          } else if (stage === "done") {
            updateState({
              status: "ready",
              latestVersion: ver || state.latestVersion,
              installedVersion: ver || state.latestVersion,
              updateAvailable: false,
              percent: 100,
              error: "",
              message: msg || `OpenCode ${ver} installed. Click Restart to launch.`,
              checkedAt: Date.now(),
            })
          } else if (stage === "error") {
            updateState({ status: "error", percent: 0, error: msg, message: msg })
          }
        } catch {
          // ignore non-JSON lines
        }
      }
      child.stdout?.on("data", (chunk: unknown) => {
        buf += String(chunk)
        const lines = buf.split("\n")
        buf = lines.pop() ?? ""
        for (const ln of lines) handleLine(ln)
      })
      child.stderr?.on("data", (chunk: unknown) => {
        stderr += String(chunk)
      })
      child.on("error", (err: Error) => {
        activeProc = null
        updateState({ status: "error", percent: 0, error: err.message, message: `Update failed: ${err.message}` })
        resolve(state)
      })
      child.on("close", (code: number | null) => {
        if (buf.trim()) handleLine(buf)
        activeProc = null
        if (code !== 0 && state.status !== "error" && state.status !== "ready") {
          const msg = stderr.trim() || `Updater exited with code ${code}`
          updateState({ status: "error", percent: 0, error: msg, message: msg })
        }
        resolve(state)
      })
    })
  }

  const runRestart = (): boolean => {
    try {
      const helper = spawn("python3", [scriptPath, "restart", "--wait-pid", String(process.pid)], {
        detached: true,
        stdio: "ignore",
      })
      helper.unref?.()
    } catch (err) {
      ctx.log?.write?.("error", "opencode updater restart helper failed", { error: String(err) })
      return false
    }
    setTimeout(() => {
      try {
        for (const win of ctx.windows?.list?.() || []) {
          try {
            win.close?.()
          } catch {
            // ignore
          }
        }
      } catch {
        // fallback handled by detached restart helper
      }
    }, 150)
    return true
  }

  provider = ctx.provide(AppUpdater, {
    state: () => state,
    check: () => runCheck(),
    install: () => runInstall(),
    restart: () => runRestart(),
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any)

  const initialTimer = setTimeout(() => void runCheck(), INITIAL_CHECK_DELAY_MS)
  const intervalTimer = setInterval(() => void runCheck(), CHECK_INTERVAL_MS)
  ctx.onCleanup(() => {
    clearTimeout(initialTimer)
    clearInterval(intervalTimer)
    if (activeProc) {
      try {
        activeProc.kill?.("SIGTERM")
      } catch {
        // ignore
      }
      activeProc = null
    }
  })
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function registerUpdaterUI(ctx: any): void {
  const updater = ctx.main(AppUpdater)
  let notifiedReadyVersion = ""
  let notifiedErrorText = ""

  createEffect(
    on(
      () => updater.state(),
      (st) => {
        if (!st) return
        if (st.status === "ready" && st.installedVersion && notifiedReadyVersion !== st.installedVersion) {
          notifiedReadyVersion = st.installedVersion
          ctx.toast.show({
            title: `OpenCode ${shortVer(st.installedVersion)} installed`,
            description: "Ready to launch the updated version.",
            variant: "success",
            persistent: true,
            actions: [
              {
                label: "Restart now",
                run: () => {
                  void updater.restart()
                },
              },
            ],
          })
        } else if (st.status === "error" && st.error && notifiedErrorText !== st.error) {
          notifiedErrorText = st.error
          ctx.toast.show({
            title: "OpenCode update failed",
            description: st.error,
            variant: "error",
            actions: [
              {
                label: "Retry",
                run: () => {
                  notifiedErrorText = ""
                  void updater.install()
                },
              },
            ],
          })
        }
      },
    ),
  )

  const triggerCheckOrInstall = () => {
    const st = updater.state()
    if (!st) {
      void updater.check()
      return
    }
    if (st.status === "ready") {
      void updater.restart()
      return
    }
    if (st.status === "available" || st.status === "error") {
      void updater.install()
      return
    }
    if (st.status === "downloading" || st.status === "verifying" || st.status === "installing" || st.status === "checking") {
      return
    }
    void updater.check().then((next: UpdaterStateType) => {
      if (next.status === "available") {
        ctx.toast.show({
          title: `OpenCode ${shortVer(next.latestVersion)} available`,
          description: `Installed: ${shortVer(next.currentVersion) || "unknown"}`,
          variant: "default",
          actions: [
            {
              label: "Update now",
              run: () => {
                void updater.install()
              },
            },
          ],
        })
      } else if (next.status === "up-to-date") {
        ctx.toast.show({
          title: "OpenCode is up to date",
          description: next.currentVersion ? `Version ${next.currentVersion}` : undefined,
          variant: "success",
        })
      }
    })
  }

  ctx.add(TitlebarItem, () => {
    const st = updater.state()
    if (!st) {
      return {
        id: "opencode-update",
        label: "Update",
        title: "Check for OpenCode updates",
        icon: "download" as IconName,
        run: triggerCheckOrInstall,
      }
    }
    if (st.status === "ready") {
      const sv = shortVer(st.installedVersion || st.latestVersion)
      return {
        id: "opencode-update",
        label: sv ? `Restart (${sv})` : "Restart to update",
        title: `OpenCode ${st.installedVersion || st.latestVersion} is installed — click to restart`,
        icon: "circle-check" as IconName,
        run: () => void updater.restart(),
      }
    }
    if (st.status === "downloading") {
      return {
        id: "opencode-update",
        label: `Updating ${st.percent}%`,
        title: st.message || "Downloading OpenCode update…",
        icon: "download" as IconName,
        busy: true,
      }
    }
    if (st.status === "verifying" || st.status === "installing") {
      return {
        id: "opencode-update",
        label: st.status === "verifying" ? "Verifying…" : "Installing…",
        title: st.message || "Installing OpenCode update…",
        icon: "download" as IconName,
        busy: true,
      }
    }
    if (st.status === "checking") {
      return {
        id: "opencode-update",
        label: "Checking…",
        title: "Checking for OpenCode updates…",
        icon: "download" as IconName,
        busy: true,
      }
    }
    if (st.status === "available") {
      const sv = shortVer(st.latestVersion)
      return {
        id: "opencode-update",
        label: sv ? `Update ${sv}` : "Update available",
        title: `Download and install OpenCode ${st.latestVersion}`,
        icon: "download" as IconName,
        run: () => void updater.install(),
      }
    }
    if (st.status === "error") {
      return {
        id: "opencode-update",
        label: "Retry update",
        title: st.error || "Update failed — click to retry",
        icon: "circle-exclamation" as IconName,
        run: () => void updater.install(),
      }
    }
    return {
      id: "opencode-update",
      label: "Update",
      title: st.currentVersion
        ? `OpenCode ${st.currentVersion} is up to date — click to check again`
        : "Check for OpenCode updates",
      icon: "download" as IconName,
      run: triggerCheckOrInstall,
    }
  })

  ctx.add(SettingsPage, {
    id: "opencode-updates",
    page: "general",
    section: "general",
    title: "OpenCode updates",
    entries: [
      {
        id: "opencode-updates-row",
        title: "OpenCode Desktop update",
        description: "Check, download, install, and restart OpenCode",
        keywords: "update upgrade appimage restart rune version",
      },
    ],
    render: () => {
      const st = () => updater.state()
      const busy = () => {
        const s = st()?.status
        return s === "checking" || s === "downloading" || s === "verifying" || s === "installing"
      }
      const desc = () => {
        const s = st()
        if (!s) return "Checking OpenCode version…"
        if (s.message) return s.message
        if (s.currentVersion) return `Installed: ${s.currentVersion}`
        return "Check GitHub releases for the latest OpenCode build."
      }
      return (
        <ctx.ui.SettingsRow
          id="opencode-updates-row"
          title="OpenCode Desktop update"
          description={desc()}
        >
          <Show
            when={st()?.status === "ready"}
            fallback={
              <ctx.ui.Button
                variant={st()?.status === "available" ? "contrast" : "neutral"}
                size="small"
                icon="download"
                busy={busy()}
                onClick={triggerCheckOrInstall}
              >
                {st()?.status === "available"
                  ? `Install ${shortVer(st()?.latestVersion || "")}`
                  : st()?.status === "error"
                    ? "Retry update"
                    : "Check for updates"}
              </ctx.ui.Button>
            }
          >
            <ctx.ui.Button
              variant="contrast"
              size="small"
              icon="circle-check"
              onClick={() => void updater.restart()}
            >
              Restart OpenCode
            </ctx.ui.Button>
          </Show>
        </ctx.ui.SettingsRow>
      )
    },
  })

  ctx.add(Command, () => ({
    id: "update-opencode",
    title: updater.state()?.status === "available"
      ? `Update OpenCode to ${shortVer(updater.state()?.latestVersion || "")}`
      : "Check & update OpenCode",
    description: "Download, verify SHA-256, and install the latest OpenCode desktop release",
    keywords: "update upgrade appimage opencode rune version",
    run: triggerCheckOrInstall,
  }))

  ctx.add(Command, () => ({
    id: "restart-opencode-update",
    title: "Restart OpenCode to apply update",
    description: "Quit and relaunch OpenCode into the newly installed version",
    keywords: "restart relaunch update apply opencode",
    enabled: updater.state()?.status === "ready",
    run: () => void updater.restart(),
  }))
}