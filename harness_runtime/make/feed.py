"""Feeding one machine: send the waiting jobs ahead, follow what it reports, and turn finished work into files and receipts."""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from .colab import ColabError
from .store import now

SILENT_S = 150  # the machine reports every 30 seconds; after this long without a word it is asked, then given up
JOB_MAX_S = 2700


def place(files, folder, name):
    """Move results into the caller's folder under the job's name; of several, one with a plain word for a name keeps it. An existing file is never replaced."""
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i, source in enumerate(files, 1):
        stem = name if len(files) == 1 else f'{name}-{source.stem if source.stem.isalpha() else i}'
        target, n = folder / f'{stem}{source.suffix}', 2
        while target.exists():
            target, n = folder / f'{stem}_{n}{source.suffix}', n + 1
        shutil.move(str(source), target)
        out.append(str(target))
    return out


class Feed:
    def __init__(self, line, machine, tried):
        self.line, self.machine, self.tried = line, machine, tried
        self.store = line.store
        self.sent, self.finished, self.ready, self.lost = {}, 0, None, ''
        self.mark = machine.assigned  # units are counted from here to each finished job, so the parts add up to the bill
        self.heard = self.quiet_since = time.time()
        self.dropped, self.asked = False, 0

    def run(self):
        while True:
            self.send_waiting()
            event = self.machine.next_event(0.5)
            if event is None:
                if self.done_here():
                    return
                continue
            self.heard = time.time()
            if self.on(event):
                return

    def done_here(self):
        if self.store.stop_asked(self.line.began):
            return True
        silent = time.time() - self.heard
        if silent > SILENT_S:
            self.lost = 'the machine stopped answering'
            return True
        if (self.dropped or silent > SILENT_S / 2) and time.time() - self.asked > 10:
            self.asked = time.time()
            if not self.machine.catch_up():
                said = self.machine.last_words()
                self.lost = 'the machine went away' + (f' after saying: {said}' if said else '')
                return True
        limit = self.line.entry.get('job_max_s', JOB_MAX_S)
        for job in list(self.sent.values()):
            if job.get('started') and time.time() - job['started'] > limit:
                self.line.fail(self.sent.pop(job['id']), f'It was still working after {limit // 60} minutes, so it was stopped.', units=self.units())
                self.lost = 'an earlier job had to be stopped'
                return True
        if self.sent or self.ready is None:
            return False
        return time.time() - self.quiet_since > self.line.settings['linger_s'] or bool(self.line.next_lines(self.machine))

    def send_waiting(self):
        for job in self.store.in_line(self.line.model):
            self.machine.send(self.store.folder(job['id']), job)
            place_name = 'Google Colab' if self.machine.where == 'colab' else 'this computer'
            job.update(state='running', where=place_name, gpu=self.card(), sent=now(),
                       note='Sent to the machine.' if self.ready else 'The machine is setting the model up.')
            if self.tried:
                job['how'] = '. '.join(self.tried) + f'. So it ran on {self.machine.gpu or "this computer"}.'
            self.store.save(job)
            self.sent[job['id']] = job
            self.quiet_since = time.time()

    def card(self):
        card = getattr(self.machine, 'card', {})
        return f'{self.machine.gpu} ({card.get("gpu_name")}, {card.get("vram_gb"):.0f} GB)' if self.machine.gpu else ''

    # -- what the machine says ------------------------------------------------------
    def on(self, event):
        """Handle one report. True ends the work on this machine."""
        kind, job = event['event'], self.sent.get(event.get('id'))
        if kind == 'ready':
            self.ready = {k: v for k, v in event.items() if k not in ('event', 't')}
            self.ready['assigned_to_ready_s'] = round(time.time() - self.machine.assigned, 1)
            self.quiet_since = time.time()
            self.line.tell(self.sent.values(), 'The model is loaded.')
        elif kind == 'note':
            waiting = [job] if job else self.sent.values()
            self.line.tell(waiting, event['text'])
        elif kind == 'started' and job:
            self.line.tell([job], 'Working.', started=now())
        elif kind == 'done' and job:
            self.deliver(event, self.sent.pop(job['id']))
        elif kind == 'failed' and job:
            self.sent.pop(job['id'])
            self.line.fail(job, event['error'], units=self.units())
            self.quiet_since = time.time()
        elif kind == 'broken':
            for one in list(self.sent.values()):
                self.line.fail(self.sent.pop(one['id']), f'The model did not start. {event["error"]}', units=self.units())
            self.lost = 'the model did not start'
            return True
        elif kind == 'bye':
            self.lost = f'the machine ended ({event.get("why")})'
            return True
        elif kind == 'line-dropped':
            self.dropped = True
        return False

    def units(self):
        """Compute units since the last finished job on this machine. The first job on a machine carries its startup."""
        begun, self.mark = self.mark, time.time()
        rate = getattr(self.machine, 'rate', None)
        return None if rate is None else round(rate * (self.mark - begun) / 3600, 3) if self.machine.where == 'colab' else 0

    def deliver(self, event, job):
        room = self.store.folder(job['id']) / 'out'
        try:
            files = self.machine.collect(event, room)
        except (ColabError, OSError) as exc:
            self.lost = f'the files did not arrive ({exc})'
            self.line.put_back([job], self.lost)
            return
        job.update(state='done', finished=now(), note='', files=place(files, Path(job['out']), job['name']))
        first = self.finished == 0
        job['seconds'] = {'total': round(job['finished'] - job['submitted'], 1), 'startup': (self.ready or {}).get('assigned_to_ready_s', 0) if first else 0,
                          'work': event['work_s']}
        job['units'] = self.units()
        extra = {k: v for k, v in event.items() if k not in ('event', 't', 'id', 'parts', 'sha256', 'work_s', 'bytes')}
        job['details'] = {k: v for k, v in extra.items() if k != 'model_s'}  # what the model's script had to say, like a line that came out unclear
        self.finished += 1
        self.quiet_since = time.time()
        self.store.save(job)
        self.store.receipt('jobs', {**{k: job.get(k) for k in ('id', 'type', 'model', 'where', 'gpu', 'submitted', 'finished', 'state',
                                                               'seconds', 'units', 'files', 'options', 'how')}, **extra, 'first_on_machine': first})
        shutil.rmtree(room, ignore_errors=True)
