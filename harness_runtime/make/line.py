"""The runner for one model's line: get a machine, feed it every waiting job, hand the files back, shut the machine down."""
from __future__ import annotations

import json
import re
import secrets
import shutil
import signal
import time
from pathlib import Path

from . import entries
from .colab import Colab, ColabError
from .machines import ColabMachine, LocalMachine
from .store import Store, now

SETTINGS = {
    'linger_s': 60,        # keep the machine this long after the last job, so the next one finds the model loaded
    'retry_s': 90,         # ask Google again this often while a job waits in line
    'give_up_s': 10800,    # stop asking after this long; the job keeps its place for the next fleet make
    'machine_max_s': 14400,  # no machine lives longer than this, whatever happens
    'keep_free_gb': 16,    # memory a job on this computer must leave alone
    'cpus': '',            # cores a job on this computer may use, like 8-31
    'weights_from': 'hf',  # hf or drive
    'comfy': 'v0.50.0',    # the ComfyUI version every graph here was checked against
}
WHY = {'busy': 'none free', 'refused': 'not available to this account', 'error': 'Google returned an error'}


def clock(when=None):
    return time.strftime('%H:%M', time.localtime(when))


def free_gb():
    """Memory this computer could give to a job right now."""
    try:
        text = Path('/proc/meminfo').read_text(encoding='ascii')
        return int(re.search(r'MemAvailable:\s+(\d+)', text).group(1)) / 1048576
    except (OSError, AttributeError):
        return 0.0


def stop_cleanly(*_):
    raise SystemExit(143)  # runs every finally on the way out, so the machine is shut down


