"""What the command and the agent tool both call: hand a job in, follow it, stop everything, and read the measured numbers."""
from __future__ import annotations

import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

from . import entries
from .colab import Colab, ColabError
from .store import LIVE, Store

HARNESS = Path(__file__).resolve().parents[2] / 'harness.py'


def submit(root, kind=None, prompt='', inputs=(), out='.', options=None, model=None, name=None):
    """Check a job, put it in its model's line and make sure someone is working that line. Returns at once."""
    files = [Path(p).expanduser().resolve() for p in inputs]
    for path in files:
        if not path.is_file():
            raise ValueError(f'input file not found: {path}')
    model, entry = entries.pick(entries.load(root), kind, model, len(files), options or {})
    low, high = entries.takes(entry)
    if not low <= len(files) <= high:
        raise ValueError(f'{model} takes {low if low == high else f"{low} to {high}"} input files, got {len(files)}')
    if not prompt.strip() and entry.get('needs_prompt', True):
        raise ValueError(f'{entry["type"]} needs a prompt')
    name = name or ''
    if name and not re.fullmatch(r'[\w][\w .-]{0,80}', name):
        raise ValueError('name may only hold letters, numbers, spaces, dots, dashes and underscores')
    options = entries.options_for(model, entry, options or {})
    letters = len(prompt) + sum(len(v) for v in options.values() if isinstance(v, str))
    if letters > entry.get('longest', letters):
        raise ValueError(f'{model} reads at most {entry["longest"]} characters of prompt and options together, this is {letters}')
    folder = Path(out).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    store = Store(root)
    store.tidy()
    job = store.add({'type': entry['type'], 'model': model, 'prompt': prompt, 'options': options,
                     'out': str(folder), 'name': name, 'license': entry['license'], 'note': 'Waiting for a machine.'}, files)
    wake(root)
    return job


def wake(root):
    """Start a runner for every line with a job or a machine and nobody on it: a new one, one that gave up asking, one that died."""
    store = Store(root)
    for model in {j['model'] for j in store.all() if j['state'] in LIVE} | {m.stem for m in store.lines.glob('*.machine')}:
        with store.lock(f'{model}.door'):
            if not store.is_open(model) and not store.starting(model):
                store.set_starting(model)
                start_runner(root, model)


def start_runner(root, model):
    """A process of its own that outlives the caller: closing the app that asked must not orphan a machine that bills."""
    command = [sys.executable, str(HARNESS), '--state', str(root), 'make', 'run-line', model]
    log = Store(root).lines / f'{re.sub("[^A-Za-z0-9._-]", "_", model)}.log'
    if shutil.which('systemd-run') and os.environ.get('FLEET_MAKE_PLAIN') != '1':
        unit = f'fleet-make-line-{re.sub("[^a-z0-9]+", "-", model.lower())}-{time.time_ns()}'
        done = subprocess.run(['systemd-run', '--user', '--collect', '--quiet', f'--unit={unit}', f'--setenv=PATH={os.environ.get("PATH", "")}',
                               '-p', f'StandardOutput=append:{log}', '-p', f'StandardError=append:{log}', *command], capture_output=True, text=True)
        if done.returncode == 0:
            return
    with open(log, 'a', encoding='utf-8') as handle:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=handle, stderr=handle, start_new_session=True)


def wait(root, job_id, seconds, on_note=None):
    """Follow a job until it ends or the time is up."""
    store, until, last = Store(root), time.time() + seconds, None
    wake(root)
    while True:
        job = store.load(job_id)
        if on_note and job.get('note') and job['note'] != last:
            last = job['note']
            on_note(last)
        if job['state'] not in LIVE or time.time() >= until:
            return job
        time.sleep(min(1.0, max(until - time.time(), 0.05)))


