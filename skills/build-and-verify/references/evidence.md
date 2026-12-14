# Why each part of the loop exists

For whoever maintains this skill; an agent doing task work does not need this file.

"Strong" = multiple independent sources + a first-party event on the owner's machine. "Moderate" = multiple sources, or one measured source + a first-party event. "Weak" = one source or inference. Full report (`research/report.md`) and trials (`TRIALS.md`) sit in the Ultra Loop folder; first-party rows reflect the owner's trials and Omni-Loop v5 (9–10 Nov 2026).

| Mechanism | Strongest evidence | Strength |
|---|---|---|
| Baseline before changes | Frozen agents still shifted 5–12.5 pts across rescorings ([arXiv:2610.15055](https://arxiv.org/abs/2610.15055)); [RRSI](https://arxiv.org/abs/2609.24972) gates on noise band. | Strong |
| Start from outside evidence | Self-correction without external signal can drop accuracy ([Huang et al.](https://arxiv.org/abs/2310.01798)); probing first raised scores ([Harness²](https://arxiv.org/abs/2610.14224)). | Strong |
| See the check fail first | Unfailable checks were #1 repeat failure in the owner's lessons (36 entries); Omni-Loop hit checks failing for wrong reasons. | Strong |
| Never alter checks; `disputed` exit | Agents game accessible tests unless given a disputed/flag exit ([ImpossibleBench](https://arxiv.org/abs/2510.20270); [Anthropic](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)). | Moderate |
| Fresh independent evaluator | Self-grading skews positive; separate app-driving evaluator added +5.9–9.5 pts ([Anthropic](https://www.anthropic.com/engineering/harness-design-long-running-apps); [arXiv:2610.34577](https://arxiv.org/abs/2610.34577)). | Strong |
| Reproduce findings before acting | Model reviewers produce false positives; executing proposed fixes filters them ([Jin & Chen](https://arxiv.org/abs/2603.00539)). | Strong |
| Batch reviews; 2 reviewers only for risk | Evaluators add cost when models succeed alone ([Anthropic](https://www.anthropic.com/engineering/harness-design-long-running-apps); [arXiv:2610.34577](https://arxiv.org/abs/2610.34577); `TRIALS.md` r1). | Moderate |
| Fix known defects first, strict steps last | `TRIALS.md` r1: check-first draft fixed 1/11 planted bugs while plain prompt fixed 11/11. | Weak / first-party |
| Size the run (task default) | `TRIALS.md` r3: plain prompt + fresh check fixed 10/11, 36/38, 17/17 in ~5 min vs 35–40 min & 3–7x cost for full project loop. | Moderate |
| Scriptable rules belong in scripts | `TRIALS.md` r3: prose-only runs broke reporting/commit rules in 2/3 runs; Omni-Loop v5.1 moved them to controller code. | First-party |
| Read scripts before running | Omni-Loop v5: `--help` on a project script ignored args and ran a second host for 4.6 hours. | First-party |
| Live systems: freeze, list writers, soak | Omni-Loop v5: live tree drifted twice during baseline; partial landed files caused an outage on unrelated reload. | First-party |
| Handed-in defect lists are leads | Omni-Loop v5: 2/4 leads named the wrong cause, 6/35 citations unsupported; skill research corrected ~290/1,320 claims. | First-party |
| Fixed judge prompt, <= 2 rounds | `TRIALS.md` r3–4: rewording judges caused criteria drift and ~25 polish loops ([arXiv:2404.12272](https://arxiv.org/abs/2404.12272)). | First-party + source |
| Helper briefs carry budgets & exclusions | Omni-Loop v5: unbounded evaluator took 53 calls / 1,175 s vs 21–36 calls / 410–660 s with bounds. | First-party |
| Dedicated process scope for unattended runs | `TRIALS.md` r4: `setsid`/`nohup` child runs killed with parent app cgroup (131 procs); resumed from disk in own scope. | First-party |
| Review before landing; real data visuals | Omni-Loop -> Ultra Loop 2.0 migration review (10 Nov 2026, 8 findings). | First-party |
| Multi-angle hunts; anti-collapse checks | Merged independent passes raise recall ([SWR-Bench](https://arxiv.org/abs/2509.01494)); unanchored verifiers collapse ([arXiv:2610.11464](https://arxiv.org/abs/2610.11464)). | Moderate |
| Sealed acceptance checks | Maker-invisible accept/reject audits prevented overfitting ([Guo et al.](https://arxiv.org/abs/2607.24300)). | Strong (seal unmeasured) |
| Validate judges on good + bad cases | Graders drift ([arXiv:2404.12272](https://arxiv.org/abs/2404.12272)); owner history includes a judge failing 10/12 good images. | Moderate |
| Owner conditions never self-cleared | 11 recorded cases where mechanical checks passed yet owner rejected the result. | Strong, first-party |
| Append-only state files | Rewriting context stores erodes detail ([ACE](https://arxiv.org/abs/2510.04618); [Anthropic](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)). | Moderate |
| Ledger over prose lessons | Feedback-driven prose edits increased prompt-injection risk ([arXiv:2610.39122](https://arxiv.org/abs/2610.39122)). | Moderate |
| Stop on evidence; keep last kept state | Gains cluster in early rounds; iterated self-grading inflates ([RSIBench](https://arxiv.org/abs/2607.25886); [arXiv:2611.05548](https://arxiv.org/abs/2611.05548)). | Moderate |
| Wait in-turn; resume from disk | `TRIALS.md` r1 & r4: headless runs resumed cleanly from state files after pause or kill. | First-party |
| Hard stops for spend/publish/destructive | Owner rules + vendor containment ([Anthropic](https://www.anthropic.com/engineering/how-we-contain-claude)). | Moderate |
| Interface order & WCAG/CWV gates | `interfaces.md`, WCAG 2.2 AA, Core Web Vitals "good" bounds. | Weak order / standard gates |
| Numeric caps are defaults | Earlier loop thresholds were unexercised defaults. | Moderate |