class Line:
    def __init__(self, root, model):
        self.store = Store(root)
        book = entries.load(root)
        self.model, self.entry = entries.pick(book, model=model)
        self.settings = {**SETTINGS, **book['settings']}
        self.colab = Colab(self.store.base)
        self.marker = self.store.lines / f'{model}.machine'
        self.began = time.time()

    # -- the line -----------------------------------------------------------------
    def run(self):
        signal.signal(signal.SIGTERM, stop_cleanly)
        while True:
            with self.store.lock(f'{self.model}.run', wait=False) as mine:
                if mine:
                    return self.serve()
            if self.store.is_open(self.model):
                return  # several jobs handed in at once start several runners; the one with the line sees them all
            time.sleep(0.2)

    def serve(self):
        self.store.set_open(self.model, True)
        try:
            self.recover()
            since = time.time()
            while not self.leave():
                machine, tried = self.find()
                if machine:
                    self.work(machine, tried)
                    since = time.time()
                    continue
                more = time.time() - since < self.settings['give_up_s']
                self.tell(self.store.in_line(self.model), 'In line. ' + '. '.join(tried) + '. ' + (
                    f'Asking again at {clock(time.time() + self.settings["retry_s"])}.' if more else
                    'Stopped asking for now; the next fleet make takes it up again.'))
                if not more or self.stopped_while_waiting():
                    return
        finally:
            self.store.set_open(self.model, False)

    def stopped_while_waiting(self):
        until = time.time() + self.settings['retry_s']
        while time.time() < until:
            if self.store.stop_asked(self.began):
                return True
            time.sleep(min(2, self.settings['retry_s']))
        return False

    def leave(self):
        """Close the line only if nothing is waiting, under the same lock a new job takes to knock."""
        with self.store.lock(f'{self.model}.door'):
            if self.store.in_line(self.model):
                return False
            self.store.set_open(self.model, False)
            return True

    def recover(self):
        """A runner that died leaves a machine billing and jobs marked running. Stop the one, put the others back in line."""
        try:
            left = json.loads(self.marker.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            left = None
        if left and self.colab.stop(left['name'], left.get('endpoint')):
            self.marker.unlink(missing_ok=True)
        self.put_back(self.store.in_line(self.model, ('running',)), 'the last run was cut off')

    def put_back(self, jobs, why):
        for job in jobs:
            job['tries'] += 1
            if job['tries'] >= 2:
                self.fail(job, f'{why}, twice')
            else:
                job.update(state='waiting', note=f'Back in line: {why}.')
                self.store.save(job)

    def tell(self, jobs, note, **more):
        for job in jobs:
            job.update(note=note, **more)
            self.store.save(job)

    def fail(self, job, error, **more):
        job.update(state='failed', error=error, note='', finished=now(), **more)
        self.store.save(job)
        self.store.receipt('jobs', {k: job.get(k) for k in ('id', 'type', 'model', 'where', 'gpu', 'submitted', 'finished', 'state', 'error')})

    # -- finding a machine --------------------------------------------------------
    def find(self):
        """The big card, then a smaller one the model fits on, then this computer. Returns the machine and what was tried."""
        tried = []
        for gpu in entries.gpus_for(self.entry):
            self.tell(self.store.in_line(self.model), f'Asking Google Colab for a {gpu}.')
            name = f'fleet-{re.sub("[^a-z0-9]+", "-", self.model.lower())}-{secrets.token_hex(3)}'
            machine = ColabMachine(self.store.lines / name, self.colab, name, gpu)
            try:
                with self.store.lock('ask-colab'):  # one at a time, so the rate before and after belongs to this machine
                    if self.store.taken(gpu, self.settings['retry_s'] * 2 / 3):
                        raise ColabError('busy', '')
                    self.marker.write_text(json.dumps({'name': name}), encoding='utf-8')
                    machine.open(high_mem=self.entry.get('high_mem', False))
                self.marker.write_text(json.dumps({'name': name, 'endpoint': machine.endpoint}), encoding='utf-8')
            except ColabError as exc:
                machine.close()
                shutil.rmtree(machine.room, ignore_errors=True)
                self.marker.unlink(missing_ok=True)
                if exc.kind == 'busy' and str(exc):
                    self.store.set_taken(gpu)
                if exc.kind in ('signin', 'missing'):
                    tried.append(str(exc))
                    break
                tried.append(f'{gpu}: {WHY.get(exc.kind, str(exc)[-200:])}')
                continue
            wrong = self.wrong_with(machine)
            if not wrong:
                return machine, tried
            tried.append(f'{gpu}: {wrong}')
            self.shut(machine, jobs=0, ready=None)
        return self.here(tried), tried

    def config(self, version):
        return {**version, 'comfy': self.settings['comfy'], 'idle_s': self.settings['linger_s'] + 240,
                'max_s': self.settings['machine_max_s'], 'weights_from': self.settings['weights_from']}

    def wrong_with(self, machine):
        """Start the worker and look at the card it really got: an A100 is 40 or 80 GB at random."""
        version = entries.fitted(self.entry, entries.GPUS[machine.gpu])
        machine.begin(self.config(version))
        until = time.time() + 240
        while time.time() < until:
            event = machine.next_event(5)
            if event and event['event'] == 'hello':
                machine.card = event
                fits = event['vram_gb'] + 2 >= version['vram_gb']
                return '' if fits else f'got a {event["vram_gb"]:.0f} GB card, this model needs {version["vram_gb"]}'
            if event and event['event'] in ('line-dropped', 'broken'):
                break
        return 'the machine did not start'

    def here(self, tried):
        local = self.entry.get('local')
        if not local:
            tried.append('This computer cannot run this model')
            return None
        spare = free_gb() - self.settings['keep_free_gb']
        if spare < local['ram_gb']:
            tried.append(f'This computer has {max(spare, 0):.0f} GB to spare and the job needs {local["ram_gb"]}')
            return None
        machine = LocalMachine(self.store.lines / f'here-{self.model}-{secrets.token_hex(3)}',
                               {'ram_gb': local['ram_gb'], 'cpus': self.settings['cpus']})
        machine.open()
        machine.begin(self.config({**self.entry, 'keep': str(self.store.base / 'keep' / self.model), **local}))
        return machine

    # -- working through the line ---------------------------------------------------
    def work(self, machine, tried):
        from .feed import Feed
        feed = Feed(self, machine, tried)
        try:
            feed.run()
        finally:
            if self.store.stop_asked(self.began):
                for job in feed.sent.values():
                    self.fail(job, 'Stopped while it was running.')
            else:
                self.put_back(feed.sent.values(), feed.lost or 'the run was cut off')
            self.shut(machine, jobs=feed.finished, ready=feed.ready)

    def shut(self, machine, jobs, ready):
        ended = time.time()
        gone = machine.stop()
        if machine.where == 'colab':
            if gone:
                self.marker.unlink(missing_ok=True)
            card, rate = getattr(machine, 'card', {}), machine.rate
            self.store.receipt('machines', {
                'name': machine.name, 'model': self.model, 'type': self.entry['type'], 'gpu': machine.gpu, 'card': card.get('gpu_name'),
                'vram_gb': card.get('vram_gb'), 'rate_per_hour': rate, 'started': round(machine.assigned, 1), 'ended': round(ended, 1),
                'jobs': jobs, 'units': None if rate is None else round(rate * (time.time() - machine.assigned) / 3600, 3),
                'startup': ready, 'balance_before': machine.balance_before, 'balance_after': machine.balance(), 'confirmed_gone': gone})
        if gone:
            shutil.rmtree(machine.room, ignore_errors=True)
