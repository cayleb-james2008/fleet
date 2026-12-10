# Swarm Command Center UI

Verifies the standalone loopback Fleet UI (`Progress`, `Team`, and `Harness` tabs, live SSE updates, screenshot lightbox, and offline live-web bundle) without disturbing the user's running `18430` instance.

## Sub-features

- `sidecar-api`: backend loopback `Host`/`Origin` enforcement, bounded `O_NOFOLLOW` frame serving, and swarm/harness store endpoints.
- `ui-gates`: responsive render checks, Playwright replay, and zero `detect.js` / console errors.
- `live-web-bundle`: offline static demo bundle (`dist-live-web`) verified with `test-live-web.mjs`.

## How to get to it (user POV)

- Open the Fleet side pane in Antigravity or OpenCode, or run `fleet ui --port <port>` in a browser.

## Driving it with Node and Playwright

Preconditions:

- `sidecars/fleet_pane` and `frontend` dependencies installed (`npm ci --ignore-scripts`).

- **Backend tests.** Run `npm --prefix sidecars/fleet_pane test`. Exit code `0`; all store, route, loopback, and path-confinement tests pass.
- **UI build and automated gates.** Run `cd frontend && npm run build:live-web && npm run check:ui && node e2e/test-live-web.mjs`. Exit code `0`; UI gate, replay, and offline live-web tests pass.
- **Isolated live probe.** Launch `node sidecars/fleet_pane/main.mjs --standalone --port 18499 --no-open`, confirm `curl -sf http://127.0.0.1:18499/api/health` returns `"ok": true`, capture a screenshot to a scratch folder, then stop only the recorded child PID.

## Gotchas

- Never stop or reconfigure the live `18430` Fleet UI server during verification; always pick a fresh loopback port in `18000-19999`.
- Keep proof screenshots outside any temp dir removed by teardown.