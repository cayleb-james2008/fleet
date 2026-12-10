import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const root = mkdtempSync(join(tmpdir(), 'fleet-oc-swarm-'));
process.env.FLEET_OPENCODE_SWARM_ROOT = root;
const { recordEvent, resetForTests } = await import('./opencode-swarm.mjs');
resetForTests();

const ev = (type, properties) => ({ type, properties });
const model = { providerID: 'opencode', id: 'hy4-flash-free' };

recordEvent(ev('session.created', { sessionID: 'root1', info: { id: 'root1', title: 'Bridge test', agent: 'mahoraga', model, time: { created: 1, updated: 1 } } }));
recordEvent(ev('session.created', { sessionID: 'kid1', info: { id: 'kid1', parentID: 'root1', title: 'child', agent: 'general', model } }));
recordEvent(ev('session.status', { sessionID: 'kid1', status: { type: 'busy' } }));

const membersPath = join(root, 'brain', 'root1', '.system_generated', 'swarm', 'members.json');
assert.ok(existsSync(membersPath), 'members.json written');
let doc = JSON.parse(readFileSync(membersPath, 'utf8'));
assert.equal(doc.title, 'Bridge test');
assert.equal(doc.members.mahoraga.role, 'coordinator');
assert.equal(doc.members.general.role, 'worker');
assert.equal(doc.members.general.wake_mode, 'working');
assert.equal(doc.members.general.phase, 'RUNNING');

const { listSwarms } = await import('../sidecars/fleet_pane/swarm_store.mjs');
const list = listSwarms([root]);
assert.equal(list.length, 1, 'pane sees one swarm');
assert.equal(list[0].title, 'Bridge test');
assert.ok(list[0].activeCount >= 1, 'active member counted');

recordEvent(ev('session.idle', { sessionID: 'kid1' }));
doc = JSON.parse(readFileSync(membersPath, 'utf8'));
assert.equal(doc.members.general.wake_mode, 'mentions');
assert.equal(doc.members.general.phase, 'WAITING');

recordEvent(ev('session.deleted', { sessionID: 'kid1', info: { id: 'kid1', parentID: 'root1' } }));
doc = JSON.parse(readFileSync(membersPath, 'utf8'));
assert.equal(doc.members.general, undefined);
assert.equal(Object.keys(doc.members).length, 1);

// Two fleets in parallel: separate roots, separate records, no bleed.
recordEvent(ev('session.created', { sessionID: 'root2', info: { id: 'root2', title: 'Second fleet', agent: 'mahoraga', model } }));
recordEvent(ev('session.created', { sessionID: 'kid2', info: { id: 'kid2', parentID: 'root2', agent: 'explore', model } }));
recordEvent(ev('session.status', { sessionID: 'kid2', status: { type: 'busy' } }));
await new Promise((r) => setTimeout(r, 2100)); // cross the store's 2 s directory-scan TTL
const list2 = listSwarms([root]);
assert.equal(list2.length, 2, 'both fleets listed');
assert.deepEqual(list2.map((s) => s.title).sort(), ['Bridge test', 'Second fleet']);
const doc2 = JSON.parse(readFileSync(join(root, 'brain', 'root2', '.system_generated', 'swarm', 'members.json'), 'utf8'));
assert.equal(doc2.members.explore.role, 'worker');
assert.equal(doc2.members.explore.wake_mode, 'working');
assert.equal(doc.members.explore, undefined, 'root1 has no root2 members');

// Canonical bytes + change-only writes: repeating the same logical state must
// not rewrite the file (the python poller writes identical bytes; a rewrite
// here would flip-flop mtimes and churn the pane fingerprint).
recordEvent(ev('session.created', { sessionID: 'root3', info: { id: 'root3', title: 'Canon', agent: 'mahoraga', model, time: { created: 1, updated: 1, busy: 10 } } }));
const canonPath = join(root, 'brain', 'root3', '.system_generated', 'swarm', 'members.json');
const canon1 = readFileSync(canonPath, 'utf8');
assert.ok(canon1.endsWith('\n'), 'canonical payload ends with newline');
assert.equal(JSON.parse(canon1).members.mahoraga.wake_mode, 'working', 'busy seeded from session clock');
const mtime1 = statSync(canonPath).mtimeMs;
await new Promise((r) => setTimeout(r, 30));
recordEvent(ev('session.created', { sessionID: 'root3', info: { id: 'root3', title: 'Canon', agent: 'mahoraga', model, time: { created: 1, updated: 1, busy: 10 } } }));
assert.equal(statSync(canonPath).mtimeMs, mtime1, 'identical state is not rewritten');

// modelID-shaped models (no id field) must format like the python poller.
recordEvent(ev('session.created', { sessionID: 'root4', info: { id: 'root4', title: 'ModelID', agent: 'mahoraga', model: { providerID: 'prov', modelID: 'model-x', variant: 'max' }, time: { busy: 10, idle: 20 } } }));
const doc4 = JSON.parse(readFileSync(join(root, 'brain', 'root4', '.system_generated', 'swarm', 'members.json'), 'utf8'));
assert.equal(doc4.members.mahoraga.model, 'prov/model-x#max', 'modelID branch formats');
assert.equal(doc4.members.mahoraga.wake_mode, 'mentions', 'idle>busy seeds waiting');

rmSync(root, { recursive: true, force: true });
console.log('opencode swarm bridge: PASS');
