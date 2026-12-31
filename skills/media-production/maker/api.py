"""Hand a job in, follow it, see what is going on, and stop everything."""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import entries, handin
from .colab import Colab
from .store import LIVE, Store
from .turns import Turns, read, settle

HARNESS = Path(__file__).resolve().parents[3] / 'harness.py'
STOP_S = 90  # how long `stop` waits for the runners to shut their own machines down


def submit(root, kind=None, prompt='', inputs=(), out='.', options=None, model=None, name=None):
    """Check a job, put it in its model's line and make sure someone is working that line. Returns at once."""
    store = Store(root)
    if store.held('stopping'):
        raise ValueError('fleet make stop is at work. Hand the job in again in a minute.')
    files, book, given = [Path(p).expanduser().resolve() for p in inputs], entries.load(root), options or {}
    first, entry = entries.pick(book, kind, model, len(files), given)
    options, folder, name = handin.check(first, entry, prompt, files, out, given, name)
    others = [] if model else next_best(book, first, entry, (prompt, files, out, given, name))
    store.tidy()
    job = store.add({'type': entry['type'], 'model': first, 'prompt': prompt, 'options': options, 'others': others,
                     'out': str(folder), 'name': name, 'license': entry['license'], 'note': 'Waiting for a machine.'}, files)
    wake(root)
    return job


def next_best(book, first, entry, job):
    """The other models that could do this job if no machine can be had for the first: those further down the list with a card, or this computer, still to try."""
    found, names, tried = [], book['defaults'][entry['type']], set(entries.gpus_for(entry))
    for name in names[names.index(first) + 1:]:
        other = book['models'][name]
        if other.get('english_only') and any(c.isalpha() and not c.isascii() for c in job[0]):
            continue
        if other.get('local') or set(entries.gpus_for(other)) - tried:
            with contextlib.suppress(ValueError):  # it does not take these files or options
                found.append({'model': name, 'options': handin.check(name, other, *job)[0], 'license': other['license']})
                tried |= set(entries.gpus_for(other))
    return found


def wake(root):
    """Start a runner for every line with a job or a machine and nobody on it: a new one, one that gave up asking, one that died."""
    store = Store(root)
    for model in {j['model'] for j in store.live()} | {m.stem for m in store.lines.glob('*.machine')}:
        with store.lock(f'{model}.door'):
            if not store.is_open(model) and not store.starting(model):
                store.set_starting(model)
                start_runner(root, model)


def start_runner(root, model):
    """A process of its own that outlives the caller: closing the app that asked must not orphan a machine that bills."""
    command = [sys.executable, str(HARNESS), 'make', 'run-line', model]
    log = Store(root).lines / f'{re.sub("[^A-Za-z0-9._-]", "_", model)}.log'
    if shutil.which('systemd-run') and os.environ.get('FLEET_MAKE_PLAIN') != '1':
        unit = f'fleet-make-line-{re.sub("[^a-z0-9]+", "-", model.lower())}-{time.time_ns()}'
        # When it is told to end, only the runner hears it, and it gets the time that shutting a rented machine down takes.
        done = subprocess.run(['systemd-run', '--user', '--collect', '--quiet', f'--unit={unit}', f'--setenv=PATH={os.environ.get("PATH", "")}',
                               f'--setenv=HARNESS_HOME={root}', '-p', 'KillMode=mixed', '-p', 'TimeoutStopSec=90',
                               '-p', f'StandardOutput=append:{log}', '-p', f'StandardError=append:{log}', *command], capture_output=True, text=True)
        if done.returncode == 0:
            return
    with open(log, 'a', encoding='utf-8') as handle:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=handle, stderr=handle, start_new_session=True, env={**os.environ, 'HARNESS_HOME': str(root)})


def wait(root, job_id, seconds, on_note=None):
    """Follow a job until it ends or the time is up. A line that nobody works any more is started again."""
    store, until, last = Store(root), time.time() + seconds, None
    while True:
        job = store.load(job_id)
        if on_note and job.get('note') and job['note'] != last:
            last = job['note']
            on_note(last)
        if job['state'] not in LIVE:
            return job
        if not store.is_open(job['model']):
            wake(root)
        if time.time() >= until:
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
    jobs = [report(j) for j in store.live()]
    machines = [{'model': m.stem, 'gpu': read(m).get('gpu'), 'runner': 'working' if store.runner_alive(m.stem) else 'starting again, to shut it down'}
                for m in store.lines.glob('*.machine')]
    book = entries.load(root)
    makes = {kind: {'about': entries.KINDS[kind], 'models': [about(name, book['models'][name]) for name in names]} for kind, names in book['defaults'].items()}
    return {'jobs': jobs, 'machines': machines, 'makes': makes}


def about(name, entry):
    """What a caller has to know about one model. The first model that fits the job is used, so most callers never name one."""
    out = {'model': name, 'input_files': entries.takes(entry), 'options': entry.get('options', {})}
    return {**out, **{k: entry[k] for k in ('good_at', 'tips', 'limits', 'choices', 'license') if k in entry}}


def stop(root):
    """Shut every machine this tool started, now, and drop what was in line. Machines the owner opened by hand are left alone."""
    store = Store(root)
    markers = lambda: {m.stem: read(m) for m in store.lines.glob('*.machine')}  # noqa: E731
    busy = lambda: sorted(flag.stem for flag in store.lines.glob('*.open') if store.runner_alive(flag.stem))  # noqa: E731
    with store.lock('stopping'):
        before, asked = markers(), time.time()
        with store.lock('moving'):
            store.ask_stop()
            for job in store.live():
                if job['state'] == 'waiting':
                    job.update(state='failed', error='Stopped before it ran.', note='')
                    store.save(job)
        until = time.time() + STOP_S
        while time.time() < until and busy():
            time.sleep(0.5)  # the runners shut their own machines down; what is left after that is stopped here
        for model in markers():
            if not store.runner_alive(model):
                settle(Turns(store, model), Colab(store.base))
        for job in store.live():
            if job['submitted'] <= asked and not store.runner_alive(job['model']):
                job.update(state='failed', error='Stopped before it ran.', note='')
                store.save(job)
        left = markers()
    out = {'stopped': sorted(m.get('name', '') for model, m in before.items() if model not in left)}
    if left:
        out['not_confirmed'] = {model: 'Google has not said yet whether it gave this machine' if not m.get('endpoint') else 'Google did not confirm that it is off'
                                for model, m in left.items()}
    if busy():
        out['still_busy'] = busy()
    if left or busy():
        out['next'] = 'Run fleet make stop again in five minutes. A machine that still comes is shut down at once, and one that nobody uses gives itself back.'
    return out
