# Fleet: Multi-Agent Swarm & Unified Harness Command Center

Fleet v3.0.0 merges the live Swarm workbench and the portable cross-harness runtime (`CORE.md`, curated skills, shared memory/library MCP server, and scheduled self-improvement) into a single plugin across **Antigravity**, **Claude Code**, **Codex**, **OpenCode**, and **Claude Desktop**.

It pairs a zero-dependency Node.js loopback backend (`sidecars/fleet_pane/`), a portable Python harness CLI and MCP server (`harness.py`), and a React + TypeScript interface sized for a side pane. The UI is deliberately calm: three tabs that show what your agents are doing, keep all assistants aligned on one rulebook, and watch Antigravity's built-in Swarm sidecar for upstream drift.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/fleet-v2-progress-dark.png" />
    <img src="docs/screenshots/fleet-v2-progress-light.png" alt="Fleet Progress tab: a question waiting on you, goal progress, the working agent, and a screenshot timeline" width="32%" />
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/fleet-v2-team-dark.png" />
    <img src="docs/screenshots/fleet-v2-team-light.png" alt="Fleet Team tab: the squad with ranks, a message box, and searchable updates" width="32%" />
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/fleet-v2-harness-dark.png" />
    <img src="docs/screenshots/fleet-v2-harness-light.png" alt="Fleet Harness tab: cross-harness sync status, Swarm upstream parity, research baseline, and lessons learned" width="32%" />
  </picture><br />
  <sub>Screenshots show a seeded demo session.</sub>
</p>

## Key Capabilities

- **Progress**: Conditional **Needs your call** inline reply cards, goal & step checklist (falling back cleanly to built-in `view.json`), single-row **Verification & Alignment** strip, live **Happening now** worker activity, and **Visual progress** screenshot scrubber + compare slider covering both brain artifacts and repo-relative worker screenshots with resilient retry and fallback states.
- **Team**: Active squad roster with owner-chain cues and slide-over detail sheets, collapsible **Communication map** `@mention` graph with timeline replay, team note composer, 1-click **Copy Live Handoff** (`POST /api/swarm/handoff`), and **Updates** feed with `Signal` / `All` filtering.
- **Harness**:
  - **Synced everywhere**: Live cross-harness status across Antigravity, OpenCode, Claude Code, Codex, memory, and 3-day auto-updates with one-click **Sync all**.
  - **Swarm upstream parity**: Fingerprints Antigravity's built-in `swarm_board` sidecar (`scripts/swarm_upstream.py`) to detect new routes, env flags, or changed files relative to `swarm_upstream_baseline.json`.
  - **Research Baseline & Lessons Learned**: Surfaces SOTA architectural guidance and recalled lessons from `~/.local/share/unified-agent-harness`.
  - **Personal Context, Memory Promotion Health, Suggested Skills & Workspace Readiness**: 7-layer portfolio health, promotion ratio, context-aware skill recommendations, and 6-dimension maturity scorecard.
- **Portable Harness CLI & MCP (`harness.py`)**: Provides `fleet status`, `fleet setup`, `fleet swarm-diff`, `fleet lessons`, `fleet evolve`, `fleet ui`, `research check`, `library`, and Hindsight memory / context tools over stdio MCP, plus cross-app `SessionStart` and opt-in `Stop` hooks (`hooks.json`, `hooks/hooks.json`, `hooks/opencode-fleet.ts`).
- **Settings**: light (default), dark, or system theme, and a manual refresh.

## Installation

Install Fleet across all detected desktop harnesses (`Antigravity`, `Claude Code`, `Codex`, `OpenCode`, `Claude Desktop`):

```bash
python3 scripts/install.py
```

Pass `--retire` when migrating from older standalone harness skills/plugins so superseded copies are moved cleanly to a timestamped backup (reversible with `--restore`).

For sidecar-only testing in a custom home directory:

```bash
./install.sh --all-harnesses
```

Common commands once installed:

```bash
fleet status          # Verify rules, plugins, skills, hooks, MCP, memory, timer, and Swarm parity
fleet swarm-diff      # Check built-in Swarm sidecar for upstream changes
fleet lessons         # The short ranked list of lessons every session and worker reads
fleet evolve status   # Inspect or run the 3-day recursive self-improvement loop
fleet ui              # Launch standalone Fleet sidecar web UI
```

## Architecture & Security

![Fleet Architecture](docs/architecture.svg)

- **Zero External Sidecar Dependencies**: `sidecars/fleet_pane/` uses only Node.js built-in modules (`node:http`, `node:fs`, `node:child_process`) and invokes subprocesses strictly via `execFile` with explicit argument arrays (`shell: false`).
- **Strict Loopback & Frame Confinement**: All endpoints validate loopback `Host` and `Origin` headers, enforce symlink-safe `O_NOFOLLOW` / `realpathSync` confinement within `brain/` and enclosing git repository worktrees (rejecting sensitive dotfiles and non-image magic headers), and mask home paths in trace outputs.

## Development & Verification

```bash
# Sidecar backend tests
cd sidecars/fleet_pane && npm test

# Harness runtime unit tests & doctor check
python3 -m unittest discover -s tests && python3 scripts/doctor.py --no-hindsight

# Build sidecar UI and offline live-web bundle
cd frontend && npm ci --ignore-scripts && npm run build:live-web

# Full Playwright UI suite and offline simulator checks
cd frontend && npm run check:ui && node e2e/test-live-web.mjs
```

## License

[MIT](LICENSE)
