# Agent and harness architecture

Condensed from Anthropic, Google DeepMind, and AI Engineer Code Summit 2026 engineering talks (Lauren Tan, Philipp Schmid, Ankit Mathur, Yacine Mahdid). Check primary sources before relying on details that change fast.

## Defaults: minimal harness and batched execution

- Start with the simplest thing that works: one prompt or a deterministic workflow (chain, route, parallel check, evaluate and revise) before an autonomous loop.
- Prefer fewer, composable execution tools (shell / Code Mode `exec(code)` with typed MCP schemas) over dozens of single-action file or API tools. On multi-file edits or multi-call workflows, batch the operations in one script so intermediate results stay in program memory and only a compact summary enters context.
- Keep the capabilities a shell alone lacks: a real media viewer for images/screenshots and background process handles with log files for long-running commands.
- Measure **turns, tokens, prompt-cache hit rate, and cost per solved task** alongside pass rate. Stronger models can mask bloated harnesses by spending extra turns working around them. Re-test and subtract obsolete rules and tools whenever the underlying model upgrades.
- Reliability comes from the harness: typed contracts, observable actions, permission boundaries, sandboxing, and recovery. Prose instructions alone enforce nothing.

## Stay locally in distribution (long-horizon runs)

- Context is a finite attention budget. Keep always-on rules short, load skills on demand, compact long trajectories at clean boundaries, and externalize large raw inputs (logs, transcripts, high-frequency telemetry, large docs) into files or databases that code slices on demand.
- Preprocess raw domain streams with deterministic tools (segment, extract features, normalize) or invoke specialist models (transcription, vision/segmentation, calibrated decision classifiers) as callable tools under an orchestrator rather than dumping raw blobs into an LLM prompt.
- Use fresh-context workers for narrow sub-tasks even when stages run sequentially so earlier noise does not poison later steps.
- Acceptance contracts default to failing, with explicit fixed stages that let long runs persist and backtrack cleanly to an earlier stage when a check fails.

## Branchable worlds and sandbox integrity

- When testing competing hypotheses or investigating incidents, assemble the shared reproduction or timeline once, then fork **isolated copies of the full working state** (code worktree, copy-on-write DB or isolated fixture copy, workspace notes/scripts, and provisional branch-local memory) so each branch can be wrong independently without touching production.
- Enforce tool, file, network, and credential boundaries in the host proxy and sandbox — never inside prompts and never by putting secrets into a code-execution sandbox.
- Before trusting a benchmark or verifier score, audit what the agent could actually reach (git history, network access, mutable tests or graders). Separate planner, builder, and an adversarial evaluator so cooperative agents cannot rubber-stamp faulty work; tie checks to the actual delivered output rather than disconnected check counts ("verification hell").

## Outer loop: traces, outcomes, and memory layers

- Pair step-level execution traces (inputs, tool calls, decisions) with real downstream outcomes, including delayed human or production review.
- Diagnose defects from **output + trace together** to distinguish a missing capability/tool from missing domain context. Repair the harness, tools, and supplied context (L1 active context, L2 external working state, L3 persistent files/skills) before touching model weights (L0), and keep a locked rollback anchor.
- Keep exploratory findings provisional until verified or consolidated offline (resolving contradictions and dropping stale notes) before writing to shared memory.
