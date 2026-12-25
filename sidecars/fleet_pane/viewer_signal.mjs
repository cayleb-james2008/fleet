/**
 * Tells the OpenCode swarm sync somebody is looking: touch one file in its root
 * while a page is asking for data (scripts/sync_idle.py only stats it). Hidden
 * and frozen pages ask for nothing, so they stop counting after VIEWER_TTL_MS.
 */
import { closeSync, openSync, statSync, utimesSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';

/** Same margin as VIEWER_TTL_S in sync_idle.py: a visible page asks every 15 s. */
export const VIEWER_TTL_MS = 25_000;

export function viewerFile(env = process.env) {
  const root =
    env.FLEET_OPENCODE_SWARM_ROOT ||
    join(env.XDG_DATA_HOME || join(homedir(), '.local', 'share'), 'unified-agent-harness', 'opencode-swarm');
  return join(root, 'viewer.touch');
}

/** Whether any page asked for data lately, read from the file. */
export function looking(file = viewerFile()) {
  try {
    return Date.now() - statSync(file).mtimeMs < VIEWER_TTL_MS;
  } catch {
    return false;
  }
}

export function createViewerSignal(file = viewerFile()) {
  let lastAsk = 0;
  let lastTouch = 0;
  return {
    touch() {
      lastAsk = Date.now();
      if (lastAsk - lastTouch < 2000) return;
      try {
        const now = new Date();
        try {
          utimesSync(file, now, now);
        } catch {
          closeSync(openSync(file, 'a'));
        }
        lastTouch = lastAsk;
      } catch {
        // No swarm root yet: there is no sync to wake.
      }
    },
    active: () => Date.now() - lastAsk < VIEWER_TTL_MS,
  };
}
