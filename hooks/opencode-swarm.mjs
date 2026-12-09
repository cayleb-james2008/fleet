// Bridge OpenCode sessions into the Fleet swarm pane's on-disk view.
// Writes only under <data>/unified-agent-harness/opencode-swarm/brain/<root>/.
import { existsSync, mkdirSync, renameSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

const sessions = new Map();

export function swarmRoot() {
  if (process.env.FLEET_OPENCODE_SWARM_ROOT) return process.env.FLEET_OPENCODE_SWARM_ROOT;
  const data = process.env.XDG_DATA_HOME || join(homedir(), ".local", "share");
  return join(data, "unified-agent-harness", "opencode-swarm");
}

function propsOf(event) {
  return event?.properties ?? event?.data ?? event ?? {};
}

function rootOf(rec) {
  let cur = rec;
  const seen = new Set();
  while (cur && cur.parentID && !seen.has(cur.id)) {
    seen.add(cur.id);
    const parent = sessions.get(cur.parentID);
    if (!parent) return cur.parentID;
    cur = parent;
  }
  return cur ? cur.id : "";
}

function nameFor(s, used) {
  const base = String(s.agent || (s.parentID ? "worker" : "coordinator"))
    .replace(/[^A-Za-z0-9_.-]+/g, "-")
    .replace(/^-+|-+$/g, "") || "agent";
  let name = base;
  if (used.has(name)) name = `${base}-${s.id.slice(-4)}`;
  let n = 2;
  while (used.has(name)) name = `${base}-${s.id.slice(-4)}-${n++}`;
  used.add(name);
  return name;
}

function writeRoot(rootId) {
  const all = [...sessions.values()].filter((s) => rootOf(s) === rootId);
  if (!all.length) return;
  const root = sessions.get(rootId);
  const dir = join(swarmRoot(), "brain", rootId, ".system_generated", "swarm");
  mkdirSync(dir, { recursive: true });
  const members = {};
  const used = new Set();
  for (const s of all) {
    if (s.deleted && s.id !== rootId) continue;
    const killed = Boolean(s.deleted || s.archived);
    members[nameFor(s, used)] = {
      conversation_id: s.id,
      role: s.id === rootId ? "coordinator" : "worker",
      desired_state: killed ? "KILLED" : "RUNNING",
      desired_model: s.model || "",
      applied_model: s.model || "",
      workspace_mode: "inherit",
      phase: killed ? "KILLED" : s.busy ? "RUNNING" : "WAITING",
      wake_mode: s.busy ? "working" : "mentions",
      wait_since: 0,
      last_read_seq: 0,
      last_nudged_seq: 0,
      last_park_blocked_seq: 0,
      killed,
      model: s.model || "",
    };
  }
  const tmp = join(dir, `.members.${process.pid}.${Date.now()}.tmp`);
  writeFileSync(tmp, JSON.stringify({ title: root?.title || "OpenCode session", members }, null, 1));
  renameSync(tmp, join(dir, "members.json"));
  const meta = join(dir, "swarm.json");
  if (!existsSync(meta)) {
    writeFileSync(meta, JSON.stringify({ version: 1, backend: "opencode", swarm_id: rootId, created_at: new Date().toISOString() }));
  }
}

export function recordEvent(event) {
  const type = typeof event?.type === "string" ? event.type : "";
  if (!type.startsWith("session.")) return null;
  const p = propsOf(event);
  const info = p?.info ?? p?.session ?? null;
  const id = info?.id ?? p?.sessionID ?? p?.session?.id;
  if (!id) return null;
  const rec = sessions.get(id) || { id, updated: 0 };
  if (info && typeof info === "object") {
    if (typeof info.parentID === "string") rec.parentID = info.parentID;
    if (typeof info.title === "string") rec.title = info.title;
    if (typeof info.agent === "string") rec.agent = info.agent;
    if (info.model && typeof info.model === "object") {
      rec.model = `${info.model.providerID || ""}/${info.model.id || ""}${info.model.variant ? "#" + info.model.variant : ""}`;
    }
    if (info.time && info.time.archived) rec.archived = true;
  }
  if (type === "session.status") {
    const st = p?.status?.type;
    rec.busy = st === "busy" || st === "retry";
  } else if (type === "session.idle") {
    rec.busy = false;
  } else if (type === "session.deleted") {
    rec.deleted = true;
    rec.busy = false;
  }
  rec.updated = Date.now();
  sessions.set(id, rec);
  const rootId = rootOf(rec);
  if (rootId) writeRoot(rootId);
  return { sessionID: id, rootID: rootId };
}

export function resetForTests() {
  sessions.clear();
}
