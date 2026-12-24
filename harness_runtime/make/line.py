"""The runner for one model's line: get a machine, feed it every waiting job, hand the files back, shut the machine down."""
from __future__ import annotations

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
from .turns import Turns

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
WHY = {'busy': 'none free', 'refused': 'not available to this account', 'error': 'Google returned an error', 'full': 'Google allows no more machines at a time'}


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
        self.turns = Turns(self.store, model)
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
                if self.turns.crowded():
                    since = time.time()  # waiting for a machine of ours is not asking in vain
                more = time.time() - since < self.settings['give_up_s']
                self.tell(self.store.in_line(self.model), 'In line. ' + '. '.join(tried) + '. ' + (
                    f'Asking again at {clock(time.time() + self.settings["retry_s"])}.' if more else
                    'Stopped asking for now; the next fleet make takes it up again.'))
                if not more or self.stopped_while_waiting():
                    return
        finally:
            self.store.set_open(self.model, False)

    def stopped_while_waiting(self):
        """Wait until it is time to ask again, or sooner: a machine is offered to this line, or the one in its way is gone."""
        until, crowded = time.time() + self.settings['retry_s'], self.turns.crowded()
        while time.time() < until:
            if self.store.stop_asked(self.began):
                return True
            if self.turns.offer.exists() or crowded and not self.turns.crowded():
                break
            time.sleep(min(1, self.settings['retry_s']))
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
        left = self.turns.left_over()
        if left and self.colab.stop(left['name'], left.get('endpoint')):
            self.turns.let_go()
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
        """A machine another line is done with, else the big card, then a smaller one the model fits on, then this computer. Also says what was tried."""
        tried = []
        offer = self.turns.take()
        if offer:
            machine = ColabMachine(self.store.lines / f'{offer["name"]}-{secrets.token_hex(2)}', self.colab, offer['name'], offer['gpu'])
            machine.take_over(offer)
            wrong = self.wrong_with(machine, offer['vram_gb'])
            if not wrong:
                return machine, [f'A {offer["gpu"]} was on already for {offer["from"]}']
            tried.append(f'The {offer["gpu"]} from {offer["from"]}: {wrong}')
            self.shut(machine, jobs=0, ready=None)
        for gpu in entries.gpus_for(self.entry):
            if self.turns.crowded():
                break
            self.tell(self.store.in_line(self.model), f'Asking Google Colab for a {gpu}.')
            name = f'fleet-{re.sub("[^a-z0-9]+", "-", self.model.lower())}-{secrets.token_hex(3)}'
            machine = ColabMachine(self.store.lines / name, self.colab, name, gpu)
            try:
                with self.store.lock('ask-colab'):  # one at a time, so the rate before and after belongs to this machine
                    if self.store.taken(gpu, self.settings['retry_s'] * 2 / 3):
                        raise ColabError('busy', '')
                    self.turns.hold(name)
                    machine.open(high_mem=self.entry.get('high_mem', False))
                    self.turns.hold(name, machine.endpoint)
            except ColabError as exc:
                machine.close()
                shutil.rmtree(machine.room, ignore_errors=True)
                self.turns.let_go()
                if exc.kind == 'busy' and str(exc):
                    self.store.set_taken(gpu)
                if exc.kind in ('signin', 'missing'):
                    tried.append(str(exc))
                    break
                if exc.kind == 'full':
                    self.turns.refused()
                    if self.turns.crowded():
                        break
                tried.append(f'{gpu}: {WHY.get(exc.kind, str(exc)[-200:])}')
                continue
            wrong = self.wrong_with(machine, entries.GPUS[gpu])
            if not wrong:
                return machine, tried
            tried.append(f'{gpu}: {wrong}')
            self.shut(machine, jobs=0, ready=None)
        busy = self.turns.crowded()
        if busy:
            tried.append(f'Google lets this account have {len(busy)} machine{"s" if len(busy) > 1 else ""} at a time, in use for {" and ".join(busy)} now')
        return self.here(tried), tried

    def config(self, version, age=0):
        return {**version, 'comfy': self.settings['comfy'], 'idle_s': self.settings['linger_s'] + 240,
                'max_s': self.settings['machine_max_s'] - age, 'weights_from': self.settings['weights_from']}

    def wrong_with(self, machine, memory_gb):
        """Start the worker and look at the card it really got: an A100 is 40 or 80 GB at random."""
        version = entries.fitted(self.entry, memory_gb)
        machine.begin(self.config(version, time.time() - machine.since))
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
        good = False
        try:
            feed.run()
            good = not feed.lost and not self.store.stop_asked(self.began)
        finally:
            if self.store.stop_asked(self.began):
                for job in feed.sent.values():
                    self.fail(job, 'Stopped while it was running.')
            else:
                self.put_back(feed.sent.values(), feed.lost or 'the run was cut off')
            if not (good and self.pass_on(machine, feed)):
                self.shut(machine, jobs=feed.finished, ready=feed.ready)

    def next_lines(self, machine):
        return self.turns.next_lines(machine, self.settings['machine_max_s'])

    def pass_on(self, machine, feed):
        """Another line waits for a machine and fits on this one: hand it over instead of giving it back."""
        for model in self.next_lines(machine):
            if not machine.rest():
                return False
            used, balance = time.time(), machine.balance()
            if self.turns.give(model, {'name': machine.name, 'endpoint': machine.endpoint, 'gpu': machine.gpu, 'vram_gb': machine.card['vram_gb'],
                                       'rate': machine.rate, 'since': machine.since, 'balance': balance}, lambda: self.store.stop_asked(self.began)):
                self.write_down(machine, used, feed.finished, feed.ready, balance, passed_to=model)
                machine.close()
                shutil.rmtree(machine.room, ignore_errors=True)
                return True
        return False

    def shut(self, machine, jobs, ready):
        ended = time.time()
        gone = machine.stop()
        if machine.where == 'colab':
            if gone:
                self.turns.let_go()
            self.write_down(machine, ended, jobs, ready, machine.balance(), confirmed_gone=gone)
        if gone:
            shutil.rmtree(machine.room, ignore_errors=True)

    def write_down(self, machine, ended, jobs, ready, balance, **how):
        card, rate = getattr(machine, 'card', {}), machine.rate
        self.store.receipt('machines', {
            'name': machine.name, 'model': self.model, 'type': self.entry['type'], 'gpu': machine.gpu, 'card': card.get('gpu_name'),
            'vram_gb': card.get('vram_gb'), 'rate_per_hour': rate, 'started': round(machine.assigned, 1), 'ended': round(ended, 1),
            'jobs': jobs, 'units': None if rate is None else round(rate * (time.time() - machine.assigned) / 3600, 3),
            'startup': ready, 'balance_before': machine.balance_before, 'balance_after': balance, **how})
