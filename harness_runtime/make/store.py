"""Jobs and receipts as plain files under <state>/make. Only the line's own runner changes a job after it is handed in."""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import secrets
import shutil
import tempfile
import time
from pathlib import Path

LIVE = ('waiting', 'running')
KEEP_DAYS = 14
ID = re.compile(r'^[a-z0-9]+-[0-9a-f]{6}$')


def now():
    return round(time.time(), 1)


def young(path, seconds):
    """Was this file touched within the last so many seconds?"""
    try:
        return time.time() - path.stat().st_mtime < seconds
    except OSError:
        return False


def write(path, text):
    """All of it or nothing, also when the power goes."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.new-')
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def place(files, folder, name):
    """Move results into the caller's folder under the job's name; of several, one with a plain word for a name keeps it. An existing file is never replaced."""
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i, source in enumerate(files, 1):
        number = int(source.stem) if re.fullmatch(r'\d{3,}', source.stem) else i  # 003 is the third line of the prompt, also if the second made nothing
        stem = name if len(files) == 1 else f'{name}-{source.stem if source.stem.isalpha() else number}'
        target, n = folder / f'{stem}{source.suffix}', 2
        while True:
            try:
                target.touch(exist_ok=False)  # the name is ours from here on, whoever else saves something this moment
                break
            except FileExistsError:
                target, n = folder / f'{stem}_{n}{source.suffix}', n + 1
        try:
            shutil.move(str(source), target)
        except OSError:
            target.unlink(missing_ok=True)
            raise
        out.append(str(target))
    return out


class Store:
    def __init__(self, root):
        self.base = Path(root) / 'make'
        self.jobs, self.lines = self.base / 'jobs', self.base / 'lines'
        self.unfinished = self.base / 'unfinished'  # one empty file per job that is not over, so finished ones need not be read
        for folder in (self.jobs, self.lines, self.unfinished):
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)

    # -- jobs ---------------------------------------------------------------
    def folder(self, job_id):
        if not isinstance(job_id, str) or not ID.match(job_id):
            raise ValueError(f'{job_id!r} is not a job id')
        return self.jobs / job_id

    def add(self, job, inputs):
        """Copy the input files in, then write the job itself: a runner never sees a half-made job."""
        job_id = f'{job["type"]}-{secrets.token_hex(3)}'
        folder = self.folder(job_id)
        (folder / 'in').mkdir(parents=True)
        try:
            names, digits = [], len(str(len(inputs)))
            for i, source in enumerate(inputs, 1):
                names.append(f'{i:0{digits}d}{Path(source).suffix.lower()}')  # the order of the names is the order they were given in
                shutil.copyfile(source, folder / 'in' / names[-1])
            job = {'id': job_id, **job, 'name': job.get('name') or job_id, 'inputs': names, 'called': [Path(p).name for p in inputs],
                   'state': 'waiting', 'submitted': time.time(), 'tries': 0}  # not rounded: jobs run in the order they were handed in, also from a fast loop
            self.save(job)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return job

    def save(self, job):
        flag, live = self.unfinished / job['id'], job['state'] in LIVE
        if live:
            flag.touch()
        write(self.folder(job['id']) / 'job.json', json.dumps(job, indent=1, ensure_ascii=False))
        if not live:
            flag.unlink(missing_ok=True)

    def load(self, job_id):
        try:
            return json.loads((self.folder(job_id) / 'job.json').read_text(encoding='utf-8'))
        except FileNotFoundError:
            raise ValueError(f'there is no job {job_id}') from None

    def live(self):
        """Every job that waits or runs, in the order of their turns."""
        found = []
        for flag in self.unfinished.iterdir():
            with contextlib.suppress(OSError, ValueError):
                found.append(self.load(flag.name))
        return sorted((j for j in found if j['state'] in LIVE), key=lambda j: j.get('turn') or j['submitted'])

    def in_line(self, model, states=('waiting',)):
        return [j for j in self.live() if j['model'] == model and j['state'] in states]

    def tidy(self):
        """Drop finished jobs' working copies after two weeks. The results in the caller's folder and the receipts stay."""
        for folder in self.jobs.iterdir():
            if not (self.unfinished / folder.name).exists() and not young(folder / 'job.json', KEEP_DAYS * 86400) and not young(folder, 3600):
                shutil.rmtree(folder, ignore_errors=True)

    # -- one runner per model -------------------------------------------------
    def _lock_file(self, name):
        return open(self.lines / f'{re.sub(r"[^A-Za-z0-9._-]", "_", name)}.lock', 'a+', encoding='utf-8')

    @contextlib.contextmanager
    def lock(self, name, wait=True):
        """An OS file lock: it goes away with its process, so a crash never leaves a line stuck. Yields False when taken."""
        with self._lock_file(name) as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            except BlockingIOError:
                yield False
                return
            yield True

    def held(self, name):
        """Does a process have this lock? Looking takes a shared hold, so two who look at once do not see each other."""
        with self._lock_file(name) as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            return False

    def runner_alive(self, model):
        return self.held(f'{model}.run')

    def _open_flag(self, model):
        return self.lines / f'{model}.open'

    def is_open(self, model):
        return self._open_flag(model).exists() and self.runner_alive(model)

    def set_open(self, model, is_open):
        self._open_flag(model).with_suffix('.starting').unlink(missing_ok=True)
        if is_open:
            self._open_flag(model).touch()
        else:
            self._open_flag(model).unlink(missing_ok=True)

    def starting(self, model):
        """A runner was started a moment ago and has not opened its line yet."""
        return young(self._open_flag(model).with_suffix('.starting'), 15)

    def set_starting(self, model):
        self._open_flag(model).with_suffix('.starting').touch()

    # -- what Google said last ------------------------------------------------
    def taken(self, gpu, seconds):
        """Did any line hear within this time that no such card is free? Google takes half a minute to say so, and lines ask in turn."""
        return young(self.lines / f'{gpu}.taken', seconds)

    def set_taken(self, gpu):
        (self.lines / f'{gpu}.taken').touch()

    # -- stop -----------------------------------------------------------------
    def ask_stop(self):
        write(self.lines / 'stop', str(time.time()))

    def stop_asked(self, since):
        try:
            return float((self.lines / 'stop').read_text(encoding='ascii')) > since
        except (OSError, ValueError):
            return False

    # -- receipts -------------------------------------------------------------
    def receipt(self, name, row):
        with self.lock('receipts'), open(self.base / f'{name}.jsonl', 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + '\n')

    def receipts(self, name):
        try:
            lines = (self.base / f'{name}.jsonl').read_text(encoding='utf-8').split('\n')
        except FileNotFoundError:
            return []
        rows = []
        for line in lines:
            with contextlib.suppress(ValueError):
                rows.append(json.loads(line))
        return rows
