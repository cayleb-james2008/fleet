# Parallel work and release gates

## Isolation

- One git worktree and branch per builder. Never two writers in one tree.
- Keep worktrees and large build output off RAM-backed temporary folders.
- Before a frontend build in a worktree, confirm `.gitignore` is present so `node_modules` is not scanned.
- Cap build parallelism when several lanes compile at once.

## Embedded assets (Rust and similar)

Incremental builds can miss a changed asset pulled in at compile time. After each frontend build, touch the source files that include it, then lint, test, and confirm the binary serves the new asset hash.

## Coordination

Wait on events, not polling loops. Report commit, build path and test counts. Address only whoever acts next.

## Handoff chain

1. Builder: clean commits, build, tests, UI gates, light and dark captures.
2. Cold verifier: fresh build on an isolated port and data folder, interactive flows, pictures looked at.
3. Scale and security audit for servers (see `agent-security`).
4. Release only after those pass. Never release twice.

## Before a release tag

- Gate Unix-only code, and cross-check the Windows target.
- Manifest, changelog and tag carry one version.
- No force-push.

## Public web bundles

Run fully client-side with no third-party calls, no keys, no live or personal data. Audit before the push and again on the live URL.
