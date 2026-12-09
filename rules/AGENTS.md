# Fleet Multi-Agent Orchestration Rules

Before any answer or handoff, question it yourself: name its point in one line, check its evidence, cut what does not matter. Add one short line on anything assumed or unverified. Keep the user's edits as a lesson note. For things going to other people, ask once at most, with it ready.

When executing swarms with Fleet across Antigravity, Claude Code/Desktop, Codex, or OpenCode:

1. **Recall & SOTA First**: Check `SessionStart` context (`decisions.md`, `top-lessons.md`), query `memory_recall` / `harness_context`, or read `GET /api/harness` before editing shared subsystems so known failure modes and current patterns guide the plan.
2. **Dynamic Sizing & Clear Rank Ownership**:
   - Size the squad to the task: single agent for 1-file fixes; **Scout** + **Architect** + isolated worktree **Knights** (`share` / `branch` / `worktree`) + cold **Sentinel** (`verifier`) for parallel or high-stakes work.
   - Keep Scouts read-only (`inherit`) and route independent end-state verification through Sentinels who did not write the code.
   - Quote the original ask word for word in every worker brief, with the proof to bring back and the lines of `fleet lessons` that apply. A `[done]` without proof does not count. The lead checks it against the ask, and escalates a worker that stalls twice with its notes instead of sending the same brief again.
   - Post actionable `@mention` handoffs (`[done]`, `[verified]`, `[blocked]`) rather than empty acknowledgments.
3. **Checkpoint, Stop Gate & Self-Improvement**: Track multi-step contracts in `.harness/contract.json` or `plan.json` and capture checkpoints before risky refactors or merges. When the run ends, review it once: what was meant, what happened, why the gap, what changes; record durable lessons with `fleet lessons` (or `lessons_record` MCP) so `2x` repeats feed `fleet evolve` automatically and `3x` repeats trigger code-check promotion.
4. **Loopback & Input Safety**: Never disable `Host`/`Origin` loopback validation, use array-arg process invocation (`execFile`), and never store secrets or unredacted user home paths in repo code or board digests.
5. **Cross-Harness Parity**: Keep rules, skills, hooks, agents, and Swarm upstream baselines synced across Antigravity, Claude Desktop/Code, Codex, and OpenCode using `fleet setup` (`scripts/install.py`).
