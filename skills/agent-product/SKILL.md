---
name: agent-product
description: Design, build, or review employee-facing business applications and AI agents with simple interfaces, capable underlying workflows, shared learning, and verifiable production behavior.
---

# Agent-native product

## Direction

- Each employee gets a proactive agent that knows their work and moves it forward, not one more tool to operate.
- Digital work runs as agentic, real-time execution by default. A person steps in where authority, judgment or the effect requires it, and that step has a friendly screen.
- Nobody needs AI or technical knowledge to use it. No jargon: say what happened, what is needed and what comes next.
- A shared library of skills and tools that people and agents improve, so one person's lesson helps the rest.

## Design from the real job

Start from the employee's job, source systems, exceptions, authority and desired outcome. Observe current workflows; do not assume the existing process or interface is the right one. Keep visible choices to what the person must decide, understand, approve or correct. Show progress, evidence, next action and recovery where they matter, and disclose configuration progressively. Use familiar wording, accessible names for icons, keyboard operation, contrast, reduced motion and responsive layouts. Choose established components for a concrete need and fit them to one design system (`house-frontend`).

For an agent that works proactively, start from these and adapt to the job: a plan the person approves before it starts; one activity view split into "needs you" and "done", where each "needs you" item says why and carries its choices; an editable list of routines; and confirmation before it sends, submits or books anything.

## Run it responsibly

Give agents scoped tools, context, durable state and clear stop, retry and escalation behaviour. Define actions, keys and permissions in the host/server proxy — never inside a code-execution sandbox; prefer typed tool schemas chained inside one sandboxed code/script call over noisy multi-turn tool loops. Preprocess raw telemetry, documents or media through deterministic domain tools or specialist models before passing compact summaries to the LLM. Pair execution traces with delayed human/production review outcomes so recurring misses turn into better tools or domain context first. Require human review where the user's authority or the effect requires it, and do not claim autonomy when a person must finish a step. Measure task outcomes, quality, latency, turns and cost per successful outcome from observed data, and label projections and missing data. Evaluate with realistic synthetic scenarios and real integration checks, and record limits.

## Shared library

Each shared skill, tool, agent specification or lesson has an owner, version, provenance, tests, permissions and a rollback path. Agents may propose improvements; promotion follows the organisation's review and authorisation policy. Never expose one employee's private context to another in order to share a lesson. Use scoped memory (`memory-and-improvement`) when configured.

See `references/principles.md` for source-backed architecture and implementation checks.
