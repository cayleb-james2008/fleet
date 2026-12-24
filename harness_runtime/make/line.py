"""The runner for one model's line: get a machine, feed it every waiting job, hand the files back, shut the machine down."""
from __future__ import annotations

import signal
import time

from . import api, entries
from .colab import Colab
from .feed import Feed
from .rent import Rent
from .store import Store, now
from .turns import Turns

SETTINGS = {
    'linger_s': 60,          # keep the machine this long after the last job, so the next one finds the model loaded
    'retry_s': 90,           # ask Google again this often while a job waits in line
    'give_up_s': 10800,      # stop asking after this long; the job keeps its place for the next fleet make
    'setup_max_s': 3600,     # a model that is not ready this long after its machine came is stuck
    'machine_max_s': 14400,  # a machine this old takes no new work; the job it is on may still finish
    'keep_free_gb': 16,      # memory a job on this computer must leave alone
    'cpus': '',              # cores a job on this computer may use, like 8-31
    'comfy': 'v0.50.0',      # the ComfyUI version every graph here was checked against
}
UNSURE_RETRY_S = 10  # while a machine of ours may still be on, look again this often
DUDS = 2  # this many machines in a row on which no job even began: more machines will not help


def clock(when=None):
    return time.strftime('%H:%M', time.localtime(when))


