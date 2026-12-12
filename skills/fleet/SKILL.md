---
name: fleet
description: Unified portable agent harness and multi-agent swarm command center for Antigravity, Claude Code, Codex, and OpenCode. Use `/fleet` to check and repair harness sync across apps, `/fleet <goal>` to run work through the Fleet harness method and sidecar UI, or for swarm orchestration, worktrees, memory, and cold verification gates.
---

# Fleet

Fleet combines one shared rulebook, nine workflow skills, lifecycle hooks (`SessionStart` context + opt-in `Stop` contract gate), Hindsight memory, capability library, 3-day self-improvement, and dynamic per-task swarms across **Antigravity**, **Claude Desktop**, **Codex**, and **OpenCode**.

## No goal: check and repair

Run `fleet status` and show its output as it is. If anything is `MISSING`, run `fleet setup`, then `fleet status` again, and say what changed.

If `fleet` is not on `PATH`, run `python3 harness.py status` (or `setup`) from the plugin folder, which is two levels above this skill after `readlink -f` on its folder.

`setup` is backed up and reversible and only touches Fleet's own files and app registrations. It never restarts an app, so tell the user which apps need a restart to pick up a change (Claude Desktop and OpenCode always do).

## A goal: plain goal -> review, test, own

Follow the Core rules so the user hands off a plain goal and reviews, tests, and owns the finished result:

1. **Clarify once, only if needed**: Ask only questions that change what gets built, once up front. Otherwise run to done without check-ins.
2. **Recall & define done**: Check standing decisions, `fleet lessons`, and `memory_recall` (or `harness_context` in Claude Desktop). Write an observable done-bar and failing check first.
3. **Open the watch pane first**: Before dispatching workers or starting substantive work, open the Fleet pane focused on THIS session so the owner can watch live. OpenCode: ensure the standalone UI is healthy (`http://127.0.0.1:18430/api/health`; start `fleet ui` in the background if down), take the root session id from `$OPENCODE_SESSION_ID` (or the session-current API), and open `http://127.0.0.1:18430/?conversationId=<root-id>` as a focused browser tab beside the chat. Verify it resolved to this session (not the latest swarm/picker default) before proceeding. Antigravity: open the `Fleet` side pane for this conversation. If the browser is unavailable, say so once and continue; keep the pane tab open for the duration of the work.
4. **Size the squad dynamically**: Match the team to the task (see below). Keep edits in isolated worktrees when multiple builders run in parallel.
5. **Verify on the real path**: Run tests, UI checks, and a fresh-context **Sentinel** (`verifier`) check after the last edit.
6. **Hand over & reflect**: Report what works, exact observed checks, and any go-aheads needed (never push, deploy, or spend without a yes). Record durable lessons via `fleet lessons` or `lessons_record` and Hindsight.

**Reusable prompts:** when a request repeats, read [references/snippets.md](references/snippets.md) and use the matching snippet; compress verbose output with the concise rewrite.

## Dynamic per-task agent swarms

Size the swarm to the job, never ceremony for a 1-file fix. Keep it flat: one task per thread, a short pinned set of active threads. Prefer flat parallel agents to nested sub-agent trees; use a sub-agent for review or a slice that needs its own context. From David Ondrej's 3,000-hour workflow, not a rule for every task.

| Task shape | Squad shape | Isolation |
|---|---|---|
| Lookup or 1-file edit | Single agent directly | Inherit workspace |
| Multi-file feature or fix | Builder + cold `verifier` | Local branch or single worktree |
| Parallel modules / high-stakes change | **Commander** (`coordinator`) + **Scouts** (read-only) + **Architect** + **Knights** (1 worktree per writer) + **Sentinels** (cold `verifier`) | Isolated `worktree` / `share` / `branch` per writer |

Use each host's native delegation with the same Fleet roles (`architect`, `verifier`) and worker briefs:

| Host | Native orchestration & isolation | Context & memory channel |
|---|---|---|
| **Antigravity** | `invoke_subagent`, `run_workflow`, or `/swarm` + Fleet sidecar (`sidecar://fleet/fleet_pane/` or `fleet ui`) | `SessionStart` + `Stop` plugin hooks, Hindsight / `fleet` MCP |
| **Claude Desktop (Code) / Claude Code** | `Agent` tool (`isolation: "worktree"`) + Fleet `architect` / `verifier` agents | Fleet plugin `SessionStart` + `Stop` hooks + `fleet` MCP |
| **Claude Desktop (Chat / Cowork)** | Structured plan, draft review, or handoff to Code/Antigravity | `fleet` MCP (`harness_context`, `lessons_list`, `lessons_record`, `memory_*`, `library_*`) |
| **OpenCode** | `subagent({ agent })` with synced `architect` / `verifier` + `~/Work/scratch/` git worktrees | Fleet OpenCode plugin (`plugins/fleet.ts`) + `fleet` MCP |

Every worker brief must quote the user's ask word for word, name owned files/worktree, list applicable `fleet lessons`, and require real command/render proof before `[done]`.

## Inlined self-improvement

- **Session start**: `decisions_hook.py` (and `harness_context` MCP) loads the vault's global decisions, the project notes matching the session folder and their lessons, under 6 KB.
- **During & after work**: `fleet lessons add "..."` / `again N` / `lessons_record` ranks lessons by repeat count. At `2x`, lessons auto-write sanitized notes for `evolve.py`; at `3x`, `fleet lessons promote N "file: exact check"` proposes deterministic code enforcement.
- **Measured changes**: `fleet ratchet` keeps a harness change only when the golden tasks score better.
- **Autonomous frontier loop**: `harness-evolve.timer` runs `fleet evolve` every 3 days on free models (web scout -> offline editor -> code gate -> tests -> golden tasks for kernel edits -> two reviewer models -> lands and syncs every app). Inspect `fleet evolve status`; undo `fleet evolve rollback`.
- **Daily guard**: `fleet-guard.timer` runs `fleet guard`: live OpenCode and Antigravity sessions, Claude link/hook/MCP checks, `fleet setup` on drift, `fleet ratchet scout` intake. See `fleet guard status`.

## Sidecar UI & Upstream Parity

- **In Antigravity**: Toggle the `Fleet` side pane (`sidecar://fleet/fleet_pane/`).
- **In OpenCode**: Open the standalone UI as a browser tab beside the chat, focused on this session: `http://127.0.0.1:18430/?conversationId=<root-session-id>` (root id from `$OPENCODE_SESSION_ID`). Do this before starting work, not after.
- **Standalone**: Run `fleet ui` (or `~/.local/bin/fleet-ui`) to open the loopback command center.
- **Tabs**: **Progress** (inline replies, goal progress, verification & alignment strip, live workers, screenshot timeline + lightbox), **Team** (squad roster, quick notes, handoff digest, updates feed, collapsible communication map), and **Harness** (cross-app sync, Swarm upstream parity check, research baseline, lessons learned, workspace readiness).
- **Swarm Upstream Parity**: Run `fleet swarm-diff` to detect when Antigravity updates its built-in Swarm sidecar (`swarm_board`) so Fleet stays aligned.

## Non-Negotiables

- Always validate file/frame paths, reject control characters, and enforce loopback `Host`/`Origin` verification on state-changing routes.
- Use array-arg `execFile` / `spawn` (never shell-interpolated strings) when invoking git or harness CLIs.
- Never leak local paths containing real usernames, API keys, `.env*` secrets, or credentials to logs or screenshots.
- Keep builder and cold verifier roles separated: authors fix, Sentinels verify.
