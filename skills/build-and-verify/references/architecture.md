# Agent and harness architecture

Condensed from current Anthropic and Google DeepMind guidance. Check the primary sources before relying on a detail that may have changed.

## Defaults

- Start with the simplest thing that works: one prompt or a deterministic workflow (chain, route, parallel check, evaluate and revise) before an autonomous loop.
- Context is a finite budget. Keep always-on rules short, load skills on demand, pass structured state between phases instead of raw logs.
- Reliability comes from the harness: tool contracts, observable actions, permission boundaries, sandboxing and recovery. Instructions alone enforce nothing.
- Prefer a thin CLI over loading a large tool schema into every session.

## Long-running work

- A first pass sets up state (repository, run scripts, a structured contract file); later passes advance bounded slices with git checkpoints.
- Acceptance contracts default to failing. Each item names an executable check and flips only on observed output.
- Separate planner, builder and evaluator. The evaluator gets the bar and the artifact, not the builder's reasoning, and does not edit.

## Agent products

- MCP for tools and data, agent-to-agent protocols for delegation, typed lifecycle events for the UI.
- Measure outcomes, quality, latency and cost per successful result from observed data.
