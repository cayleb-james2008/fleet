---
name: fleet
description: Unified portable agent harness and multi-agent swarm command center for Antigravity, Claude Code, Codex, and OpenCode. Use `/fleet` to check and repair harness sync across apps, `/fleet <goal>` to run work through the Fleet harness method and sidecar UI, or for swarm orchestration, worktrees, memory, and cold verification gates.
---

# Fleet

Fleet combines one shared rulebook, workflow skills, lifecycle hooks (`SessionStart` context + opt-in `Stop` contract gate), Hindsight memory, a **Universal Tool & Verifier Forge** (`fleet forge`), closed-loop feedback routing (`fleet feedback`), capability library, self-improvement on request, and dynamic per-task swarms across **Antigravity**, **Claude Desktop**, **Codex**, and **OpenCode**.

## No goal: check and repair

Run `fleet status` and show its output as it is. If anything is `MISSING`, run `fleet setup`, then `fleet status` again, and say what changed. Run `fleet audit --skills` to check skill byte caps, trigger collisions, and prose anti-slop.

If `fleet` is not on `PATH`, run `python3 harness.py status` (or `setup`) from the plugin folder, two levels above this skill after `readlink -f` on its folder. `setup` is backed up and reversible; never restart apps automatically—tell the user which apps need a restart (Claude Desktop and OpenCode always do).

## Workshop vs. Factory modes

1. **Discovery / Workshop (default for new or ambiguous problems):** Explore interactively on real data, define the observable bar, build the smallest complete solution, and run `fleet forge search` before writing throwaway scripts. When a helper script or check proves useful twice, promote it into a deterministic forged tool or verifier (`tool-forge`).
2. **Factory (proven, well-specified changes):** When clear acceptance criteria and deterministic verifiers (`verifier-contract`, `verifier-visual-bar`, `verifier-ast-lint`) already exist, delegate isolated parallel slices to workers in separate worktrees and gate completion on cold `verifier` proof + `Stop` contract receipts.

## A goal: Smart-Zone Loop (Workshop -> Spec -> Task Graph -> Review -> Retro)

1. **Clarify & sharpen once**: Ask only what changes what gets built (`grill-with-docs` / `fleet ideate challenge` if ambiguous); else run straight to done.
2. **Recall & design seams**: Check standing decisions, `fleet lessons`, `fleet forge search`, and `memory_recall` (`harness_context` in Claude Desktop). Design deep modules behind the fewest highest test seams (`codebase-design`, `improve-codebase-architecture`) and write a failing check first.
3. **Open watch pane first**: Open Fleet pane for THIS session. OpenCode: check `http://127.0.0.1:18430/api/health` (start `fleet ui` if down), read `$OPENCODE_SESSION_ID`, open `http://127.0.0.1:18430/?conversationId=<root-id>`. Antigravity: surface `[Fleet](sidecar://fleet/fleet_pane/)` when starting a task or dispatching subagents, and pass `--parent-conversation` / `parent_conversation_id` (or rely on auto-detection) when running `opencode-agent` so the sidebar tracks this session automatically. Keep open; if browser unavailable, note once and continue.
4. **Smart-zone task graph**: Dispatch vertical slices (`implement-spec`) to isolated worktrees via sparse context pointers (spec, ticket, commit SHA—no duplicate prose).
5. **Dual-Axis Review & Merge Danger**: Run tests, `fleet forge run`, and cold **Sentinel** (`code-review`: Standards + Spec) scaled to Merge Danger (`1-way`/`2-way` x blast radius) after final edit.
6. **Anti-Bloat Retro & compound**: Report observed results and ask-first items. Run `retro` + `fleet signals retro`: mechanical check > standard > delete no-op lines; keep `core_bytes <= 3500` and `fleet audit --skills` clean. Log friction (`fleet feedback record`) and rules (`fleet lessons`).

**Reusable prompts:** when a request repeats, read [references/snippets.md](references/snippets.md) and use the matching snippet; compress verbose output with the concise rewrite.

## Dynamic per-task agent swarms

Size the swarm to the job—never ceremony for a 1-file fix. Keep it flat: one task per thread, a short pinned set of active threads. Prefer flat parallel agents to nested sub-agent trees; use a sub-agent for review or a slice that needs its own context.

