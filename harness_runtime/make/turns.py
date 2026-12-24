"""Whose turn it is on a rented machine.

Google may let an account have only one at a time, and may have none to give for hours. So a line that runs dry does not give its
machine back while another line waits for one: it hands it over, and that line starts its own model there.
"""
from __future__ import annotations

import json
import time

from . import entries
from .colab import ColabError
from .store import write, young

REACTS_S = 45   # a waiting runner looks for an offer every second, except while Google makes it wait for an answer
LAST_S = 900    # a machine with less time left than this is not worth starting another model on
UNSURE_S = 300  # after a request that was cut off, Google may still give the machine for this long


def read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def look_up(turns, colab):
    """The machine this line has a note of, and whether it is on. Empty if there is none, None while Google may still give it or cannot be asked.
    Google is asked by the machine's own name, so no other machine is ever touched."""
    left = turns.left_over()
    if not left:
        return {}
    try:
        address = colab.granted(left['name'], left.get('gpu'), left.get('high_mem', False))
    except ColabError:
        return None
    if address and not left.get('endpoint'):  # the answer to the request was lost, and the machine came after all: nothing has run on it yet
        left.update(endpoint=address, assigned=round(time.time(), 1), late=True)
        turns.hold(**left)
    if not left.get('endpoint'):
        if time.time() - left.get('asked', 0) < UNSURE_S:
            return None
        turns.let_go()
        return {}
    return {**left, 'on': bool(address)}


def settle(turns, colab):
    """Shut down the machine this line has a note of: one that would not stop, one a dead runner left on, or one Google gave while nobody
    was listening. True when there is nothing left of it."""
    left = look_up(turns, colab)
    if not left:
        return left is not None
    if not colab.stop(left['name'], left['endpoint']):
        return False
    turns.let_go()
    began, ended, rate = left.get('assigned') or left.get('asked'), round(time.time(), 1), left.get('rate')
    turns.store.receipt('machines', {
        'name': left['name'], 'model': turns.model, 'gpu': left.get('gpu'), 'rate_per_hour': rate, 'started': began, 'ended': ended, 'jobs': None,
        'units': round(rate * (ended - began) / 3600, 5) if rate and left['on'] else None,  # one that was off already ended nobody knows when
        'balance_before': left.get('balance'), 'cut_off': True, 'confirmed_gone': True})
    return True


class Turns:
    def __init__(self, store, model):
        self.store, self.model = store, model
        self.marker = store.lines / f'{model}.machine'  # the machine this line has to shut down
        self.offer = store.lines / f'{model}.offer'     # a machine another line hands to this one
        self.limit = store.lines / 'limit'

    def hold(self, **machine):
        """Write the machine down before anything can go wrong with it: its name, card, when it was asked for, and its address once known."""
        write(self.marker, json.dumps(machine))

    def let_go(self):
        self.marker.unlink(missing_ok=True)

    # -- how many machines Google allows ----------------------------------------
    def others(self):
        """Other lines that have a machine right now."""
        return sorted(path.stem for path in self.store.lines.glob('*.machine') if path != self.marker and read(path).get('endpoint'))

    def refused(self):
        """Google said no because of what is on already. Remember how many machines of ours that was."""
        write(self.limit, str(len(self.others())))

    def crowded(self):
        """The lines that have every machine Google lets this account have, or an empty list. What Google said counts for a day."""
        others = self.others()
        return others if young(self.limit, 86400) and 0 < int(self.limit.read_text(encoding='ascii')) <= len(others) else []

    def coming(self, entry):
        """Is a machine of ours on that this model can run on? Then it comes to this line in its turn."""
        return any(read(self.store.lines / f'{model}.machine').get('gpu') in entries.gpus_for(entry) for model in self.others())

    # -- handing a machine over ---------------------------------------------------
    def next_lines(self, machine, max_s):
        """Lines with a job this machine can do and a runner that waits for one, longest wait first."""
        if machine.where != 'colab' or not machine.endpoint or time.time() - machine.since > max_s - LAST_S:
            return []
        book, card = entries.load(self.store.base.parent)['models'], machine.card['vram_gb']
        waiting = dict.fromkeys(j['model'] for j in self.store.live() if j['state'] == 'waiting' and j['model'] != self.model)
        return [m for m in waiting if m in book and machine.gpu in book[m].get('gpus', entries.ORDER) and entries.fitted(book[m], card) and self.store.is_open(m)]

    def give(self, model, machine, stopped):
        """Offer the machine to that line. True once it has it, and with it the duty to shut it down."""
        theirs = Turns(self.store, model).offer
        with self.store.lock('pass-on'):
            write(theirs, json.dumps({**machine, 'from': self.model}))
        until = time.time() + REACTS_S
        while theirs.exists() and time.time() < until and not stopped():
            time.sleep(0.2)
        with self.store.lock('pass-on'):
            if theirs.exists():
                theirs.unlink()
                return False
        self.let_go()
        return True

    def take(self):
        """The machine another line offers to this one, or an empty answer. From here on it is this line's to shut down."""
        with self.store.lock('pass-on'):
            offer = read(self.offer)
            if offer:
                self.hold(**offer)
                self.offer.unlink()
            return offer

    def left_over(self):
        """The machine this line still has to shut down. Nothing if another line has taken it over since."""
        left = read(self.marker)
        with self.store.lock('pass-on'):
            for path in self.store.lines.glob('*.offer'):
                if left and read(path).get('name') == left['name']:
                    path.unlink()
            if left and any(read(path).get('name') == left['name'] for path in self.store.lines.glob('*.machine') if path != self.marker):
                self.let_go()
                return {}
        return left
