# Fleet Multi-Agent Orchestration Rules

When executing swarms with Fleet v3.0.0:

1. **SOTA & Harness² First**: Read `GET /api/harness` or run `Harness²` recall before non-trivial implementation so known failure modes and SOTA patterns guide the workplan.
2. **Clear Rank Ownership**:
   - Assign distinct file ownership and isolated worktrees (`share` / `branch`) to Knights.
   - Keep Scouts read-only (`inherit`) and route independent end-state verification through Sentinels.
   - Post actionable `@mention` handoffs (`[done]`, `[verified]`, `[blocked]`) rather than empty acknowledgments.
3. **Checkpoint & Plan Discipline**: Track workstreams and gates in `plan.json` with ETag conflict protection and capture checkpoints before risky refactors or merges.
4. **Loopback & Input Safety**: Never disable `Host`/`Origin` loopback validation, use array-arg process invocation (`execFile`), and never store secrets or unredacted user home paths in repo code or board digests.
5. **Cross-Harness Parity**: Keep skills, rules, and Swarm upstream baselines synced across Antigravity, Claude Code, Codex, and OpenCode using `fleet setup` (`scripts/install.py`) or `./install.sh --all-harnesses`.
