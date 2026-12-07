---
name: fleet
description: Unified portable agent harness and multi-agent swarm command center for Antigravity, Claude Code, Codex, and OpenCode. Use `/fleet` to check and repair harness sync across apps, `/fleet <goal>` to run work through the Fleet harness method and sidecar UI, or for swarm orchestration, worktrees, memory, and cold verification gates.
---

# Fleet

Fleet combines the portable agent harness (always-on core rules, nine skills, planner and verifier agents, Hindsight memory, capability library, and 3-day self-improvement) with the Antigravity swarm command center (`fleet-ui` / Fleet sidecar pane).

## No goal: check and repair

Run `fleet status` and show its output as it is. If anything is `MISSING`, run `fleet setup`, then `fleet status` again, and say what changed.

If `fleet` is not on `PATH`, run `python3 harness.py status` (or `setup`) from the plugin folder, which is two levels above this skill after `readlink -f` on its folder.

`setup` is backed up and reversible and only touches Fleet's own files and app registrations. It never restarts an app, so tell the user which apps need a restart to pick up a change (Claude Desktop and OpenCode always do).

## A goal: run it the Fleet way

Follow the Core rules. Ask only the questions that change the result, once, up front. Then run to done without check-ins, loading `build-and-verify` for substantive work and any other skill the Core rules map the work to. Stop only for Hard lines. End with what was observed and what was not checked.

## Multi-agent swarms & sidecar UI

When executing multi-agent swarms:

1. **Recall & Baseline**: Query `memory_recall` (or `GET /api/harness` / `harness.py research check`) before editing shared subsystems so prior lessons and upstream changes surface early.
2. **Clear Rank Ownership**:
   - **Commander** (`coordinator`): Owns `plan.json` workstreams, checkpoints, and triage — delegates rather than duplicating worker edits.
   - **Knights** (builders/implementers): Work in isolated git worktrees (`share` or `branch`) with distinct file boundaries.
   - **Scouts** (monitors/researchers): Inspect docs, logs, or baselines read-only (`inherit`).
   - **Sentinels** (cold verifiers/auditors): Independently run tests, UI checks, and merge-tree collision checks against live artifacts.
3. **Sidecar & Standalone UI**:
   - **In Antigravity**: Toggle the `Fleet` side pane (`sidecar://fleet/fleet_pane/`).
   - **Standalone**: Run `fleet ui` (or `~/.local/bin/fleet-ui`) to open the loopback command center.
   - Tabs: **Progress** (inline replies, task progress, verification & alignment strip, live workers, visual progress timeline + lightbox), **Team** (squad roster, quick notes, handoff digest, updates feed, collapsible communication map), and **Harness** (cross-app sync, Swarm upstream parity check, research baseline, lessons learned, workspace readiness).
4. **Lessons**: Every worker brief carries the ask word for word and the lines of `fleet lessons` that apply. When the run ends, the Commander reviews it once (Reflect in `memory-and-improvement`): meant, happened, why the gap, what changes.
5. **Swarm Upstream Parity**: Run `fleet swarm-diff` to detect when Antigravity updates its built-in Swarm sidecar (`swarm_board`) so Fleet stays aligned.

## Non-Negotiables

- Always validate file/frame paths, reject control characters, and enforce loopback `Host`/`Origin` verification on state-changing routes.
- Use array-arg `execFile` / `spawn` (never shell-interpolated strings) when invoking git or harness CLIs.
- Never leak local paths containing real usernames, API keys, `.env*` secrets, or credentials to logs or screenshots.
- Keep builder and cold verifier roles separated: authors fix, Sentinels verify.