| Task shape | Squad shape | Isolation |
|---|---|---|
| Lookup or 1-file edit | Single agent directly | Inherit workspace |
| Multi-file feature or fix | Builder + cold `verifier` | Local branch or single worktree |
| Parallel modules / high-stakes change | **Commander** (`coordinator`) + **Scouts** (read-only) + **Architect** + **Knights** (1 worktree per writer) + **Sentinels** (cold `verifier`) | Isolated `worktree` / `share` / `branch` per writer |

| Host | Native orchestration & isolation | Context & memory channel |
|---|---|---|
| **Antigravity** | `invoke_subagent`, `run_workflow`, `/swarm`, or **OpenCode Fleet agents** (`opencode_agent_run`/`opencode_agent_list` MCP or `fleet opencode-agent run --agent <architect\|verifier\|mahoraga\|grader\|general\|explore>`) + Fleet sidecar (`sidecar://fleet/fleet_pane/` or `fleet ui`) | `SessionStart` + `Stop` plugin hooks, Hindsight / `fleet` MCP |
| **Claude Desktop (Code) / Claude Code** | `Agent` tool (`isolation: "worktree"`) + Fleet `architect` / `verifier` agents | Fleet plugin `SessionStart` + `Stop` hooks + `fleet` MCP |
| **Claude Desktop (Chat / Cowork)** | Structured plan, draft review, or handoff to Code/Antigravity | `fleet` MCP (`harness_context`, `forge_*`, `feedback_*`, `lessons_*`, `memory_*`, `library_*`) |
| **OpenCode** | `subagent({ agent })` with synced `architect` / `verifier` + `~/Work/scratch/` git worktrees | Fleet OpenCode plugin (`plugins/fleet.ts`) + `fleet` MCP |
| **Freebuff Desktop** | Sub-agent spawn tools (parallel, no per-agent worktree setting; isolate with branches/threads) | Shared skills in `~/.agents/skills`, project `AGENTS.md`, `fleet` MCP; no hooks (Freebuff hooks only pass or block, and get no prompt) |

Every worker brief quotes the ask, names owned files/worktree, uses sparse context pointers, cites `fleet lessons`, and requires real proof before `[done]`.
- **Model policy**: Fleet configures no default subagent models — leave model unset so subagents inherit the active session model unless the user specifies models per session.

## Closed-loop tools, feedback & self-improvement

- **Universal Tool & Verifier Forge (`fleet forge`)**: Search promoted tools (`fleet forge search`), scaffold from 4 templates (`tool-cli`, `verifier-contract`, `verifier-visual-bar`, `verifier-ast-lint`), verify in an isolated sandbox requiring positive + planted-bug tests, promote atomically into `bin/` + `index.json`, and evolve via `fleet forge improve` with zero regressions. `skill_router.py` auto-surfaces matching promoted tools in `FORGED TOOLS FOR THIS REQUEST`.
- **Feedback & Trust Pyramid (`fleet feedback`)**: Record corrections, friction, missed skills, and tool failures via `fleet feedback record` or `feedback_record` MCP. Repeats auto-route: forged tool failures -> `cases.json` regression cases; `2x` -> `lessons.py`; `3x` -> Trust Pyramid proposal + inbox.
- **Session start**: `decisions_hook.py` (and `harness_context` MCP) loads global decisions, folder project note, and lessons under 6 KB.
- **Measured changes**: `fleet ratchet` keeps harness or skill edits (`--skills-dir`) only when golden tasks score better inside the byte budget. `fleet audit --skills` enforces skill byte caps, trigger uniqueness, and anti-slop.
- **Nothing runs by itself**: `fleet evolve run` (self-improvement) and `fleet guard run` (every app still loads the harness, then `fleet ratchet scout`) run only when the owner asks. A session's work ends with the session: never add a timer, cron job or automation. owner(2026-12-22): "remove any scheduled/automated tasks, i dont always have usage available"

## Sidecar UI & Non-Negotiables

- **UI**: Antigravity `Fleet` side pane (`sidecar://fleet/fleet_pane/`), OpenCode `http://127.0.0.1:18430/?conversationId=<root-session-id>`, or `fleet ui` (`~/.local/bin/fleet-ui`). Run `fleet swarm-diff` to track Antigravity Swarm upstream parity.
- **Safety**: Validate all file/frame paths, reject control chars, enforce loopback `Host`/`Origin` checks on state-changing routes, invoke git/CLIs via array-arg `execFile`/`spawn` (never shell-interpolated strings), never leak usernames/keys/`.env*` secrets, and keep builder vs. cold `verifier` roles strictly separated.