class Line:
    def __init__(self, root, model):
        self.store = Store(root)
        book = entries.load(root)
        self.model, self.entry = entries.pick(book, model=model)
        self.stand_ins = [n for n, e in book['models'].items() if e['type'] == self.entry['type'] and e.get('local') and n != model]
        self.settings = {**SETTINGS, **book['settings']}
        self.colab = Colab(self.store.base)
        self.turns = Turns(self.store, model)
        self.rent = Rent(self)
        self.began, self.duds, self.trouble = time.time(), 0, ''

    # -- the line -----------------------------------------------------------------
    def told_to_end(self, *_):
        self.store.set_open(self.model, False)  # a job that arrives from here on gets a runner of its own
        raise SystemExit(143)                   # runs every finally on the way out, so the machine is shut down

    def run(self):
        signal.signal(signal.SIGTERM, self.told_to_end)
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
            running = self.store.in_line(self.model, ('running',))
            self.put_back(running, 'the last run was cut off', [j['id'] for j in running if j.get('started')])
            since = time.time()
            while True:
                if self.no_luck():
                    self.give_up_on_all()
                clear = self.rent.settle(wanted=bool(self.store.in_line(self.model)) and not self.store.stop_asked(self.began))
                if clear and self.leave():
                    return
                machine, tried = self.rent.find() if clear else (None, ['Google has not said yet what became of the last machine, so no other is asked for'])
                if machine:
                    self.work(machine, tried)
                    since = time.time()
                    continue
                if self.no_luck() or clear and self.move_on(tried):
                    continue
                if self.turns.crowded():
                    since = time.time()  # waiting for a machine of ours is not asking in vain
                more = time.time() - since < self.settings['give_up_s']
                pause = self.settings['retry_s'] if clear else min(self.settings['retry_s'], UNSURE_RETRY_S)
                self.tell(self.store.in_line(self.model), 'In line. ' + '. '.join(tried) + '. ' + (
                    f'Asking again at {clock(time.time() + pause)}.' if more else 'Stopped asking for now; the next fleet make takes it up again.'))
                if not more or self.stopped_while_waiting(pause):
                    return
        finally:
            self.rent.settle()  # whatever ended this runner, no machine stays on because of it
            self.store.set_open(self.model, False)

    def stopped_while_waiting(self, pause):
        """Wait until it is time to ask again, or sooner: a machine is offered to this line, or the one in its way is gone."""
        until, crowded = time.time() + pause, self.turns.crowded()
        while time.time() < until:
            if self.store.stop_asked(self.began):
                return True
            if self.turns.offer.exists() or crowded and not self.turns.crowded():
                break
            time.sleep(min(1, pause))
        return self.store.stop_asked(self.began)

    def leave(self):
        """Close the line only if nothing is waiting, under the same lock a new job takes to knock."""
        with self.store.lock(f'{self.model}.door'):
            if self.store.in_line(self.model) and not self.store.stop_asked(self.began):
                return False
            self.store.set_open(self.model, False)
            return True

    def move_on(self, tried):
        """No machine can be had for this model now. Jobs that did not ask for it by name go to the next best one. True if any went."""
        if self.turns.marker.exists() or self.turns.coming(self.entry):
            return False
        with self.store.lock('moving'):  # a stop at this moment must not miss a job on its way from one line to the other
            known = entries.load(self.store.base.parent)['models']  # the owner may have taken one off the list since
            jobs = [] if self.store.stop_asked(self.began) else [job for job in self.store.in_line(self.model) if self.step(job, tried, known)]
            if jobs:
                api.wake(self.store.base.parent)
        return bool(jobs)

    def step(self, job, tried, known):
        """Give a job to the next model that has a better chance. If it is not the cards that are missing, only one that runs on this computer has."""
        others = [other for other in job.get('others', []) if other['model'] in known]
        way = next((i for i, other in enumerate(others) if self.rent.sure or other['model'] in self.stand_ins), None)
        if way is None:
            return False
        moved = [*job.get('moved', []), f'No machine for {self.model} ({"; ".join(tried)})']
        job.update(**others[way], others=others[way + 1:], moved=moved, how='. '.join(moved) + '.', note='Waiting for a machine.')
        self.store.save(job)
        return True

    # -- working through the line ---------------------------------------------------
    def work(self, machine, tried):
        feed, good = Feed(self, machine, tried), False
        try:
            feed.run()
            good = not feed.lost and not self.store.stop_asked(self.began)
        finally:
            if self.store.stop_asked(self.began):
                for job in feed.unfinished():
                    self.fail(job, 'Stopped while it was running.')
            else:
                self.put_back(feed.unfinished(), feed.lost or 'the run was cut off', feed.suspects())
            if not (good and self.rent.pass_on(machine, feed)):
                self.rent.shut(machine, feed)
        if feed.began:
            self.duds = 0
        elif feed.lost:
            self.dud(feed.lost)

    def dud(self, why):
        """A machine on which no job even began."""
        self.duds, self.trouble = self.duds + 1, why

    def no_luck(self):
        return self.duds >= DUDS

    def give_up_on_all(self):
        for job in self.store.in_line(self.model):
            self.fail(job, f'{self.trouble[:1].upper()}{self.trouble[1:]}. That was the {DUDS}nd machine in a row, so nothing more was tried.')
        self.duds = 0

    # -- jobs -----------------------------------------------------------------------
    def put_back(self, jobs, why, blame=()):
        """Back in line. Only a job that may have caused it counts a try and goes behind the others; at its second it fails."""
        for job in jobs:
            job.pop('started', None)
            job['how'] = ''.join(f'{step}. ' for step in job.get('moved', [])).strip()  # the machine it was on is history
            if job['id'] in blame:
                job['tries'], job['turn'] = job['tries'] + 1, time.time()
                if job['tries'] >= 2:
                    self.fail(job, f'{why}, twice')
                    continue
            job.update(state='waiting', note=f'Back in line: {why[:300]}.')
            self.store.save(job)

    def tell(self, jobs, note, **more):
        for job in jobs:
            job.update(note=note, **more)
            self.store.save(job)

    def fail(self, job, error, **more):
        job.update(state='failed', error=error, note='', finished=now(), **more)
        self.store.save(job)
        self.store.receipt('jobs', {k: job.get(k) for k in ('id', 'type', 'model', 'where', 'gpu', 'submitted', 'finished', 'state', 'error', 'units', 'first_on_machine')})
