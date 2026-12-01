# Fleet E2E Verification

Runs headless Chromium checks against the built standalone bundle (`sidecars/fleet_pane/main.mjs`) and offline simulator (`dist-live-web/index.html`).

## Commands

- `npm run check:ui` — launches `sidecars/fleet_pane/main.mjs` with a temporary workspace, runs `gate.mjs` (Overview, Board, Ranks, Graph, Harness, Git, Settings, Command Palette, Trace Drawer) and `replay.mjs` (reduced motion, horizontal overflow bounds, zero page errors).
- `npm run check:ui -- --shots` — captures fresh screenshots into `docs/screenshots/`.
- `npm run check:ui -- --lints` — runs optional local UI audit tools if installed (`lints.sh`).
- `node e2e/test-live-web.mjs` — verifies the offline `dist-live-web/index.html` bundle end-to-end with zero external requests.
