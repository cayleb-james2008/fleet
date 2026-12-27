# Fleet

**One shared harness across Antigravity, Claude Desktop, OpenCode, and Codex: synced skills, hooks, memory, dynamic agent swarms, and recursive self-improvement.**

11 core skills &nbsp;·&nbsp; 4 harnesses &nbsp;·&nbsp; [install guide](INSTALL.md) &nbsp;·&nbsp; [releases](https://github.com/cayleb-james2008/fleet/releases) &nbsp;·&nbsp; MIT

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/fleet-v2-progress-dark.png" />
    <img src="docs/screenshots/fleet-v2-progress-light.png" alt="Fleet Progress tab showing inline reply cards, task progress, verification status, live workers, and screenshot timeline" width="32%" />
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/fleet-v2-team-dark.png" />
    <img src="docs/screenshots/fleet-v2-team-light.png" alt="Fleet Team tab showing squad roster, communication map, handoff export, and signal feed" width="32%" />
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/fleet-v2-harness-dark.png" />
    <img src="docs/screenshots/fleet-v2-harness-light.png" alt="Fleet Harness tab showing cross-app sync, Swarm upstream parity, research baseline, and lessons learned" width="32%" />
  </picture><br />
  <sub>Progress, Team, and Harness tabs in the Antigravity side pane and standalone UI (seeded demo session).</sub>
</p>

Fleet gives you one setup that follows you into every project and every coding app. Hand it a plain goal: it checks prior lessons, picks the right squad size for the task, verifies real outputs with a fresh-context evaluator, and folds repeated lessons back into the harness automatically.

## Install

**Send this repo to your agent:**

```text
Install Fleet from https://github.com/cayleb-james2008/fleet
```

Any agent that reads the repository follows [INSTALL.md](INSTALL.md): it clones to `~/.local/share/fleet`, runs the backed-up installer, verifies `fleet status`, and tells you which desktop apps need a restart.

**Or run it yourself in one line:**

```bash
git clone https://github.com/cayleb-james2008/fleet.git ~/.local/share/fleet && python3 ~/.local/share/fleet/scripts/install.py
```

| Harness | Lands in | Invoke |
| --- | --- | --- |
| Antigravity | `~/.gemini/config/plugins/fleet` + `AGENTS.md` | `/fleet <goal>` or Fleet side pane (`fleet ui`) |
| Claude Code / Desktop (Code) | `fleet@fleet-local` plugin + `CLAUDE.md` | `/fleet <goal>` + `Agent` worktrees |
| Claude Desktop (Chat & Cowork) | `claude_desktop_config.json` (`fleet` MCP) | `harness_context`, `lessons_*`, `memory_*` |
| OpenCode | `~/.config/opencode/{skills,agents,plugins/fleet-opencode}` | `/fleet <goal>` + Fleet plugin |
| Codex CLI | `fleet@fleet-local` marketplace + `AGENTS.md` | `$fleet <goal>` |
| Freebuff Desktop | 11 shared skills in `~/.agents/skills`, `fleet` MCP in `~/.agents/mcp.json`, `~/.AGENTS.md` | shared `fleet` skill + `fleet skills "<ask>"` |
| Stolos (Fleet IDE) | `~/.agents/AGENTS.md`, shared skills in `~/.agents/skills`, `fleet` MCP in `~/.agents/mcp.json` (trusted in `state.json`) | shared rules, skills, MCP tools + `fleet efficiency` telemetry |

<details>
<summary>Claude Code plugin marketplace install</summary>

```text
/plugin marketplace add cayleb-james2008/fleet
/plugin install fleet@fleet-local
```

</details>

<details>
<summary>Antigravity sidecar-only install or release archive</summary>

```bash
./install.sh --all-harnesses
```

Or download `fleet-antigravity-plugin-<version>.tar.gz` from [Releases](https://github.com/cayleb-james2008/fleet/releases), verify against `SHA256SUMS`, and install with `agy plugin install <dir>`.

</details>

<details>
<summary>Uninstall or roll back</summary>

Every run of `scripts/install.py` writes a timestamped backup and manifest under `~/.local/share/unified-agent-harness/install-backups/` and prints the exact restore command:

```bash
python3 ~/.local/share/fleet/scripts/install.py --restore <backup-dir>
```

</details>

## Why

- **Synced across every project.** One rule file ([CORE.md](CORE.md) plus your optional private overlay), 11 skills, lifecycle hooks, and Hindsight memory are installed globally once. New repositories inherit the full setup without per-repo boilerplate.
- **Dynamic swarms sized to the job.** Small fixes run with one agent directly. Multi-part or high-stakes tasks fan out into a Scout, Architect, isolated git-worktree Knights, and a cold Sentinel verifier who never wrote the code.
- **Trust Pyramid environment audit (`fleet audit`).** Scans any repo across all four automatable layers — codebase weeds (workaround comments, timer quick-fixes, >1,000-line files), static checks & suppressions/`any` casts, verification feature maps & formal specs, and Turn-0 root prose token budgets — and ranks fixes from architecture down to prose.
- **Efficiency-gated self-improvement (`fleet evolve`).** Every session loads standing decisions, ranked lessons, and `[3x+]` pyramid-level promotion alerts (`fleet lessons promote --level architecture|static|verification|hook`). When you run it, `fleet evolve` researches updates in an isolated worktree, runs unit tests, blocks both accuracy regressions and >35% cost/turn spikes with no score gain, requires a cold reviewer, and syncs all four apps. Nothing in Fleet runs on a schedule, so it never spends your plan while you are away.

## How a goal runs

1. **Clarify once, only if needed.** Questions that change what gets built happen upfront; otherwise the harness runs to done without check-ins.
2. **Recall and define done.** `decisions_hook.py` (or `harness_context` over MCP) injects prior decisions, top lessons, and Hindsight recall. Multi-step work sets an executable bar before editing.
3. **Size the squad.** Single-file tasks stay single-agent; parallel work splits across isolated worktrees (`Agent` worktrees, `invoke_subagent` / `/swarm`, or OpenCode `subagent` + scratch worktrees).
4. **Verify on the real path.** Opt-in `stop_gate.py` enforces active `.harness/contract.json` or `.loop/STATE.md` checks, and a fresh-context `verifier` runs real commands before handover.
5. **Review, test, own, and fold lessons back.** You get working code with observed command output, any remaining go-aheads listed once, and durable lessons saved via `fleet lessons` or Hindsight.

## What ships inside

### Skills (11)

| Skill | Purpose |
| --- | --- |
| `fleet` | Cross-app sync check, plain-goal runner, dynamic swarm coordination, sidecar UI |
| `build-and-verify` | Define done, minimal diff, failing-then-passing checks, cold review |
| `memory-and-improvement` | Recall, 4-line after-action review, ranked lessons, `fleet evolve` when you ask |
| `agent-product` | Employee-facing agent apps with plain UI, approvals, and verifiable runs |
| `agent-security` | Trust boundaries, secret hygiene, auth, DOM sinks, pre-release audits |
| `app-test-harness` | Deterministic control and proof harnesses for web, desktop, 3D and CLI apps |
| `tool-forge` | Search, scaffold, verify and improve reusable local tools and verifiers |
| `house-frontend` | Application UI stack, tokens, and responsive render verification |
| `ultra-design` | Marketing, portfolio, and landing-page design and replay gates |
| `repository-stewardship` | Repo hygiene, trending-repo presentation default, CI hardening, releases |
| `media-production` | Pictures, clips, sound, voices and 3D through `fleet make`; motion graphics, recordings, and frame-level output inspection |

### Hooks, CLI, and MCP tools

- **Lifecycle hooks:** `hooks.json` (Antigravity), `hooks/hooks.json` (Claude Code / Desktop), and `opencode-plugin/` (OpenCode server hooks) wire `scripts/decisions_hook.py` on `SessionStart` and opt-in `scripts/stop_gate.py` on `Stop`.
- **CLI (`fleet`):** `fleet status`, `fleet setup`, `fleet search "<query>" [--kind vault|skill|lesson]`, `fleet vet <path> [--root <ws>]`, `fleet audit [PATH] [--json]`, `fleet efficiency [--hours N|--session ID|--start|--errors]`, `fleet lessons [add|again|promote --level|drop]`, `fleet ratchet [measure|scout|run|compare|try]`, `fleet ref [add|list]`, `fleet evolve [status|run|rollback]`, `fleet swarm-diff`, `fleet research check`, `fleet memory`, `fleet make`, `fleet ui`.
- **`fleet ref add URL --words "<the owner's message>" --meaning "<what he wants>"`:** saves a video or link the owner sends as one note in the vault's `references/` folder, with his words quoted exactly and what he means; the same link sent again adds his new words to the same note.
- **Verification map:** Fleet ships its own maintained user-POV verification map in [`docs/verification/features/`](docs/verification/features/README.md).
- **MCP (`harness.py mcp`):** Exposes `harness_context`, `vault_search`, `oss_vet`, `lessons_list`, `lessons_record`, `memory_recall`, `memory_retain`, `memory_reflect`, `research_*`, `forge_*`, `opencode_agent_*`, and `make` over stdio for Claude Desktop, OpenCode, Antigravity, and CLI harnesses. Heavy third-party MCP servers can also be wrapped with `scripts/mcp_brief.py --codemode -- <cmd>` to collapse `tools/list` behind `tools_search` + declarative `tools_run`.

## Make things on Google Colab

`fleet make`, and the MCP tool `make`, turn a sentence into a picture, a video, music, a sound effect, a voice line, a 3D model or a file of LLM answers. The work runs with open models on a GPU in your own Google Colab account, and the files land in the folder you name.

```bash
fleet make signin                                                    # once
fleet make picture "a clay fox, studio light" --out art/
fleet make 3d --in fox.png --out models/
```

Jobs of one kind share one machine, so a model loads once; the machine is shut down a minute after the last job. If the big card is not free, Fleet tries smaller ones the model fits on, then the next best model or this computer, and otherwise keeps the job in line. Each result says which model and GPU made it, how long it took and how many compute units it used. A new model is one entry in a JSON file: see [docs/make.md](docs/make.md).

## Architecture & Security

![Fleet Architecture](docs/architecture.svg)

- **Zero external sidecar dependencies:** `sidecars/fleet_pane/` uses Node.js built-ins only and runs subprocesses via `execFile` with explicit argument arrays (`shell: false`).
- **Loopback and path confinement:** State-changing routes validate loopback `Host` and `Origin` headers; frame previews enforce `O_NOFOLLOW` and `realpathSync` confinement within `brain/` and enclosing git worktrees while masking home paths.

## Verify & Develop

```bash
# Fleet harness unit tests and package checks (one minute with pytest-xdist: python3 -m pytest -q -n 10 tests/)
python3 -m unittest discover -s tests && python3 scripts/doctor.py --no-hindsight

# Sidecar backend tests
cd sidecars/fleet_pane && npm test

# Build sidecar UI + offline live-web bundle and run Playwright checks
cd frontend && npm ci --ignore-scripts && npm run build:live-web && npm run check:ui && node e2e/test-live-web.mjs
```

See [CHANGELOG.md](CHANGELOG.md) for release history and [SECURITY.md](SECURITY.md) for security reporting.

## License

[MIT](LICENSE). Use it, fork it, ship it.
