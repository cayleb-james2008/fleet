"""Following one machine: send the waiting jobs ahead, watch what it reports, bring finished work home, and see when its time is over."""
from __future__ import annotations

import shutil
import tarfile
import time
from pathlib import Path

from .colab import ColabError
from .store import now, place

ASK_S = 10        # the pause between two tries to reach a machine
QUIET_S = 75      # the machine reports every 30 seconds; after this long without a word it is asked
DEAD_S = 150      # if it can be asked and still has nothing new for this long, its program has ended
LOST_S = 600      # a machine out of reach that Google says is on, or cannot be asked about, is given up after this long
JOB_MAX_S = 2700  # unless the model's entry allows more


class Feed:
    def __init__(self, line, machine, tried):
        self.line, self.machine, self.tried, self.store = line, machine, tried, line.store
        self.sent, self.owed = {}, []  # jobs on the machine, and finished ones whose files are still there
        self.finished = self.ended = 0  # delivered, and over in whatever way
        self.began, self.ready, self.lost = False, None, ''
        self.mark = machine.assigned  # units are counted from here to each job that ends, so the parts add up to the bill
        self.quiet_since = time.time()
        self.asked = self.reached = self.fetch_at = self.send_at = 0.0  # when it was last asked, last answered, and may be tried again
        self.dropped = False
        self.ending = ''  # why the worker has ended, while files may still have to come home

    def run(self):
        while not self.over():
            busy = [self.send_next(), self.fetch_next()]  # one of each, so results come home while a long line is still being sent
            event = self.machine.next_event(0 if any(busy) else 0.5)
            while event:
                self.on(event)
                event = self.machine.next_event(0)

    def unfinished(self):
        return [*self.sent.values(), *(job for _, job, _ in self.owed)]

    def suspects(self):
        """The jobs that may be to blame when a machine is lost: the one it was working on, and any whose files would not come."""
        return [j['id'] for j in self.unfinished() if j.get('started')]

    # -- is it over? ------------------------------------------------------------------
    def over(self):
        moment = time.time()
        if self.store.stop_asked(self.line.began) or self.stuck(moment):
            return True
        if not self.ending and self.out_of_touch(moment):
            return True
        if self.ending:
            self.lost = '' if self.owed else self.ending  # what it finished is brought home first
            return bool(self.lost)
        if self.sent or self.owed or self.ready is None or self.store.in_line(self.line.model):
            return False
        return moment - self.quiet_since > self.line.settings['linger_s'] or bool(self.line.rent.next_lines(self.machine))

    def stuck(self, moment):
        """Limits that hold whatever happens, so a hanging model cannot keep a machine on the bill."""
        setup, longest = self.line.settings['setup_max_s'], self.line.settings['machine_max_s']
        limit = self.line.entry.get('job_max_s', JOB_MAX_S)
        for job in list(self.sent.values()):
            if job.get('started') and moment - job['started'] > limit:
                self.end(self.sent.pop(job['id']), f'It was still working after {limit // 60} minutes, so it was stopped.')
                self.lost = 'an earlier job had to be stopped'
                return True
        if self.ready is None and moment - self.machine.assigned > setup:
            self.lost = f'the model was not ready after {setup // 60} minutes'
        if moment - self.machine.since > longest + limit:  # normally it ends itself when its time is over and the job it is on is done
            self.lost = 'the machine reached the end of its time'
        return bool(self.lost)

    def out_of_touch(self, moment):
        """Losing touch for a while is normal: the machine works on, and what it did is read afterwards."""
        silent = moment - self.machine.heard
        if not (self.dropped or self.machine.gap or silent > QUIET_S) or moment - self.asked < ASK_S:
            return False
        self.asked = moment
        if self.machine.catch_up() is not None:
            self.reached = time.time()
            if self.reached - self.machine.heard > (QUIET_S if self.dropped else DEAD_S):
                self.ending = 'the machine stopped answering'  # only its program has ended: the files it made can still be read
        elif self.machine.on() is False:
            said = self.machine.last_words()
            self.lost = 'the machine went away' + (f' after saying: {said}' if said else '')
        elif moment - max(self.machine.heard, self.reached) > LOST_S:
            self.lost = f'the machine could not be reached for {LOST_S // 60} minutes'
        return bool(self.lost)

    # -- to the machine -----------------------------------------------------------------
    def send_next(self):
        """Send one waiting job ahead, so the machine never waits for us. True if one went."""
        if self.ending or time.time() < self.send_at:
            return False
        for job in self.store.in_line(self.line.model)[:1]:
            tried = [*job.get('moved', []), *self.tried]
            try:
                self.machine.send(self.store.folder(job['id']), job)
            except (ColabError, OSError) as exc:
                if self.machine.catch_up() is None:
                    self.send_at = time.time() + 3 * ASK_S  # it cannot be reached at all, so this is not about the job
                else:
                    self.line.put_back([job], f'its files could not be sent to the machine ({exc})', [job['id']])
                return False
            job.update(state='running', where='Google Colab' if self.machine.where == 'colab' else 'this computer', gpu=self.card(), sent=now(),
                       note='Sent to the machine.' if self.ready else 'The machine is setting the model up.',
                       how='. '.join(tried) + f'. So {job["model"]} ran on {self.machine.gpu or "this computer"}.' if tried else '')
            self.store.save(job)
            self.sent[job['id']] = job
            self.quiet_since = time.time()
            return True
        return False

    def card(self):
        card = getattr(self.machine, 'card', {})
        return f'{self.machine.gpu} ({card.get("gpu_name")}, {card.get("vram_gb"):.0f} GB)' if self.machine.gpu else ''

    # -- what the machine says ------------------------------------------------------------
    def on(self, event):
        """Handle one report."""
        kind, job = event['event'], self.sent.get(event.get('id'))
        if kind == 'ready':
            self.ready = {k: v for k, v in event.items() if k not in ('event', 't', 'n')}
            self.ready['assigned_to_ready_s'] = round(max(min(event['t'], time.time()) - self.machine.assigned, 0), 1)
            self.quiet_since = time.time()
            self.line.tell(self.sent.values(), 'The model is loaded.')
        elif kind == 'note':
            self.line.tell([job] if job else self.sent.values(), event['text'])
        elif kind == 'started' and job:
            self.began = True
            self.line.tell([job], 'Working.', started=now())
        elif kind == 'done' and job:
            self.owed.append((event, self.sent.pop(job['id']), time.time()))
        elif kind == 'failed' and job:
            self.end(self.sent.pop(job['id']), event['error'])
        elif kind == 'damaged' and job:
            self.line.put_back([self.sent.pop(job['id'])], 'its files arrived damaged', [job['id']])
        elif kind == 'broken':
            self.ending = f'the model {"stopped" if self.ready else "did not start"}. {event["error"]}'
        elif kind == 'bye':
            self.ending = f'the machine ended ({event.get("why")})'
        elif kind == 'line-dropped':
            self.dropped = True

    # -- and home again ---------------------------------------------------------------------
    def fetch_next(self):
        """Bring one finished job's files home. They stay on the machine until they have arrived, so a bad line costs time and nothing else."""
        if not self.owed or time.time() < self.fetch_at:
            return False
        event, job, since = self.owed[0]
        room = self.store.folder(job['id']) / 'out'
        try:
            files = self.machine.collect(event, room)
        except (ColabError, OSError) as exc:
            if time.time() - since < LOST_S and self.machine.on() is not False:
                self.fetch_at = time.time() + ASK_S
                self.line.tell([job], 'It is made. Its files have not arrived yet; trying again.')
                return False
            self.owed.pop(0)
            self.line.put_back([job], f'its files did not arrive ({exc})', [job['id']])
            return True
        except tarfile.TarError as exc:
            self.owed.pop(0)
            self.end(job, f'It is made, but its files could not be unpacked ({exc}).')
            return True
        self.owed.pop(0)
        try:
            placed = place(files, Path(job['out']), job['name'])
        except OSError as exc:
            self.end(job, f'It is made, but could not be saved in {job["out"]} ({exc.strerror}). The files are in {room}.')
            return True
        self.deliver(event, job, placed)
        shutil.rmtree(room, ignore_errors=True)
        return True

    def deliver(self, event, job, files):
        self.ended += 1
        self.finished += 1
        first = self.ended == 1
        extra = {k: v for k, v in event.items() if k not in ('event', 't', 'n', 'id', 'parts', 'sha256', 'work_s', 'bytes')}
        job.update(state='done', finished=now(), note='', files=files, units=self.units())
        job['seconds'] = {'total': round(job['finished'] - job['submitted'], 1), 'startup': (self.ready or {}).get('assigned_to_ready_s', 0) if first else 0,
                          'work': event['work_s']}
        job['details'] = {k: v for k, v in extra.items() if k != 'model_s'}  # what the model's script had to say, like a line that came out unclear
        self.quiet_since = time.time()
        self.store.save(job)
        self.store.receipt('jobs', {**{k: job.get(k) for k in ('id', 'type', 'model', 'where', 'gpu', 'submitted', 'finished', 'state',
                                                               'seconds', 'units', 'files', 'options', 'how')}, **extra, 'first_on_machine': first})

    def end(self, job, error):
        """A job that is over without a result still used the machine, and is booked like any other."""
        self.ended += 1
        self.line.fail(job, error, units=self.units(), first_on_machine=self.ended == 1)
        self.quiet_since = time.time()

    def units(self):
        """Compute units since the last job that ended on this machine. The first job on a machine carries its startup."""
        begun, self.mark = self.mark, time.time()
        rate = getattr(self.machine, 'rate', None)
        return None if rate is None else round(rate * (self.mark - begun) / 3600, 5) if self.machine.where == 'colab' else 0
