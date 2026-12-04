# Fleet: Multi-Agent Swarm Command Center

Fleet v2.0.0 is a standalone and Antigravity-native command center for coordinating multi-agent engineering swarms across **Antigravity**, **OpenCode**, **Claude Code**, and **Hermes**.

It pairs a zero-dependency Node.js loopback backend (`sidecars/fleet_pane/`) with a single-file React + TypeScript interface sized for a side pane. The UI is deliberately calm: three tabs that show what your agents are doing and tell you when they need you.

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
    <img src="docs/screenshots/fleet-v2-harness-light.png" alt="Fleet Harness tab: cross-harness sync status, research baseline, and lessons learned" width="32%" />
  </picture><br />
  <sub>Screenshots show a seeded demo session.</sub>
</p>

## What you see

- **Progress**: **Needs your call** (answer an agent's question inline), the goal with a progress ring and step checklist, **Happening now** (tap an agent for its current focus, recent updates, and a guidance box), and **Visual progress** (scrub the screenshot timeline, compare earlier and latest, or open the full viewer).
- **Team**: **Your squad** with pixel rank sprites, **Message your team**, and searchable **Updates** (`⌘K` / `Ctrl+K`).
- **Harness**: sync status for Antigravity, OpenCode, Claude Code, and Hermes with **Sync all**, a **Research baseline** you can refresh and read in full, and **Lessons learned**.
- **Settings**: light (default), dark, or system theme, and a manual refresh.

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
