# OpenCode In-App Updater

Verifies the native OpenCode (Rune) updater engine and OpenCode GUI bundle (`TitlebarItem`, persistent restart toast, `Settings -> General` row, and Command Palette commands).

## Sub-features

- `release-check`: compares installed AppImage version against official `anomalyco/opencode-rune` GitHub releases.
- `atomic-install`: downloads with live NDJSON progress, enforces HTTPS host allowlist, SHA-256 digest, byte count, and ELF magic header, atomically swaps the symlink, updates `opencode.desktop`, and archives the older AppImage.
- `gui-bundle`: builds `opencode-plugin/dist/gui-experimental.cjs` with zero top-level `node:*` imports so the browser renderer loads cleanly.

## How to get to it (user POV)

- Click the **Update** / **Update dev-XXX** / **Restart (dev-XXX)** pill in OpenCode's titlebar, open **Settings → General → OpenCode Desktop update**, or run `opencode-rune-update check --json` in a terminal.

## Driving it with pytest and npm

Preconditions:

- Python 3.10+ and `opencode-plugin` / `frontend` `node_modules` present.

- **Updater unit tests (hermetic loopback server).** Run `pytest -q tests/test_opencode_updater.py`. Exit code `0`; passes release detection, atomic install + symlink swap + archive, SHA-256 mismatch rejection, and non-ELF payload rejection.
- **Live release check.** Run `python3 opencode-plugin/scripts/opencode-rune-update.py check --json`. Exit code `0`; returns `"ok": true` with `currentVersion`, `latestVersion`, and `sha256`.
- **GUI typecheck and bundle check.** Run `npm --prefix opencode-plugin run typecheck && npm --prefix opencode-plugin run build`. Exit code `0`; verify `head -c 500 opencode-plugin/dist/gui-experimental.cjs` contains zero top-level `require("node:...")` calls.

## Gotchas

- Never invoke `restart` against the user's live OpenCode PID during automated tests; the restart command is user-triggered only.