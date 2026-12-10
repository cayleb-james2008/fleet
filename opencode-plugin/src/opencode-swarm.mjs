// Bridge OpenCode sessions into the Fleet swarm pane's on-disk view.
// Writes only under <data>/unified-agent-harness/opencode-swarm/brain/<root>/.
import { existsSync, mkdirSync, readFileSync, renameSync, unlinkSync, writeFileSync } from "node:fs";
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
    let parent = sessions.get(cur.parentID);
    if (!parent) {
      // Parent not seen yet (plugin (re)loaded after it was created): stub it so
      // the child groups under the right root now and upgrades when info arrives.
      parent = { id: cur.parentID, stub: true, updated: 0 };
      sessions.set(parent.id, parent);
    }
    cur = parent;
  }
  return cur ? cur.id : "";
}

export function needsInfo(id) {
  const r = sessions.get(id);
  // agent AND model are both required: SDK Session agent/model are optional,
  // and a rec missing either stays nameless/model-less in the pane forever.
  return !r || !r.agent || !r.model;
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

function boardHead(dir) {
  let head = 0;
  try {
    for (const line of readFileSync(join(dir, "board.jsonl"), "utf8").split("\n")) {
      if (!line.trim()) continue;
      const seq = JSON.parse(line)?.seq;
      if (Number.isFinite(seq) && seq > head) head = seq;
    }
  } catch { /* no board yet */ }
  return head;
}

function writeRoot(rootId, triggerId) {
  const all = [...sessions.values()]
    .filter((s) => rootOf(s) === rootId)
    .sort((a, b) => (a.id !== rootId) - (b.id !== rootId) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  if (!all.length) return;
  const root = sessions.get(rootId);
  const dir = join(swarmRoot(), "brain", rootId, ".system_generated", "swarm");
  const rootBare = root && !root.agent && !root.model && !root.title;
  if (triggerId !== rootId && (root?.stub || rootBare) && all.some((s) => s.deleted) && !all.some((s) => !s.stub && !s.deleted && s.id !== rootId)) {
    // Ghost root: its only child is gone and the parent never materialized.
    for (const f of ["members.json", "swarm.json"]) {
      try { unlinkSync(join(dir, f)); } catch { /* already gone */ }
    }
    return;
  }
  mkdirSync(dir, { recursive: true });
  const head = boardHead(dir);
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
      last_read_seq: head,
      last_nudged_seq: 0,
      last_park_blocked_seq: 0,
      killed,
      model: s.model || "",
    };
  }
  // Canonical bytes (must match scripts/opencode_swarm_sync.py exactly) and
  // change-only writes: the poller writes the same file, so identical logical
  // state must produce identical bytes or the two writers flip-flop forever.
  const payload = JSON.stringify({ title: root?.title || "OpenCode session", members }, null, 1) + "\n";
  const target = join(dir, "members.json");
  let current = null;
  try { current = readFileSync(target, "utf8"); } catch { /* not written yet */ }
  if (current !== payload) {
    const tmp = join(dir, `.members.${process.pid}.${Date.now()}.tmp`);
    writeFileSync(tmp, payload);
    renameSync(tmp, target);
  }
  const meta = join(dir, "swarm.json");
  if (!existsSync(meta)) {
    writeFileSync(meta, JSON.stringify({ version: 1, backend: "opencode", swarm_id: rootId, created_at: new Date().toISOString() }));
  }
}

export function recordEvent(event) {
  const type = typeof event?.type === "string" ? event.type : "";
  if (!type.startsWith("session.")) return null;
  const p = propsOf(event);
  const info = p?.info ?? p?.session ?? (p && typeof p === "object" && (p.agent || p.parentID || p.parentId || p.title) ? p : null);
  const id = info?.id ?? p?.sessionID ?? p?.session?.id;
  if (!id) return null;
  const rec = sessions.get(id) || { id, updated: 0 };
  if (info && typeof info === "object") {
    // Only substantive info materializes a stub; an id-only shell must stay a
    // stub so the ghost-cleanup in writeRoot still recognizes it.
    if (info.agent || info.model || info.title || info.parentID || info.parentId) rec.stub = false;
    const parentID = info.parentID ?? info.parentId;
    if (typeof parentID === "string" && parentID) rec.parentID = parentID;
    if (typeof info.title === "string") rec.title = info.title;
    if (typeof info.agent === "string") rec.agent = info.agent;
    if (typeof info.model === "string") {
      rec.model = info.model;
    } else if (info.model && typeof info.model === "object") {
      rec.model = (`${info.model.providerID || info.model.providerId || ""}/${info.model.id || info.model.modelID || info.model.modelId || ""}${info.model.variant ? "#" + info.model.variant : ""}`).replace(/^\/+|\/+$/g, "");
    }
    if (info.time && info.time.archived) rec.archived = true;
    if (info.time && typeof info.time.busy === "number") {
      // Seed busy from the session clock (same rule as the poller) so a
      // (re)loaded bridge does not overwrite a working session as WAITING.
      rec.busy = info.time.busy > (info.time.idle || 0);
    }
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
  if (rootId) writeRoot(rootId, id);
  if (rec.parentID && rootId && rec.id !== rootId) {
    // This rec was first seen bare and wrote itself as its own root; now that
    // its real parent is known, drop that ghost file. rec is provably not a
    // root (rootId is an ancestor), and any children regroup under rootId via
    // writeRoot above, so no children guard is needed.
    const ownDir = join(swarmRoot(), "brain", rec.id, ".system_generated", "swarm");
    for (const f of ["members.json", "swarm.json"]) {
      try { unlinkSync(join(ownDir, f)); } catch { /* already gone */ }
    }
  }
  return { sessionID: id, rootID: rootId, known: !needsInfo(id) };
}

export function resetForTests() {
  sessions.clear();
}
