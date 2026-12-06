# Pre-release scale and security audit

An independent pass over a built server, before release sign-off. It changes no product repository and touches no live service.

## Isolation

- Run each binary from a scratch folder with its own data and workspace directories, on an unused loopback port.
- Unset `DISPLAY` and `WAYLAND_DISPLAY` and use the app's no-open flag.
- Record the server's PID and stop only that PID. Never use live keys, money or user data.

## Load

Seed realistic volume first (about 100,000 time-series rows, 5,000 records and 500 workspace files, scaled to the product), including symlink traps and torn input. Measure:

- cold start to first successful response
- peak memory, sampled through the whole run
- p50, p95, p99, requests per second and errors under about 30 concurrent clients, against a stated latency budget
- 5 to 10 held event-stream connections during that load, with no early drops

## Hostile requests

Send raw HTTP over TCP so no client normalises the payload.

- Path traversal in every encoding, NUL bytes, absolute paths, and symlinks that point outside the workspace. A canary file outside must stay unchanged.
- XML external entities, deep nesting, invalid encodings.
- Archives: no member that is absolute or contains `..`, backslashes or NUL, before and after hostile input.
- Foreign `Host` headers, missing CSRF headers, wrong content types, unconfirmed destructive routes.
- Sandboxed scripts: endless loops, forbidden builtins, odd numbers. Test trading or payment connectors only against a local mock with throwaway keys.

## Pass

No 500s, drops, crashes, leaked or changed canaries, or unsafe archive members; every event stream survives; latency budgets met. Save the scripts and raw results, and check that no scratch processes or listeners remain.
