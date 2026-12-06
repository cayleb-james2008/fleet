---
name: repository-stewardship
description: Audit, clean, consolidate or release code repositories - hygiene, community files, CI hardening, secret and privacy scanning - while preserving work and avoiding accidental disclosure.
---

# Repository stewardship

## Before changing anything

Inventory remotes, branches, dirty worktrees, ownership, dependencies and duplicates. Preserve uncommitted work and write down how to undo each move. Do not publish, delete, change access or rewrite history without the user's authorisation. Distinguish a local build from a published release.

## Hygiene

- Clean root: README, license, security and contributing notes, changelog, manifest and lockfile, source, tests, docs, scripts.
- Never track agent scratch files, build output, binaries or large blobs. Attach release artifacts to the release, with checksums.
- Default branch `main`. Small focused commits with imperative titles. Delete only fully merged branches.
- One version across manifest, changelog and tag.

## CI and supply chain

Give each workflow minimal `permissions`, cancel superseded runs, pin third-party actions to full commit SHAs, never store static cloud keys, and lint workflows (`actionlint`, `zizmor`) where available.

## Public repositories

- Community files: README, LICENSE, SECURITY, CONTRIBUTING, CODE_OF_CONDUCT, CHANGELOG, issue and pull request templates, and `.github/dependabot.yml`. `gh-hygiene init . --dry-run` previews the missing ones.
- Settings: protect `main` against deletion and force-push, turn on secret scanning, push protection and dependency security updates, delete branches after merge, set the description and topics, and switch off unused tabs. `gh-hygiene fix-settings --repo OWNER/REPO` only previews; use `--apply` after the user says yes.
- Commits: Conventional Commits, small focused pull requests, no `WIP` or merge noise, and no `Co-Authored-By:` trailer naming an AI.

## Before anything goes public

- Scan history and tree for secrets (`gitleaks` or similar).
- No home-directory paths, `.env` files, tokens, private names or customer data. Keep any private denylist outside the repository, and never commit a test that contains the forbidden strings.
- README: one plain sentence on what it does and for whom, one real screenshot, a quick start, the exact test commands, honest limits.
- Check license, dependency provenance, documentation and tests.

If a `gh-hygiene` command is installed, `gh-hygiene audit .` runs most of these checks.