def report(job):
    """One job in the few fields a caller needs."""
    out = {k: job[k] for k in ('id', 'type', 'state', 'model', 'where', 'gpu', 'how', 'files', 'details', 'license', 'seconds', 'units', 'error', 'note') if job.get(k) not in (None, '', [], {})}
    out['job'] = out.pop('id')
    if job['state'] == 'done' and 'seed' in job['options']:
        out['seed'] = job['options']['seed']  # hand it in again for the same result
    if job['state'] in LIVE:
        out['folder'] = job['out']
        out['next'] = f'Not finished yet. Call make again with only job="{job["id"]}" to keep waiting; do not hand the same job in twice.'
    return out


def overview(root):
    """What is in line, what is running, and any machine that may still be costing units."""
    store = Store(root)
    wake(root)
    jobs = [report(j) for j in store.all() if j['state'] in LIVE]
    machines = [{'model': m.stem, 'runner': 'working' if store.runner_alive(m.stem) else 'gone: run fleet make stop'} for m in store.lines.glob('*.machine')]
    book = entries.load(root)
    makes = {kind: {'about': entries.KINDS[kind], 'models': [about(name, book['models'][name]) for name in names]} for kind, names in book['defaults'].items()}
    return {'jobs': jobs, 'machines': machines, 'makes': makes}


def about(name, entry):
    """What a caller has to know about one model. The first model that fits the job is used, so most callers never name one."""
    out = {'model': name, 'input_files': entries.takes(entry), 'options': entry.get('options', {})}
    return {**out, **{k: entry[k] for k in ('good_at', 'tips', 'limits', 'choices', 'license') if k in entry}}


def stop(root):
    """Shut every machine this tool started, now, and drop what was in line. Machines the owner opened by hand are left alone."""
    store, colab = Store(root), Colab(Store(root).base)
    store.ask_stop()
    for job in store.all():
        if job['state'] == 'waiting':
            job.update(state='failed', error='Stopped before it ran.', note='')
            store.save(job)
    until = time.time() + 90
    while time.time() < until and any(store.runner_alive(flag.stem) for flag in store.lines.glob('*.open')):
        time.sleep(0.5)  # the runners shut their own machines down; what is left after that is stopped here
    stopped, left = [], []
    try:
        for seen in colab.sessions():
            if seen['name'].startswith('fleet-'):
                (stopped if colab.stop(seen['name'], seen['endpoint']) else left).append(seen['name'])
    except ColabError as exc:
        return {'stopped': stopped, 'could_not_check': str(exc)}
    if not left:
        for marker in store.lines.glob('*.machine'):
            if not store.runner_alive(marker.stem):
                marker.unlink(missing_ok=True)
    return {'stopped': stopped, 'still_on': left}


def numbers(root, month_units=None):
    """Measured only: what each kind of job really took, from the receipts of finished jobs on Colab."""
    store, rows = Store(root), []
    jobs = [r for r in store.receipts('jobs') if r.get('state') == 'done' and r.get('where') == 'Google Colab' and r.get('units') is not None]
    machines = store.receipts('machines')
    middle = lambda values: round(statistics.median(values), 3) if values else None  # noqa: E731
    for key in sorted({(r['type'], r['model'], r['gpu'].split(' ')[0]) for r in jobs}):
        mine = [r for r in jobs if (r['type'], r['model'], r['gpu'].split(' ')[0]) == key]
        warm = [r for r in mine if not r.get('first_on_machine')]
        ran = [m for m in machines if (m['type'], m['model'], m['gpu']) == key and m.get('startup')]
        row = {'type': key[0], 'model': key[1], 'gpu': key[2], 'results': len(mine), 'units_per_hour': middle([m['rate_per_hour'] for m in ran if m.get('rate_per_hour')]),
               'startup_s': middle([m['startup']['assigned_to_ready_s'] for m in ran]), 'work_s_each': middle([r['seconds']['work'] for r in mine]),
               'units_first': middle([r['units'] for r in mine if r.get('first_on_machine')]), 'units_each_after': middle([r['units'] for r in warm])}
        if month_units and row['units_each_after']:
            row['results_per_month'] = int(month_units / row['units_each_after'])
        rows.append(row)
    return rows
