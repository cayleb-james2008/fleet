---
name: fleet
description: Coordinate multi-agent swarms across Antigravity, OpenCode, Claude Code, and Hermes with the Fleet v2.0.0 sidecar UI, SOTA Radar baseline, Harness² recall/reflect memory, isolated git worktrees, and cold verifier gates. Trigger on `/fleet`, swarm orchestration, harness sync, worktree coordination, or Swarm Command Center inspection.
---

# Fleet v2.0.0 Multi-Agent Command Skill

Use Fleet to plan, execute, verify, and continuously improve multi-agent swarms across Antigravity, OpenCode, Claude Code, and Hermes from a single shared command center (`~/.local/bin/fleet-ui` or the Antigravity sidecar).

## Full Session Loop

Every non-trivial Fleet run follows five disciplined phases:

1. **SOTA Radar Baseline**: Check `GET /api/harness` (or run `harness-radar` / open the **Harness** tab) to align architecture choices with current Planner -> Builder -> Cold Evaluator best practices, context hygiene, and active OSS baselines.
2. **Harness² Recall**: Query `POST /api/harness/recall` (or `h2.py recall "<query>" --top 6`) before editing shared subsystems so prior cross-domain lessons and failure preventions are surfaced on the swarm board (`Harness²: Recall ...`).
3. **Ranked Swarm Execution**:
   - **Commander** (`coordinator`): Owns `plan.json` workstreams, checkpoints, and triage — delegates rather than duplicating worker code edits.
   - **Knights** (builders/implementers): Work in isolated git worktrees (`share` or `branch`) with clear file boundaries.
   - **Scouts** (monitors/researchers): Inspect docs, logs, or external baselines read-only (`inherit`).
   - **Tacticians** (harness/planner/RSI): Maintain contracts, SOTA baselines, and Harness² promotion proposals.
   - **Sentinels** (cold verifiers/auditors/reviewers): Independently run tests, UI checks, and merge-tree collision checks against live artifacts.
4. **Harness² Reflect & Promote**: On swarm wrap-up, capture verified lessons in `library/<domain>/EXPERIENCE.md` and queue cross-cutting improvements in `PROPOSALS.md`, posting concise `Harness²:` trace summaries on the board.
5. **Cross-Harness Sync**: Run `POST /api/harness/sync` (or `./install.sh --all-harnesses`) so updated skills and rules stay linked cleanly across Antigravity, OpenCode, Claude Code, and Hermes.

## Launching & Inspecting the UI

- **In Antigravity**: Toggle the `Fleet` side pane button, or call `window.sidecar.ui.toggleAuxPane` with `tabType: "customSidecar"`.
- **Standalone / OpenCode / Claude Code / Hermes**: Start the command center in your browser via `~/.local/bin/fleet-ui` (loopback-only with `Host` and `Origin` guards).

## Operator Views

- **Overview (`1`)**: Urgent triage inbox, `Now doing` live worker strip, execution & Harness baseline status bar, clickable workstream ownership cards, Command Garrison (`Commander` + squad strip), `plan.json` CAS editor, checkpoints, and captures.
- **Board (`2`)**: Real-time `@mention` log with rank avatars, `#seq` threads, `[done]`/`[verified]`/`[blocked]` tags, filters, pins, and quick composer.
- **Ranks (`3`)**: Unit roster grouped by hierarchy (`Commander -> Sentinels -> Knights -> Scouts -> Tacticians`) with context pressure meters, token/USD telemetry, model switcher (`409` working guard), spawn/kill drawers, and forensic trace drawer.
- **Graph (`4`)**: Vertical Command Hierarchy (`BastionGate` apex -> workstreams -> Sentinel gate) and interactive `@Mention flow` replay scrubber.
- **Harness (`5`)**: Cross-Harness Sync cards + **Sync All**, SOTA Architecture Pillars & Radar feeds + **Refresh Radar**, and interactive **Harness² Recall** with one-click **Post to Swarm Board**.
- **Git (`6`)**: Live git worktree status, cross-worktree file collision warnings, dry-run merge checks, rebase/merge controls, and inline unified diffs.

## Non-Negotiables

- Always validate file/frame paths, reject control characters, and enforce loopback `Host`/`Origin` verification on state-changing routes.
- Use array-arg `execFile` / `spawn` (never shell-interpolated strings) when invoking git or harness CLIs.
- Never leak local paths containing real usernames, API keys, `.env*` secrets, or credentials to logs or screenshots.
- Keep builder and cold verifier roles separated: authors fix, Sentinels verify.
