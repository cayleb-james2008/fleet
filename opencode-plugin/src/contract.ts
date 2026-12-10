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
