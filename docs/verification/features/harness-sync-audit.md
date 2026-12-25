# Harness Sync and Trust Pyramid Audit

Verifies that Fleet's single rule source, 11 core skills, cross-app links, Trust Pyramid repo auditor, and pyramid-aware lesson promotion all behave cleanly without silent gates or machine-path leaks.

## Sub-features

- `sync-status`: cross-app install status across Antigravity, Claude Code/Desktop, Codex, and OpenCode.
- `authority-check`: single-source symlink integrity and zero untagged gates or adapter drift.
- `env-audit`: read-only Trust Pyramid audit (`fleet audit [PATH] [--json]`) covering codebase weeds, >1k-line files, `any` casts, suppressions, verification kits, and Turn-0 root prose tokens.
- `lessons-promote`: pyramid-level escalation (`--level architecture|static|verification|hook`) with planted-violation proof prompts.

## How to get to it (user POV)

- Run `fleet status`, `fleet audit .`, `fleet audit --json`, or `fleet lessons` from any terminal.
- Run `python3 scripts/doctor.py` and `python3 scripts/authority_check.py --json` from the repo root.

## Driving it with CLI

Preconditions:

- Clean Fleet checkout with `fleet` on `PATH` (or invoke `python3 harness.py ...`).

- **Check cross-app sync.** Run `fleet status`. Exit code `0`; `rules`, `claude`, `codex`, `antigravity`, `opencode`, `hooks`, and `command` report `ok`.
- **Verify harness authority.** Run `python3 scripts/authority_check.py --json`. Exit code `0` and JSON contains `"ok": true` with empty `single_source`, `new_untagged_gates`, `new_untagged_permissions`, and `adapter_drift`.
- **Audit repository environment.** Run `fleet audit --json`. Exit code `0`; JSON reports `"ok": true`, `codebase.oversized_files`, `codebase.any_casts`, `verification.has_feature_map: true`, and `prose.est_root_tokens`.
- **Verify package & prose budgets.** Run `python3 scripts/doctor.py --no-hindsight`. Exit code `0`; prints `OK scripts/env_audit.py` and `OK prose budgets`.
- **Run unit tests.** Run `pytest -q tests/test_env_audit.py tests/test_lessons.py tests/test_package.py tests/test_evolve*.py`. Exit code `0`; all assertions pass including planted-violation and malformed-input edge cases.

## Gotchas

- `fleet audit` skips hidden dotfiles by default and blocks parent-directory symlinks escaping the repository root; do not pass secret files to it.
- Running `fleet status` from a scratch worktree reports where live OpenCode links point rather than telling you to overwrite them from the worktree.