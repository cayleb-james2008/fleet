# Default GitHub Presentation & Agent-Install Standard

Every public repository follows the clean, high-craft pattern used by top trending repositories (Hallmark, Impeccable, Taste): zero clutter, visual proof above the fold, effortless agent-first install, scannable releases, and an accurate GitHub About sidebar.

## 1. README anatomy

1. **Title & one-sentence pitch**: `# Name` followed immediately by one bold plain-English sentence naming what it does and who it is for.
2. **Metadata strip**: One concise `&nbsp;·&nbsp;` line linking docs, scope/count, `INSTALL.md`, `releases`, and license. Avoid stacked badge walls.
3. **Visual proof above the fold**: Real `<picture>` light/dark screenshots or demo captures with factual captions (`alt` text describing what is actually shown). Never invent renders or use Mermaid diagrams in public READMEs.
4. **`## Install` right below the hero**:
   - **Send this repo to your agent** block (for skills, plugins, CLIs, and tools): a single copyable prompt (`Install <Name> from https://github.com/<owner>/<repo>`) backed by an `INSTALL.md` at the repo root.
   - **One-line terminal install** (clone + setup, `npx`, or package command).
   - **Compatibility table** (`Harness / Platform | Lands in | Invoke`) when multi-host.
   - **Collapsible `<details>`** blocks for per-harness manual commands, alternate archives, and rollback/uninstall so the main flow stays short.
5. **`## Why` and `## How it works`**: Concrete bullets and a numbered flow in plain language (no hype, dash chains, or generic filler).
6. **`## Verify & Develop` and `## License`**: Exact test/build commands observed passing, honest limits, and a short license line (`MIT. Use it, fork it, ship it.`).

## 2. Agent-install standard (`INSTALL.md`)

For any repository meant to be installed by a person or an AI coding agent:

- Start with a `## For AI agents` section giving deterministic, backed-up, reversible steps:
  1. Clone or pull to a clean standard path (`~/.local/share/<name>` or project target).
  2. Run the single reversible installer (`scripts/install.py` or equivalent) without inventing flags.
  3. Run the verification check (`<tool> status` or smoke test) and report exact output.
  4. State clearly which desktop apps need a manual restart and print the exact `--restore` / uninstall command.
- Keep zero workstation-specific paths (`/home/<user>/`, `/Users/<user>/`); use `~` or `$HOME`.

## 3. Releases standard

- Tag semantic versions (`vMAJOR.MINOR.PATCH`) matching the project manifest and `CHANGELOG.md` heading.
- Format each `CHANGELOG.md` release entry with `### Highlights`, `### Install` (or upgrade note), and `### Verification` so GitHub Releases render scannable notes instead of raw commit dumps.
- Attach downloadable release archives (`.tar.gz`, `.zip`, or platform binaries) with `SHA256SUMS` generated in CI after tests and UI checks pass.

## 4. GitHub page hygiene

- **About description**: One plain sentence matching the README pitch.
- **Website**: Live docs or product page (verify HTTP 200) or omit if none exists.
- **Topics**: 5–12 accurate, current topics; remove retired tool names.
- **Tabs & settings**: Turn off unused Wiki/Projects tabs, keep `main` as default branch, delete merged branches, and keep CI + secret/security checks green.
