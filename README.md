# Fleet: Multi-Agent Swarm Command Center

Fleet v2.1.0 is a standalone and Antigravity-native command center for coordinating multi-agent engineering swarms across **Antigravity**, **OpenCode**, **Claude Code**, and **Hermes**.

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

## Key Capabilities

- **Progress**: Conditional **Needs your call** inline reply cards, goal & step checklist, single-row **Verification & Alignment** strip (contract/ledger progress, overlap status, cold-check status, cost per verified deliverable, hands-off ratio, boundary alerts), live **Happening now** worker activity, and **Visual progress** screenshot scrubber + compare slider.
- **Team**: Active squad roster with owner-chain cues and slide-over detail sheets, team note composer, 1-click **Copy Live Handoff** (`POST /api/swarm/handoff`), and **Updates** feed with `Signal` / `All` filtering and subtle `Verified` / `Needs check` / `Overlap` / `Unbacked claim` / `Tamper warning` / `Boundary` badges.
- **Harness**:
  - **Cross-Harness Sync**: Live `harness-sync doctor --json` status across Antigravity, OpenCode, Claude Code, and Hermes with one-click **Sync all**.
  - **Research Baseline & Lessons Learned**: Surfaces SOTA architectural guidance from `radar.json` and recent `EXPERIENCE.md` entries from Harness².
  - **Personal Context (7-Layer Read-Only Portfolio)**: Displays `harness-context doctor --json` layer health and collapsible brief preview with one-click **Refresh Context** (`POST /api/harness/synthesize`).
  - **Memory Promotion Health**: Tracks `h2.py audit --json` promoted-vs-logged ratio, pending proposals, and capability vs preference skill balance.
  - **Suggested Skills**: Context-aware top-3 local skill recommendations (`recommendedSkills`) matched to the active swarm title/goal with one-click **Share to team**.
  - **Workspace Readiness**: 6-dimension maturity scorecard (`GET /api/harness/maturity` / `harness-maturity --json`) and `.harness/goal.json` finish-line tracking.
- **Institutional Signal, Economics & Ownership Telemetry**: Backend `computeInstitutionalSignal`, `computeSwarmEconomics`, `computeHandsOffMetrics`, and `computeOwnershipChain` detect concurrent non-verifier file overlaps, unverified `[done]` posts, verification-tampering/unbacked claims/self-approvals, boundary leaks, `.harness/contract.json` / `verify/*.tsv` progress (`O_NOFOLLOW`), cost per verified deliverable, and full worker-to-human ownership chains.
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
