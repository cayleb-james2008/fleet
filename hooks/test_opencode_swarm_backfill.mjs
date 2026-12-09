// Backfill/stub cases for the OpenCode swarm bridge: events arrive out of order
// after a plugin (re)load, and V2 events use `data` not `properties`.
import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const root = mkdtempSync(join(tmpdir(), 'fleet-oc-swarm-bf-'));
process.env.FLEET_OPENCODE_SWARM_ROOT = root;
const { recordEvent, resetForTests, needsInfo } = await import('./opencode-swarm.mjs');
resetForTests();
const membersOf = (id) => join(root, 'brain', id, '.system_generated', 'swarm', 'members.json');

// A: child created event arrives before its parent is ever seen (plugin reload race).
// The child must group under the parent root with a stub coordinator, not float alone.
recordEvent({ type: 'session.created', data: { sessionID: 'kidA', info: { id: 'kidA', parentID: 'rootA', agent: 'explore', model: { providerID: 'p', id: 'm' } } } });
assert.ok(existsSync(membersOf('rootA')), 'A: child grouped under unseen parent root');
let doc = JSON.parse(readFileSync(membersOf('rootA'), 'utf8'));
assert.equal(doc.members.coordinator?.role, 'coordinator', 'A: stub coordinator present');
assert.equal(doc.members.coordinator?.conversation_id, 'rootA', 'A: stub coordinator is the parent');
assert.equal(doc.members.explore?.role, 'worker', 'A: child is a worker under the parent');

// A2: when the parent later arrives, the stub upgrades in place.
recordEvent({ type: 'session.created', data: { sessionID: 'rootA', info: { id: 'rootA', title: 'Real root', agent: 'mahoraga', model: { providerID: 'p', id: 'm2' } } } });
doc = JSON.parse(readFileSync(membersOf('rootA'), 'utf8'));
assert.equal(doc.title, 'Real root', 'A2: title upgraded from stub');
assert.equal(doc.members.mahoraga?.role, 'coordinator', 'A2: coordinator renamed to its agent');
assert.equal(doc.members.explore?.role, 'worker', 'A2: child still grouped');

// B: a bare status event (no info) must ask the plugin to backfill via session.get.
recordEvent({ type: 'session.status', data: { sessionID: 'bare1', status: { type: 'busy' } } });
assert.equal(needsInfo('bare1'), true, 'B: bare rec needs info backfill');
assert.equal(needsInfo('kidA'), false, 'B: rec with info does not');
recordEvent({ type: 'session.created', data: { sessionID: 'bare1', info: { id: 'bare1', agent: 'general' } } });
assert.equal(needsInfo('bare1'), true, 'B: agent-only rec still misses model -> needs info');
recordEvent({ type: 'session.created', data: { sessionID: 'bare1', info: { id: 'bare1', agent: 'general', model: 'p/m' } } });
assert.equal(needsInfo('bare1'), false, 'B: full rec no longer needs info');

// C: V2 `data`-shaped session.created carries parentId variant and string model.
recordEvent({ type: 'session.created', data: { sessionID: 'kidC', info: { id: 'kidC', parentId: 'rootC', agent: 'verifier', model: 'p/m' } } });
assert.ok(existsSync(membersOf('rootC')), 'C: parentId variant grouped');
doc = JSON.parse(readFileSync(membersOf('rootC'), 'utf8'));
assert.equal(doc.members.verifier?.model, 'p/m', 'C: string model kept');

// D: deleting the only child of a never-seen parent leaves no ghost swarm file.
recordEvent({ type: 'session.deleted', data: { sessionID: 'kidC', info: { id: 'kidC', parentId: 'rootC' } } });
assert.equal(existsSync(membersOf('rootC')), false, 'D: ghost stub swarm cleaned up');

// E: bare child first seen via status, parent learned later -> no ghost self-root file.
recordEvent({ type: 'session.status', data: { sessionID: 'kidE', status: { type: 'busy' } } });
assert.ok(existsSync(membersOf('kidE')), 'E: bare child initially writes own root');
recordEvent({ type: 'session.created', data: { sessionID: 'kidE', info: { id: 'kidE', parentID: 'rootE', agent: 'explore', model: 'p/m' } } });
assert.equal(existsSync(membersOf('kidE')), false, 'E: ghost self-root cleaned once parent known');
assert.ok(existsSync(membersOf('rootE')), 'E: grouped under real root');
doc = JSON.parse(readFileSync(membersOf('rootE'), 'utf8'));
assert.equal(doc.members.explore?.role, 'worker', 'E: child is worker under rootE');

// F: parentID alone is not enough info (agent/model optional in SDK) -> still needs backfill.
recordEvent({ type: 'session.created', data: { sessionID: 'kidF', info: { id: 'kidF', parentID: 'rootF' } } });
assert.equal(needsInfo('kidF'), true, 'F: parent-only rec still needs info');

// G: id-only parent info must not clear the stub; deleting only child cleans ghost.
recordEvent({ type: 'session.created', data: { sessionID: 'kidG', info: { id: 'kidG', parentID: 'rootG', agent: 'general', model: 'p/m' } } });
recordEvent({ type: 'session.created', data: { sessionID: 'rootG', info: { id: 'rootG' } } });
recordEvent({ type: 'session.deleted', data: { sessionID: 'kidG', info: { id: 'kidG', parentID: 'rootG' } } });
assert.equal(existsSync(membersOf('rootG')), false, 'G: ghost cleaned after only child deleted');

// H: live bare root suppressed on child-delete must reappear on its own next event.
recordEvent({ type: 'session.created', data: { sessionID: 'rootH', info: { id: 'rootH' } } });
recordEvent({ type: 'session.created', data: { sessionID: 'kidH', info: { id: 'kidH', parentID: 'rootH', agent: 'general', model: 'p/m' } } });
recordEvent({ type: 'session.deleted', data: { sessionID: 'kidH', info: { id: 'kidH', parentID: 'rootH' } } });
assert.equal(existsSync(membersOf('rootH')), false, 'H: suppressed right after only child deleted');
recordEvent({ type: 'session.status', data: { sessionID: 'rootH', status: { type: 'busy' } } });
assert.equal(existsSync(membersOf('rootH')), true, 'H: root own event restores its file');

// I: bare-first session gains a child before its parent is learned -> no ghost self-root.
recordEvent({ type: 'session.status', data: { sessionID: 'xI', status: { type: 'busy' } } });
recordEvent({ type: 'session.created', data: { sessionID: 'yI', info: { id: 'yI', parentID: 'xI', agent: 'explore', model: 'p/m' } } });
recordEvent({ type: 'session.created', data: { sessionID: 'xI', info: { id: 'xI', parentID: 'rI', agent: 'general', model: 'p/m' } } });
assert.equal(existsSync(membersOf('xI')), false, 'I: ghost self-root gone despite having a child');
assert.ok(existsSync(membersOf('rI')), 'I: real root file exists');
doc = JSON.parse(readFileSync(membersOf('rI'), 'utf8'));
assert.equal(doc.members.explore?.role, 'worker', 'I: grandchild grouped under real root');
assert.equal(doc.members.general?.role, 'worker', 'I: intermediate session is worker under real root');

rmSync(root, { recursive: true, force: true });
console.log('opencode swarm bridge backfill: PASS');
