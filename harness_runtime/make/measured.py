"""What each kind of job really took, from the receipts of finished jobs on Colab. Nothing here is estimated."""
from __future__ import annotations

import re
import statistics

from .store import Store


def middle(values, digits=3):
    values = [v for v in values if v is not None]
    return round(statistics.median(values), digits) if values else None


def card_of(gpu, memory):
    """An A100 has 40 or 80 GB at random, and the two cost and work differently."""
    return f'{gpu} {memory:.0f}GB' if gpu == 'A100' and memory else gpu


def job_card(row):
    found = re.match(r'(\S+) \(.*, (\d+) GB\)', row['gpu'])
    return card_of(found[1], int(found[2])) if found else row['gpu']


def numbers(root, month_units=None):
    store, rows = Store(root), []
    jobs = [r for r in store.receipts('jobs') if r.get('state') == 'done' and r.get('where') == 'Google Colab' and r.get('units') is not None]
    machines = [m for m in store.receipts('machines') if m.get('startup')]
    for key in sorted({(r['type'], r['model'], job_card(r)) for r in jobs}):
        mine = [r for r in jobs if (r['type'], r['model'], job_card(r)) == key]
        after = [r['units'] for r in mine if not r.get('first_on_machine')]
        ran = [m for m in machines if (m['type'], m['model'], card_of(m['gpu'], round(m['vram_gb']))) == key]
        row = {'type': key[0], 'model': key[1], 'gpu': key[2], 'results': len(mine), 'units_per_hour': middle([m['rate_per_hour'] for m in ran]),
               'startup_s': middle([m['startup']['assigned_to_ready_s'] for m in ran], 1), 'work_s_each': middle([r['seconds']['work'] for r in mine], 1),
               'units_first': middle([r['units'] for r in mine if r.get('first_on_machine')], 4), 'units_each_after': middle(after, 4)}
        if month_units and after and statistics.median(after):
            row['results_per_month'] = int(month_units / statistics.median(after))
        rows.append(row)
    return rows
