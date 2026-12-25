"""What a step costs, in points: 1 point is 1% of the weekly Claude plan.

The plan's own meter moves with the list price of what is used, so the price table gives the weights and the meter
readings inside the history give the size of one point.
"""
from __future__ import annotations

from .history import Step

# USD per million tokens: fresh input, output, cache read, cache write (list prices, checked 2026-12-24)
PRICES = {'opus': (4, 20, .2, 5), 'sonnet': (2, 10, .1, 2.5), 'haiku': (.1, .5, .01, .125)}
HAIKU_LONG = 5  # Haiku costs five times as much once a request passes 100K tokens
DOLLARS_PER_POINT = 45.6  # measured Dec 22 to 24 2026 over nine 10% stretches; used when a window has too few readings


def family(model: str) -> str:
    return next((name for name in PRICES if name in model.lower()), '')


def dollars(step: Step, model: str = '') -> float:
    """List price of the step, or of the same step on another model."""
    name = family(model or step.model)
    if not name or step.provider != 'claude-agent':
        return 0.0
    fresh, output, read, write = PRICES[name]
    factor = HAIKU_LONG if name == 'haiku' and step.context > 100_000 else 1
    return factor * (step.fresh * fresh + step.output * output + step.cache_read * read + step.cache_write * write) / 1e6


def carried(step_model: str, tokens: float, steps: float) -> float:
    """What it costs to write tokens into a session once and carry them through the steps that follow."""
    _, _, read, write = PRICES.get(family(step_model), PRICES['sonnet'])
    return tokens * (write + read * steps) / 1e6


def dollars_per_point(steps: list[Step]) -> float:
    """Dollars per 1% of the plan, from the longest stretch in which the plan's meter rose by at least 5%."""
    best, spent, first, low = (0.0, DOLLARS_PER_POINT), 0.0, 0.0, None
    for step in steps:
        spent += dollars(step)
        if step.plan_used is None:
            continue
        if low is None or step.plan_used < low:  # start of the data, or the week was reset
            low, first = step.plan_used, spent
            continue
        rise = (step.plan_used - low) * 100
        if rise >= 5 and rise > best[0]:
            best = (rise, (spent - first) / rise)
    return best[1]