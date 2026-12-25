"""The answer in words: what the time and usage went into, what was lost, biggest first, and the fix for each."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import time

from .history import History, read
from .losses import Ledger, Loss, find
from .price import dollars, dollars_per_point, family


def measure(hours: float, until: float | None = None, session: str = '') -> dict:
    until = until or time.time()
    since = until - hours * 3600
    history = read(since, until)
    size = dollars_per_point(history.steps)  # from every session, before one is picked out
    if session:
        only = {name for name in history.sessions if history.root(name) == history.root(session)}
        history = History(history.sessions, [s for s in history.steps if s.session in only],
                          [m for m in history.messages if m.session in only], [c for c in history.calls if c.session in only])
    book, losses = find(history)
    return summary(book, losses, size, since, until)


def active_hours(book: Ledger) -> float:
    """Hours in which a piece of work moved, added up over all of them: pauses over five minutes do not count."""
    total = 0.0
    for sessions in book.trees.values():
        spans = sorted((s.start, s.end) for name in sessions for s in book.by_session[name])
        for (start, end), later in zip(spans, spans[1:] + [(float('inf'), 0)]):
            total += end - start if later[0] - start > 300 else min(end, later[0]) - start
    return total / 3600


def summary(book: Ledger, losses: list[Loss], size: float, since: float, until: float) -> dict:
    history = book.h
    spent = sum(dollars(s) for s in history.steps)
    hours = active_hours(book)
    models = Counter()
    for step in history.steps:
        models[family(step.model) or f'{step.provider}/{step.model}'] += dollars(step)
    rows = [{'cause': loss.cause, 'points': round(loss.dollars / size, 2), 'hours': round(loss.hours, 1), 'count': loss.count,
             'share': round(max(loss.dollars / spent if spent else 0, loss.hours / hours if hours else 0), 3), 'what': loss.what, 'fix': loss.fix,
             'worst': [{'session': history.title(name), 'id': name, 'points' if loss.dollars else 'hours': round(value / size if loss.dollars else value, 1)}
                       for name, value in loss.by.most_common(2)]} for loss in losses]
    rows.sort(key=lambda row: -row['share'])
    return {'from': int(since), 'to': int(until), 'sessions': len(book.trees), 'helpers': sum(history.is_helper(name) for name in book.by_session),
            'steps': len(history.steps), 'points': round(spent / size, 1), 'dollars_per_point': round(size, 1), 'active_hours': round(hours, 1),
            'per_1000_steps': round(1000 * spent / size / max(1, len(history.steps)), 2),
            'memory_cuts': sum(s.kind == 'compaction' for s in history.steps),
            'models': {name: round(value / size, 1) for name, value in models.most_common(6)},
            'lost_points': round(sum(row['points'] for row in rows), 1), 'losses': rows}


def _span(hours: float) -> str:
    return f'{hours:.0f} hours' if hours < 72 else f'{hours / 24:.0f} days'


def text(report: dict) -> str:
    out = [f"Last {_span((report['to'] - report['from']) / 3600)}, to {datetime.fromtimestamp(report['to']):%a %d %b %H:%M}: "
           f"{report['sessions']} pieces of work, {report['helpers']} helpers, {report['steps']:,} steps, {report['memory_cuts']} memory cuts.",
           f"Used {report['points']} points (1 point = 1% of the weekly Claude plan), {report['per_1000_steps']} per 1,000 steps. "
           + ', '.join(f'{name} {value}' for name, value in report['models'].items() if value),
           f"Lost about {report['lost_points']} of them. Biggest first (points and hours of a session):", '']
    if not report['losses']:
        out.append('Nothing measurable was lost.')
    for row in report['losses']:
        cost = ', '.join(part for part in (f"{row['points']} points" if row['points'] else '', f"{row['hours']} h" if row['hours'] else '') if part) or 'under 0.01 points'
        out += [f"- {row['cause']}: {cost}. {row['what'][:1].upper() + row['what'][1:]}.", f"  Fix: {row['fix']}."]
        worst = ', '.join(f"{w['session']} ({w.get('points', w.get('hours'))})" for w in row['worst'] if w.get('points') or w.get('hours'))
        if worst:
            out.append(f'  Most in: {worst}')
    return '\n'.join(out)


def line(report: dict) -> str:
    """One line for the start of a session: the biggest loss, its price, its fix."""
    if not report['losses'] or report['steps'] < 200:
        return ''
    top = report['losses'][0]
    cost = f"{top['points']} of {report['points']} points of the weekly plan" if top['points'] >= 0.05 else f"{top['hours']} hours"
    return (f"EFFICIENCY, last {_span((report['to'] - report['from']) / 3600)} (`fleet efficiency`): biggest loss was {top['cause']}, {cost}: "
            f"{top['what']}. Fix: {top['fix']}.")


def save_line(folder: Path, hours: float = 24) -> str:
    """Write the line where the plugin reads it, so no session waits for it."""
    report = measure(hours)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / 'efficiency.json'
    fresh = folder / f'.efficiency.{time.time_ns()}.tmp'
    fresh.write_text(json.dumps({'at': int(time.time()), 'line': line(report), 'report': report}) + '\n', encoding='utf-8')
    fresh.replace(target)
    return line(report)