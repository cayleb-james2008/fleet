---
name: tool-forge
description: Search, scaffold, verify, promote, run, and improve local tools and deterministic verifiers. Use when building a reusable CLI tool, custom verifier, visual/media check, AST lint rule, or ephemeral migration lint.
---

# Tool Forge

Build once, verify with positive and negative proof, promote through the local registry, and compound improvements from failures without regressions.

## When to forge vs reuse

1. **Search first.** Call `forge_search` (MCP) or `fleet forge search "<query>"` before writing a new script. Reuse promoted tools (`fleet forge run <name> -- --json`) instead of chaining `| head`, `| grep`, or one-off `python3 -c` commands.
2. **Choose the smallest matching template:**
   - `tool-cli`: General composable CLI for structured transforms, lookups, or local automation.
   - `verifier-contract`: Deterministic bar/receipt checker (`--target`, `--contract`, `required_files`, `forbidden_patterns`, command exit receipts).
   - `verifier-visual-bar`: Image/video header, dimension, pixel-variance, and contact-sheet check (`--image`, `--video`, `--dir`).
   - `verifier-ast-lint`: Structural Python `ast` (and optional `ast-grep`/`sg`) lint with a shrinking `ignores` list.
3. **Ephemeral vs permanent:** For one-off migrations or lints meant to hit zero and disappear, pass `--ephemeral --retire-when "ignores_count == 0"`.

## 5-Step Forge Workflow

1. **Search:** `forge_search(query)` or `fleet forge search <query>`.
2. **Scaffold:** `forge_scaffold` or:
   `fleet forge scaffold <name> --template <tmpl> --description "<1 line>" --domain <domain> --action-tier <read|reversible|irreversible>`
   Writes `tool.json`, `tool.py`, `test_tool.py`, `cases.json`, and `SKILL.md` under `<state>/forged-tools/workspace/<name>/`.
3. **Implement & test:** Edit `tool.py` and `test_tool.py`. Keep all dependencies Python 3 stdlib (plus already-installed host binaries like `ffprobe`/`sg` if optional). Write at least one passing (`test_*positive*`) test AND one planted-failure (`test_*negative*`) test, plus keep `test_feedback_cases` reading `cases.json`.
4. **Verify & promote:**
   - `forge_verify(name)` or `fleet forge verify <name>`: runs the AST+regex safety scan, checks `--describe`, `--self-test`, and `--dry-run`, executes `unittest` inside an isolated sandbox with a canary secret (and network-namespace isolation when available), and confirms both positive and negative proof.
   - `fleet forge promote <name>`: explicit CLI step that re-verifies, publishes an immutable snapshot in `registry.py`, exports `promoted/<name>/`, writes `bin/<name>`, and updates `index.json`. Editing `workspace/<name>/` never alters the live `bin/<name>` until promoted.
5. **Run, capture feedback, improve:**
   - Run via `forge_run` or `fleet forge run <name> -- ... --json` (logs telemetry to `runs.jsonl` and `index.json`).
   - On any edge-case bug or user correction, capture a deterministic regression case via `forge_feedback` or `fleet forge feedback <name> --kind negative --note "..." --args ... --expect-exit 1`.
   - Fix in workspace or a candidate directory, then run `fleet forge improve <name>` (verifies in `scratch/` against all tests and `cases.json` before promoting; failed candidates leave the live tool untouched).
   - If a promoted version misbehaves, revert immediately with `fleet forge rollback <name>`.

## Mandatory Agent-Native CLI Contract

Every forged tool must support:
- `--describe`: compact JSON schema (`name`, `version`, `kind`, `action_tier`, `flags`, `input_schema`, `output_schema`, `undo_supported`, `examples`) and exit `0`.
- `--json`: single-object valid JSON on stdout (no ANSI colors).
- `--self-test`: internal positive + negative contract check; exit `0` only if both pass.
- `--limit <N>` and `--compact`: bound stdout so output never floods context.
- `--dry-run`: required for `reversible` and `irreversible` tiers; returns planned effects JSON without mutating state.
- Actionable errors: non-zero exit code with final stderr line `ERROR: <cause> | FIX: <next step>`.

## Safety Gate & Action Tiers

- **Safety scan (`safety_scan`) blocks:** symlinks, `..` paths, files `> 1 MiB`, `.env` / `.ssh` / key paths, `curl|sh`, `pip/npm/pacman install`, `sudo`, `rm -rf /`, `pkill -f`, `killall`, `--no-verify`, `os.system`, `eval`, `exec`, `ctypes`, `subprocess(..., shell=True)`, and network module imports when `allow_network` is `false`.
- **Action tiers:**
  - `read`: read-only inspection or verification.
  - `reversible`: mutates local state; `undo_supported` must be `true` and `--dry-run` is mandatory.
  - `irreversible`: destructive, external, or spend-capable; requires `--dry-run` and explicit owner go-ahead before execution.
