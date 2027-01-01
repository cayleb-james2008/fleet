// Fleet in OpenCode. What it says to a chat is decided in fleet/hooks.py, the same for every app.
import { registerHeartbeat } from "./heartbeat.mjs";
import { registerHelpers } from "./helpers.mjs";
import { registerNotes } from "./notes.mjs";
import { ROOT } from "./run.mjs";

export default {
  id: "fleet",
  /** @param {any} ctx */
  async setup(ctx) {
    // Each on its own: a host that lacks one of these still gets the rest, and a chat never breaks on a note.
    for (const register of [registerNotes, registerHelpers, registerHeartbeat]) await register(ctx, ROOT).catch(() => {});
  },
};