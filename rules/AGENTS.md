# Fleet Multi-Agent Orchestration Rules

Before any answer or handoff, question it yourself: name its point in one line, check its evidence, cut what does not matter. Add one short line on anything assumed or unverified. Keep the user's edits as a lesson note. For things going to other people, ask once at most, with it ready.

When executing swarms with Fleet:

1. **SOTA & Harness² First**: Read `GET /api/harness` or run `Harness²` recall before non-trivial implementation so known failure modes and SOTA patterns guide the workplan.
2. **Clear Rank Ownership**:
   - Assign distinct file ownership and isolated worktrees (`share` / `branch`) to Knights.
   - Keep Scouts read-only (`inherit`) and route independent end-state verification through Sentinels.
   - Quote the original ask word for word in every worker brief, with the proof to bring back and the lines of `fleet lessons` that apply. A `[done]` without proof does not count. The lead checks it against the ask, and escalates a worker that stalls twice with its notes instead of sending the same brief again.
   - Post actionable `@mention` handoffs (`[done]`, `[verified]`, `[blocked]`) rather than empty acknowledgments.
3. **Checkpoint & Plan Discipline**: Track workstreams and gates in `plan.json` with ETag conflict protection and capture checkpoints before risky refactors or merges. When the run ends, review it once: what was meant, what happened, why the gap, what changes; keep a real lesson with `fleet lessons`.
4. **Loopback & Input Safety**: Never disable `Host`/`Origin` loopback validation, use array-arg process invocation (`execFile`), and never store secrets or unredacted user home paths in repo code or board digests.
5. **Cross-Harness Parity**: Keep skills, rules, and Swarm upstream baselines synced across Antigravity, Claude Code, Codex, and OpenCode using `fleet setup` (`scripts/install.py`) or `./install.sh --all-harnesses`.
