# Fleet Verification Feature Map

Maintained user-POV source for verifying Fleet's cross-app harness sync, Trust Pyramid audit CLI, live Swarm Command Center UI, and OpenCode desktop updater.

## Baseline preconditions

- Run from the Fleet repository root with Python 3.10+ and Node 22+.
- Use loopback-only ports in `18000-19999` and disposable temp directories for isolated server/UI runs.
- Run `python3 scripts/doctor.py --no-hindsight` and `python3 scripts/authority_check.py --json` before driving features.
- Never drive or stop the user's live `fleet ui` server (`18430`) or running desktop apps during isolated verification; spawn a separate disposable instance on a fresh port and terminate only its recorded PID.

## Driving conventions

- Start each feature recipe from a clean checkout or isolated temp state (`HARNESS_LESSONS`, `HARNESS_PROPOSALS`, `OPENCODE_UPDATE_FEED_URL`).
- Prefer ARIA roles, accessible names, and JSON CLI outputs over fragile selectors or log scraping.
- Cleanup removes disposable processes and temp directories, never proof artifacts.

## Proof and skip reporting

- CLI proof includes the exact command, exit code, and observed JSON or stdout summary.
- UI proof includes both an interactive state check (ARIA/DOM assertion or Playwright check) and a light/dark screenshot stored under a scratch directory that cleanup preserves.
- Unreachable external checks (e.g., live paid `claude plugin eval` or live GitHub writes) are reported explicitly as not verified with the reason.

## Features

- [Harness Sync & Trust Pyramid Audit](./harness-sync-audit.md) — `fleet status`, `fleet audit`, `fleet lessons promote --level`, `doctor.py`, and `authority_check.py`.
- [Swarm Command Center UI](./swarm-progress-ui.md) — standalone loopback `fleet ui` Progress, Team, and Harness views plus Playwright replay/UI gates.
- [OpenCode In-App Updater](./opencode-updater.md) — `opencode-rune-update` check/install/SHA-256 verification and native OpenCode GUI bundle build.