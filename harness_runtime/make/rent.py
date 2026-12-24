"""Getting a machine for a line, and being rid of it again: one that another line is done with, a card from Google, or this computer."""
from __future__ import annotations

import contextlib
import re
import secrets
import shutil
import signal
import time

from . import entries
from .colab import ColabError
from .feed import LOST_S
from .here import LocalMachine, free_gb
from .machines import ColabMachine
from .turns import look_up, settle

WHY = {'busy': 'none free', 'refused': 'not available to this account', 'error': 'Google returned an error', 'unsure': 'Google gave no clear answer',
       'full': 'Google allows no more machines at a time'}
HELLO_S = 240  # a worker that has not reported by then is not going to


@contextlib.contextmanager
def unhurried():
    """A request to end waits until this is over: a machine that Google gives this moment must not go unheard. The command we run inherits it."""
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGTERM})


class Rent:
    def __init__(self, line):
        self.line, self.store, self.colab, self.turns = line, line.store, line.colab, line.turns
        self.model, self.entry, self.settings = line.model, line.entry, line.settings
        self.late, self.sure = {}, True

    def settle(self, wanted=False):
        """True when this line has no machine on, or when it has one it can use: Google was slow to answer, and the machine came after all."""
        self.late = {}
        left = look_up(self.turns, self.colab) if wanted else {}
        if left and left.get('late') and left['on']:
            with contextlib.suppress(ColabError):
                usage = self.colab.usage()
                left.update(rate=usage['rate'] if usage['machines'] == 1 else None)
            self.late = {**left, 'vram_gb': entries.GPUS[left['gpu']], 'since': left['asked']}
            return True
        return left is not None and settle(self.turns, self.colab)

    # -- finding a machine --------------------------------------------------------
    def find(self):
        """A machine another line is done with, else the big card, then a smaller one the model fits on, then this computer. Also says what was tried."""
        tried, answers, self.sure = [], set(), False
        offer = self.late or self.turns.take()
        if offer:
            machine = ColabMachine(self.store.lines / f'{offer["name"]}-{secrets.token_hex(2)}', self.colab, offer['name'], offer['gpu'], offer['high_mem'])
            machine.take_over(offer)
            self.turns.hold(**machine.note())
            version = entries.fitted(self.entry, offer['vram_gb'])
            machine.begin(self.config(version, time.time() - machine.since))
            wrong = self.wrong_with(machine, version)
            came = f'was on already for {offer["from"]}' if 'from' in offer else 'came late'
            if not wrong:
                return machine, [f'A {offer["gpu"]} {came}']
            tried.append(f'A {offer["gpu"]} {came}, but {wrong}')
            if not self.shut(machine):
                return None, tried
        for gpu in entries.gpus_for(self.entry):
            if self.turns.crowded() or self.store.stop_asked(self.line.began):
                break
            self.line.tell(self.store.in_line(self.model), f'Asking Google Colab for a {gpu}.')
            version = entries.fitted(self.entry, entries.GPUS[gpu])
            machine, kind, said = self.ask(gpu, version)
            answers.add(kind)
            if kind in ('signin', 'missing'):
                tried.append(said)
                break
            if kind == 'full':
                self.turns.refused()
                if self.turns.crowded():
                    break
            if kind:
                tried.append(f'{gpu}: {WHY.get(kind, said)}')
                if kind == 'unsure':
                    return None, tried  # asking for the next card now could bring two
                continue
            wrong = self.wrong_with(machine, version)
            if not wrong:
                return machine, tried
            tried.append(f'{gpu}: {wrong}')
            if not self.shut(machine) or self.line.no_luck():
                return None, tried
        busy = self.turns.crowded()
        if busy and entries.gpus_for(self.entry):
            tried.append(f'Google lets this account have {len(busy)} machine{"s" if len(busy) > 1 else ""} at a time, in use for {" and ".join(busy)} now')
        # Is it the cards that are missing? Nobody signed in, no connection, or the owner's own notebook in the only place would stop any model.
        self.sure = bool(busy) or not answers or bool(answers & {'busy', 'refused'}) and not answers & {'signin', 'missing'}
        return self.here(tried), tried

    def ask(self, gpu, version):
        """Ask Google for one card and start the worker on it: (machine, '', '') or (None, what went wrong, in Google's words)."""
        name = f'fleet-{re.sub("[^a-z0-9]+", "-", self.model.lower())}-{secrets.token_hex(3)}'
        machine = ColabMachine(self.store.lines / name, self.colab, name, gpu, self.entry.get('high_mem', False))
        try:
            with self.store.lock('ask-colab'):  # one at a time, so the rate before and after belongs to this machine
                if self.store.taken(gpu, self.settings['retry_s'] * 2 / 3):
                    raise ColabError('busy', '')
                before = self.colab.usage()
                machine.balance_before, machine.asked = before['balance'], time.time()
                self.turns.hold(**machine.note())
                with unhurried():
                    machine.open()
                    self.turns.hold(**machine.note())
                machine.begin(self.config(version))
                machine.measure(before)
                self.turns.hold(**machine.note())
        except ColabError as exc:
            machine.close()
            shutil.rmtree(machine.room, ignore_errors=True)
            if exc.kind != 'unsure':
                self.turns.let_go()
            if exc.kind == 'busy' and str(exc):
                self.store.set_taken(gpu)
            return None, exc.kind, str(exc)[-200:]
        return machine, '', ''

    def config(self, version, age=0):
        """What the worker has to know. Its own limits are a little longer than ours: they are for when nobody is left here."""
        return {**version, 'comfy': self.settings['comfy'], 'idle_s': max(self.settings['linger_s'], LOST_S) + 60,
                'max_s': self.settings['machine_max_s'] - age, 'setup_max_s': self.settings['setup_max_s'] + 120}

    def wrong_with(self, machine, version):
        """Wait for the worker's first word and look at the card it really got: an A100 is 40 or 80 GB at random."""
        until, dropped, silence = time.time() + HELLO_S, False, 0
        while time.time() < until and silence < 5 and not self.store.stop_asked(self.line.began):
            event = machine.next_event(2)
            if event and event['event'] == 'hello':
                machine.card = event
                fits = event['vram_gb'] + 2 >= version['vram_gb']
                return '' if fits else f'got a {event["vram_gb"]:.0f} GB card, this model needs {version["vram_gb"]}'
            dropped = dropped or machine.gap or bool(event)
            if dropped and not machine.catch_up():
                on = machine.on()
                if on is False:
                    break
                silence += on is True  # the machine is there, and nothing on it speaks
        said = machine.last_words()
        wrong = 'the machine did not start' + (f' and said: {said}' if said else '')
        self.line.dud(wrong)
        return wrong

    def here(self, tried):
        local = self.entry.get('local')
        if not local:
            tried.append('This computer cannot run this model' + (f', but it can run {" or ".join(self.line.stand_ins)}' if self.line.stand_ins else ''))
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

    # -- being rid of it ------------------------------------------------------------
    def next_lines(self, machine):
        return self.turns.next_lines(machine, self.settings['machine_max_s'])

    def pass_on(self, machine, feed):
        """Another line waits for a machine and fits on this one: hand it over instead of giving it back."""
        for model in self.next_lines(machine):
            if not machine.rest():
                return False
            used, balance = time.time(), machine.balance()
            if self.turns.give(model, {**machine.note(), 'vram_gb': machine.card['vram_gb'], 'balance': balance}, lambda: self.store.stop_asked(self.line.began)):
                self.write_down(machine, used, feed, balance, passed_to=model)
                machine.close()
                shutil.rmtree(machine.room, ignore_errors=True)
                return True
        return False

    def shut(self, machine, feed=None):
        """Shut it down. If Google does not confirm it, the note about it stays, and the line keeps at it before it asks for another."""
        ended = time.time()
        gone = machine.stop()
        if machine.where == 'colab':
            if gone:
                self.turns.let_go()
            self.write_down(machine, ended, feed, machine.balance(), confirmed_gone=gone)
        if gone:
            shutil.rmtree(machine.room, ignore_errors=True)
        return gone

    def write_down(self, machine, ended, feed, balance, **how):
        card, rate = getattr(machine, 'card', {}), machine.rate
        self.store.receipt('machines', {
            'name': machine.name, 'model': self.model, 'type': self.entry['type'], 'gpu': machine.gpu, 'card': card.get('gpu_name'),
            'vram_gb': card.get('vram_gb'), 'rate_per_hour': rate, 'started': round(machine.assigned, 1), 'ended': round(ended, 1),
            'jobs': feed.finished if feed else 0, 'units': None if rate is None else round(rate * (time.time() - machine.assigned) / 3600, 5),
            'startup': feed.ready if feed else None, 'balance_before': machine.balance_before, 'balance_after': balance, **how})
