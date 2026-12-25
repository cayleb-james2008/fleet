---
name: fleet
description: Unified portable agent harness and multi-agent swarm command center for Antigravity, Claude Code, Codex, and OpenCode. Use `/fleet` to check and repair harness sync across apps, `/fleet <goal>` to run work through the Fleet harness method and sidecar UI, or for swarm orchestration, worktrees, memory, and cold verification gates.
---

# Fleet

One rulebook, one skills folder, one memory and one way of working for every agent app on this machine.

## No goal: check, repair, save

1. Run `fleet status` and show its output as it is. If anything is `MISSING`, run `fleet setup`, then `fleet status` again, and say what changed.
2. Run `fleet efficiency`: where time and usage went, what was lost, biggest first. When the biggest loss comes from the harness, fix its cause in Fleet and measure again; when it comes from how a session worked, say so in one line.

If `fleet` is not on `PATH`, run `harness.py status` (or `setup`) from the plugin folder, two levels above this skill after `readlink -f` on its folder. `setup` is backed up and reversible. Never restart apps yourself: say which ones need it (Claude Desktop and OpenCode always do).

## A goal: the loop

1. **Clarify once.** Ask only what changes what gets built, else run straight to done.
2. **Recall and design.** Standing decisions, `fleet lessons`, `memory_recall` (`harness_context` in Claude Desktop). Deep modules behind few, high test seams (`codebase-design`); see the key check fail first.
3. **Open the watch pane** for this session. OpenCode: check `http://127.0.0.1:18430/api/health` (start `fleet ui` if down), then open `http://127.0.0.1:18430/?conversationId=<root-id>` with `$OPENCODE_SESSION_ID`. Antigravity: `[Fleet](sidecar://fleet/fleet_pane/)`, and pass `parent_conversation_id` when running OpenCode agents so the pane tracks this session. No browser: say so once and go on.
4. **Hand out slices** that do not overlap, each in its own worktree when it writes code. A brief quotes the ask, names the files it owns and the command that proves it, and carries the facts the worker would otherwise read again.
5. **One review of the finished thing.** Full tests once, then one cold `verifier` (`code-review`: Standards + Spec) that you, the lead, start after the final edit; more only for a one-way or wide-blast change. Workers prove their slice with the brief's command and start no reviewers.
6. **Compound.** Report what you saw and what waits on the owner. Prefer a mechanical check to a new rule, and delete lines that change nothing. Friction goes to the vault inbox or `fleet lessons`.

When the owner says "wrap up", merge what is proven, name what is not, and stop. When a request repeats, use the matching snippet in [references/snippets.md](references/snippets.md).

## Squads

Never ceremony for a one-file fix. Flat parallel work, never nested: one task per thread.

| Job | Who | Model |
|---|---|---|
| Commands, tests, screenshots, playing a build, web research, logs, docs | `runner` | smallest (Haiku) |
| Finding and reading | `explore` | smallest (Haiku) |
| Building from a clear plan | `general`, one worktree per writer | middle (Sonnet) |
| Plan, design, hard bugs, the final review | you, `architect`, `verifier` | the session's own |

OpenCode sets these models by itself: name the agent, not the model. A session that does not run on Claude keeps every helper on its own model.

| Host | Start helpers with | Pane and memory |
|---|---|---|
| **OpenCode** | `subagent({ agent })`, worktrees in `~/Work/scratch/` | Fleet plugin + `fleet` MCP |
| **Antigravity** | `invoke_subagent`, `run_workflow`, `/swarm`, or OpenCode agents (`opencode_agent_run` MCP, `fleet opencode-agent run --agent <name>`) | sidecar, `SessionStart` + `Stop` hooks |
| **Claude Code / Desktop (Code)** | `Agent` tool (`isolation: "worktree"`, `model` by job) | Fleet plugin hooks + `fleet` MCP |
| **Claude Desktop (Chat / Cowork)** | a plan, a review or a handoff to Code | `fleet` MCP (`harness_context`, `lessons_*`, `memory_*`) |
| **Freebuff Desktop** | its own sub-agent tools; isolate with branches | shared skills, `AGENTS.md`, `fleet` MCP; no hooks |

## Changing the harness

- **Measured:** `fleet efficiency` before and after on real sessions; `fleet ratchet` keeps an edit to rules or skills only when golden tasks score no worse inside the byte budget; `fleet audit --skills` checks size, triggers and prose.
- **Everything has a price:** text and tools a new part adds to every session show up in `fleet efficiency --start`. A part that costs more than it saves goes.
- **A skill or pack the owner sends** goes in with `fleet skills --add REPO`, never by editing `skills.json` by hand; it says what it costs. A tool they send: install it on its own, try it, write what worked in a short SKILL.md and add that folder the same way.
- **Reusable checks:** a script worth keeping becomes a tested tool (`tool-forge`); the skill note names a fitting one by itself, so there is no need to search first.
- **Nothing runs by itself:** `fleet evolve run` and `fleet guard run` only when the owner asks. A session's work ends with the session: never add a timer, cron job or automation. owner(2026-12-22): "remove any scheduled/automated tasks, i dont always have usage available"
- **Safety:** validate file and frame paths, check loopback `Host`/`Origin` on routes that change state, call programs with argument lists, never leak names, keys or secrets.