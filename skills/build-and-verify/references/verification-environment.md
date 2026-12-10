# Agent environment and trust pyramid

Adapted from Lauren Tan's AI Engineer Code Summit 2026 talk ("All Code Is Slop (Except Mine)") and MIT-licensed `pstack` (`cursor/plugins`, commit `aa9d1dfec8a1e0a24e6cd71fb4f85d8ce66e75cb`).

High throughput without quality degradation comes from investing in the repository and verification environment so agents write good code by default and check it themselves.

## 1. The inverse trust pyramid

Move recurring corrections as high up this ladder as works. Higher layers enforce once for every future change; lower layers cost more and break silently.

1. **Codebase and API design (highest leverage).** Remove error-prone choices instead of warning against them. APIs that require nuance to use well (e.g., unconstrained `useEffect` in product code, ad-hoc timers bridging architectural layers) produce recurring bugs: confine them to vetted framework primitives and expose safer abstractions. Use **directory and file naming as context** (e.g., explicit `renderer/` vs `main/` or `client/` vs `server/` with shared types in `shared/`, or `*.hot.ts` for zero-allocation hot paths) backed by import-boundary checks.
2. **Static analysis and deterministic checks.** Enforce what the architecture still allows with types, compilers, dependency-graph rules, lints, tests, and CI. Write **lint diagnostics that name the root cause and the supported replacement** so the agent sees the exact fix at the moment of violation. If a legacy pattern is widespread, fail CI on net-new occurrences while migrating old ones.
3. **Verification (runtime, property, and formal).** Drive the real running artifact and check critical state-machine or algorithm invariants (sections 3 and 4 below).
4. **Prose (smallest layer).** Rules, skills, and `AGENTS.md` belong only to irreducible judgment calls. Once code or a check enforces a rule, **delete the prose**. Never leave duplicate prose beside an active check.
5. **Human review (most expensive).** Shrinks to reviewing verification artifacts (screenshots, recordings, statecharts) and product intent.

## 2. Code is memory (gardening and anti-contagion)

The repository is one of the largest inputs every agent sees. One expedient workaround (such as a zero-delay `setTimeout` with a justifying comment) looks like the house pattern and gets copied across the codebase.

- **Subtract before you add; migrate and delete in one wave.** Delete dead paths, obsolete workarounds, and legacy APIs alongside the replacement so future agents copy only the right pattern.
- **Comments are liabilities; skip unsolicited Markdown.** Do not write narration comments, workaround justifications, or unrequested `.md` files. Comments go stale and enforce nothing. Keep a comment only for a non-obvious external constraint the code cannot enforce; turn internal constraints ("must stay in sync", "do not remove") into types, assertions, lints, or tests.
- **Correcting a repeated mistake (2x in a repo).** Run `fleet audit .` to baseline weeds, suppressions, and prose bloat. Fix the mistake class at the highest pyramid level that works, prove the new check fails on a real past violation, weed old copies, and drop any replaced prose. For cross-repo harness checks, use `fleet lessons promote N "target: check" --level architecture|static|verification|hook`.
- **Attack the premise.** When two or more fixes sharing one assumption fail the same gate, stop patching: write down the shared assumption and test it directly before writing another fix.

## 3. Project-local runtime verification kit (feature map + driver)

Give agents a reusable way to run and exercise the real app instead of rediscovering commands every session:

- **Launch:** exact command from an empty data directory to a *usable* state (migrations and seed data included, not just a listening port) on an isolated port/data dir.
- **Doctor:** one read-only pre-flight check (process alive, expected build/version, port owned by this run, auth valid). Run before the first drive and after any failure.
- **Reusable CLI driver:** thin testable CLI/script driving stable handles (ARIA roles and accessible names, CLI flags, routes — not fragile CSS paths or coordinates).
- **Feature map (`features/README.md` + one file per user-facing feature):** user-POV index giving owner and agent a shared vocabulary. Each feature file uses four sections: `Sub-features`, `How to get to it (user POV)`, `Driving it`, and `Gotchas`.
- **Proof and cleanup:** capture action, resulting state, and read-back persistence (never a toast/status alone). Store proof artifacts where cleanup never deletes them; tear down only processes and temp dirs started by this run.
- **Keep the map honest:** separate **doc drift** (update the map), **harness gap** (fix the driver), and **product bug** (report/fix separately — never weaken the map to paper over a broken feature).

## 4. Formal and property-based verification

When example tests miss rare interleavings or edge cases (concurrency, retries, cross-device/protocol state machines, parsers, custom virtualization/layout algorithms):

- **Model checking (e.g., TLA+):** check invariants across reachable states; render a user-POV **statechart** (Mermaid transition graph) so the owner can verify intended behavior alongside screenshots and videos.
- **Proofs and property testing (Lean, Hypothesis, fast-check, proptest, Bombadil for UIs):** check algorithm properties or fuzz UI state transitions against expected invariants.
- **Discipline:** tie model names directly to real code paths, prove each property fails on a planted broken variant, record covered files and sync commit so drift is obvious, and report counterexamples in plain product terms.

## 5. Foundations before automation

Tighten the single-agent inner loop (architecture, lints, cleanup, verification) before scaling parallel swarms or autonomous release/repair loops. Automating a noisy inner loop multiplies defects and repair cost. Track **user-experienced metrics** (startup time, interaction latency, error rates) alongside commit volume and revert rate.

## 6. Anti-slop code, architecture, lint rollout, and clarification

Condensed from MIT-licensed `cursor/plugins` `cursor-team-kit` (`deslop`, `thermo-nuclear-code-quality-review`, commit `2b8ae2ee306f823d54879d3da7f8496b73c31d5d`), MIT-licensed `mattpocock/skills` (`improve-codebase-architecture`, `codebase-design`, `grilling`, commit `de544d8daf3a6da0c6e55fee8b0c136bef0b1b8e`), and Apache-2.0 `cloudflare/oxlint-config` (`migrate-oxlint-config`, commit `4dd1bb82e63eac925f31917f22d09a8650b26bd5`).

- **Diff deslop before review:** strip narration comments, abnormal defensive `try/catch` blocks on trusted internal paths, `: any` / `as any` type bypasses, and deep nesting where early returns are clearer.
- **Thermo-nuclear maintainability ("code judo"):** do not accept working code that makes the surrounding codebase uglier. Search for reframings that delete whole branches, modes, or wrapper layers; flag unjustified file growth past **1,000 lines**, ad-hoc spaghetti conditionals in shared flows, feature logic leaking into canonical modules, and non-atomic partial updates.
- **Deep modules vs shallow pass-throughs:** scope architectural refactors to recent git-churn hot spots (`git log`) rather than cold code. Prefer **deep modules** (substantial behavior behind a small, clear interface) over shallow pass-through wrappers. Apply the **deletion test** (if deleting a wrapper shrinks complexity instead of scattering it across callers, delete it), treat **one adapter as a hypothetical seam and two as a real seam**, and keep **the interface as the test surface** (accept dependencies, return values).
- **One-rule-per-commit lint migration:** when tightening lint rules on an existing repo (e.g., adopting Oxlint or stricter ESLint/Ruff/Selene presets), commit one passing baseline with temporary per-rule disables first, then enable and fix **one rule per commit** (recording a scoped reason for any rule kept off).
- **Frontier grilling for open designs:** when the user asks to stress-test a plan or an open design has branching choices, look up all verifiable facts yourself first, then batch the unblocked decision frontier into one numbered round where each question carries a recommended default answerable with "yes".
