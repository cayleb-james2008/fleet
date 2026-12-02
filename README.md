# Fleet: Multi-Agent Swarm Command Center

Fleet v2.0.0 is a standalone and Antigravity-native command center for coordinating multi-agent engineering swarms across **Antigravity**, **OpenCode**, **Claude Code**, and **Hermes**.

It pairs a lightweight zero-dependency Node.js loopback backend (`sidecars/fleet_pane/`) with a single-file React + TypeScript interface featuring royal/soldier pixel rank sprites, a vertical command hierarchy graph, isolated git worktree diff/merge controls, live SOTA architecture baselines, and **Harness²** recursive self-improvement memory.

## Key Capabilities

- **Overview (`1`)**: Urgent triage inbox (`Ack`, `Snooze`, `Unack`, `Inspect trace`, `Peek`), a live ticking `Now doing` worker activity strip, execution & harness baseline summary, clickable workstream ownership cards, Command Garrison squad showcase, CAS-guarded `plan.json` editor, checkpoints, and verified capture gallery.
- **Board (`2`)**: Chronological `@mention` feed with rank avatars, `#seq` reply threads, `[done]` / `[verified]` / `[blocked]` badges, filters, pins, and quick composer.
- **Ranks (`3`)**: Roster grouped by hierarchy (`Commander -> Sentinels -> Knights -> Scouts -> Tacticians`) with context ceiling bars, token and USD spend telemetry, working-safe model switcher (`409` guard), spawn/kill drawers, and a paginated forensic trace drawer.
- **Graph (`4`)**: Interactive 3-tier vertical command hierarchy (`BastionGate` command citadel -> workstream lanes -> `Sentinel` verification gate) plus an `@Mention flow` replay scrubber.
- **Harness (`5`)**:
  - **Cross-Harness Sync**: Live `harness-sync doctor --json` status across Antigravity, OpenCode, Claude Code, and Hermes with one-click **Sync All**.
  - **SOTA Research Baseline**: Surfaces architectural design patterns (Planner -> Builder -> Cold Evaluator separation, context hygiene, tool verification) and domain-filtered trending repositories from `radar.json` with **Refresh Radar** and **Copy Baseline Prompt**.
  - **Harness² RSI Memory**: Interactive cross-domain lesson recall (`POST /api/harness/recall`), recent `EXPERIENCE.md` lesson cards, `PROPOSALS.md` promotion queue, active swarm recall/reflect trace lines, and one-click **Post to Swarm Board**.
- **Git (`6`)**: Multi-worktree git discovery with cross-lane file collision detection, dry-run merge predictions, fast-forward/squash/merge-commit actions, and paginated unified/conflict diffs.

## Installation

Install the plugin and standalone `fleet-ui` launcher across detected harnesses:

```bash
./install.sh --all-harnesses
```

Options:
- `--all-harnesses`: Symlink the `fleet` skill into `~/.agents/skills`, `~/.config/opencode/skills`, `~/.claude/skills`, and `~/.hermes/skills` and install `~/.local/bin/fleet-ui` (enabled automatically if those harness directories exist).
- `--dest <dir>`: Override the plugin installation directory.
- `--bin-dir <dir>`: Override the launcher binary directory (default `~/.local/bin`).
- `--skip-harnesses`: Install only the Antigravity plugin bundle without creating cross-harness symlinks.

## Architecture & Security

![Fleet Architecture](docs/architecture.svg)

- **Zero External Runtime Dependencies**: `sidecars/fleet_pane/` uses only Node.js built-in modules (`node:http`, `node:fs`, `node:child_process`) and invokes CLI helpers safely via `execFile` with explicit argument arrays (`shell: false`).
- **Strict Loopback Confinement**: All endpoints validate loopback `Host` headers (`127.0.0.1` / `localhost` / `[::1]`) and `Origin` headers on state-changing `POST` requests, enforce symlink-safe `O_NOFOLLOW` / `realpathSync` confinement for brain/worktree/frame paths, and redact secrets and user home paths from trace outputs.

## Development & Verification

```bash
# Backend unit, security, and harness integration tests
cd sidecars/fleet_pane && npm test

# Build sidecar UI and offline live-web bundle
cd frontend && npm ci --ignore-scripts && npm run build:live-web

# Full Playwright UI suite and offline simulator checks
cd frontend && npm run check:ui && node e2e/test-live-web.mjs
```

## License

[MIT](LICENSE)
