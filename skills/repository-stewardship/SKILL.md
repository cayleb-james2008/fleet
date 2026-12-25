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
- README is true today: any change that makes it wrong updates it in the same pull request.
- Delete, don't park: dead code, stale docs, handoff notes, audit dumps and retired experiments are deleted; git history keeps them.
- Default branch `main`. Small focused commits with imperative titles. Work on a branch, open a pull request, merge it yourself once checks pass (the owner never merges), then delete the branch. Read each check's own result: `gh pr checks --watch` exits 0 on a cancelled check, and at once right after a push. Delete only fully merged branches.
- One version across manifest, changelog and tag.

## CI and supply chain

Give each workflow minimal `permissions`, cancel superseded runs, pin third-party actions to full commit SHAs, never store static cloud keys, and lint workflows (`actionlint`, `zizmor`) where available.

## Public repositories

- Community files: README, INSTALL.md (when installable by people or agents), LICENSE, SECURITY, CONTRIBUTING, CODE_OF_CONDUCT, CHANGELOG, issue and pull request templates, and `.github/dependabot.yml`. `gh-hygiene init . --dry-run` previews the missing ones.
- Presentation & releases default: follow `references/github-presentation.md` (Hallmark/Impeccable/Taste layout: bold 1-sentence pitch, `&nbsp;·&nbsp;` link strip, light/dark visual proof above the fold, top-placed `## Install` with an agent-install prompt + `INSTALL.md` + `<details>` per-host options, structured `CHANGELOG.md` release notes with archives + `SHA256SUMS`, and accurate GitHub About description + topics).
- Settings: protect `main` against deletion and force-push, turn on secret scanning, push protection and dependency security updates, delete branches after merge, set the description and topics, and switch off unused tabs. `gh-hygiene fix-settings --repo OWNER/REPO` only previews; use `--apply` after the user says yes.
- Commits: Conventional Commits, small focused pull requests, no `WIP` or merge noise, and no `Co-Authored-By:` trailer naming an AI.

## Before anything goes public

- Scan history and tree for secrets (`gitleaks` or similar).
- No home-directory paths, `.env` files, tokens, private names or customer data. Keep any private denylist outside the repository, and never commit a test that contains the forbidden strings.
- README & GitHub page: follow `references/github-presentation.md` — one plain sentence on what it does and for whom, real visual proof, an effortless top-of-page install (`INSTALL.md` + agent prompt for installable tools), exact test commands, honest limits, and an accurate GitHub About/topics sidebar.
- Check license, dependency provenance, documentation and tests.

If a `gh-hygiene` command is installed, `gh-hygiene audit .` runs most of these checks.
