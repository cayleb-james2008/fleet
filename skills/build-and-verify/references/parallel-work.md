# Parallel work and release gates

## Isolation and branchable state

- One git worktree and branch per builder. Never two writers in one tree.
- Branch the full working state when exploring competing hypotheses or debugging incidents: establish the shared reproduction/timeline once, then give each lane its own code worktree, isolated data/DB snapshot, working notes/scripts, and provisional local memory so branches fail safely without polluting production or siblings.
- Parallelize only genuinely independent slices or competing hypotheses. Serial dependencies and heavy cross-agent chatter burn extra tokens for no speedup — use fresh-context sequential workers instead.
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
3. Post-merge verification: when multiple lanes merge rapidly into `main`, pre-merge branch passes can go stale — re-verify the integrated tip after merge.
4. Scale and security audit for servers (see `agent-security`).
5. Release only after those pass. Never release twice.

## Before a release tag

- Gate Unix-only code, and cross-check the Windows target.
- Manifest, changelog and tag carry one version.
- No force-push.

## Public web bundles

Run fully client-side with no third-party calls, no keys, no live or personal data. Audit before the push and again on the live URL.
