import { Schema } from "effect"
import { Ipc } from "@opencode/plugin/gui"

// Window -> main: ensure this window's Fleet embed shows the given session's
// swarm, and return the embed id for ctx.embeds.View.
export const FleetPane = Ipc.define({
  id: "fleet.pane",
  methods: {
    show: { input: Schema.String, output: Schema.String },
  },
})

// Window -> main: ensure this window's Fleet IDE embed shows the Agentic IDE, and return the embed id for ctx.embeds.View.
export const FleetIdePane = Ipc.define({
  id: "fleet.idePane",
  methods: {
    show: { input: Schema.String, output: Schema.String },
  },
})

export const UpdaterState = Schema.Struct({
  status: Schema.Literals([
    "idle",
    "checking",
    "available",
    "downloading",
    "verifying",
    "installing",
    "ready",
    "up-to-date",
    "error",
  ]),
  currentVersion: Schema.String,
  latestVersion: Schema.String,
  installedVersion: Schema.String,
  updateAvailable: Schema.Boolean,
  percent: Schema.Number,
  message: Schema.String,
  error: Schema.String,
  releaseUrl: Schema.String,
  checkedAt: Schema.Number,
})

export type UpdaterStateType = typeof UpdaterState.Type

// Window <-> main: check, download+verify+install, and click-to-restart OpenCode (Rune).
export const AppUpdater = Ipc.define({
  id: "fleet.updater",
  state: UpdaterState,
  methods: {
    check: { output: UpdaterState },
    install: { output: UpdaterState },
    restart: { output: Schema.Boolean },
  },
})