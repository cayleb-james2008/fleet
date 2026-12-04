# Fleet E2E Verification

Runs headless Chromium checks against the built standalone bundle (`sidecars/fleet_pane/main.mjs`) and offline simulator (`dist-live-web/index.html`).

## Commands

- `npm run check:ui` — launches `sidecars/fleet_pane/main.mjs` with a temporary workspace, runs `gate.mjs` (16 checks across the Progress, Team and Harness tabs, agent detail, typography floors, overflow, and console and network errors) and `replay.mjs` (5 checks).
- `npm run check:ui -- --shots` — captures fresh screenshots into `docs/screenshots/`.
- `npm run check:ui -- --lints` — runs optional local UI audit tools if installed (`lints.sh`).
- `node e2e/test-live-web.mjs` — verifies the offline `dist-live-web/index.html` bundle end-to-end with zero external requests.
