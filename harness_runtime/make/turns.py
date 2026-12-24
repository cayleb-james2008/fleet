"""Whose turn it is on a rented machine.

Google may let an account have only one at a time, and may have none to give for hours. So a line that runs dry does not give its
machine back while another line waits for one: it hands it over, and that line starts its own model there.
"""
from __future__ import annotations

import json
import time

from . import entries
from .store import young

REACTS_S = 45  # a waiting runner looks for an offer every second, except while Google makes it wait for an answer
LAST_S = 900   # a machine with less time left than this is not worth starting another model on


def read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


class Turns:
    def __init__(self, store, model):
        self.store, self.model = store, model
        self.marker = store.lines / f'{model}.machine'  # the machine this line has to shut down
        self.offer = store.lines / f'{model}.offer'     # a machine another line hands to this one
        self.limit = store.lines / 'limit'

    def hold(self, name, endpoint=None):
        self.marker.write_text(json.dumps({'name': name, 'endpoint': endpoint}), encoding='utf-8')

    def let_go(self):
        self.marker.unlink(missing_ok=True)

    # -- how many machines Google allows ----------------------------------------
    def others(self):
        """Other lines that have a machine right now."""
        return sorted(path.stem for path in self.store.lines.glob('*.machine') if path != self.marker and read(path).get('endpoint'))

    def refused(self):
        """Google said no because of what is on already. Remember how many machines of ours that was."""
        self.limit.write_text(str(len(self.others())), encoding='ascii')

    def crowded(self):
        """The lines that have every machine Google lets this account have, or an empty list. What Google said counts for a day."""
        others = self.others()
        return others if young(self.limit, 86400) and 0 < int(self.limit.read_text(encoding='ascii')) <= len(others) else []

    # -- handing a machine over ---------------------------------------------------
    def next_lines(self, machine, max_s):
        """Lines with a job this machine can do and a runner that waits for one, longest wait first."""
        if machine.where != 'colab' or time.time() - machine.since > max_s - LAST_S:
            return []
        book, card = entries.load(self.store.base.parent)['models'], machine.card['vram_gb']
        waiting = dict.fromkeys(j['model'] for j in self.store.all() if j['state'] == 'waiting' and j['model'] != self.model)
        return [m for m in waiting if m in book and machine.gpu in book[m].get('gpus', entries.ORDER) and entries.fitted(book[m], card) and self.store.is_open(m)]

    def give(self, model, machine, stopped):
        """Offer the machine to that line. True once it has it, and with it the duty to shut it down."""
        theirs = Turns(self.store, model).offer
        with self.store.lock('pass-on'):
            theirs.write_text(json.dumps({**machine, 'from': self.model}), encoding='utf-8')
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
                self.hold(offer['name'], offer['endpoint'])
                self.offer.unlink()
            return offer

    def left_over(self):
        """The machine a runner of this line left on when it died. Nothing if another line has taken it over since."""
        left = read(self.marker)
        with self.store.lock('pass-on'):
            for path in self.store.lines.glob('*.offer'):
                if left and read(path).get('name') == left['name']:
                    path.unlink()
            if left and any(read(path).get('name') == left['name'] for path in self.store.lines.glob('*.machine') if path != self.marker):
                self.let_go()
                return {}
        return left
