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


class Store:
    def __init__(self, root):
        self.base = Path(root) / 'make'
        self.jobs = self.base / 'jobs'
        self.lines = self.base / 'lines'
        for folder in (self.jobs, self.lines):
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
        names = []
        for i, source in enumerate(inputs, 1):
            name = f'{i}{Path(source).suffix.lower()}'
            shutil.copyfile(source, folder / 'in' / name)
            names.append(name)
        job = {'id': job_id, **job, 'name': job.get('name') or job_id, 'inputs': names, 'state': 'waiting', 'submitted': now(), 'tries': 0}
        self.save(job)
        return job

    def save(self, job):
        path = self.folder(job['id']) / 'job.json'
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.job-')
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(job, handle, indent=1, ensure_ascii=False)
        os.replace(tmp, path)

    def load(self, job_id):
        try:
            return json.loads((self.folder(job_id) / 'job.json').read_text(encoding='utf-8'))
        except FileNotFoundError:
            raise ValueError(f'there is no job {job_id}') from None

    def all(self):
        found = []
        for path in self.jobs.glob('*/job.json'):
            with contextlib.suppress(OSError, ValueError):
                found.append(json.loads(path.read_text(encoding='utf-8')))
        return sorted(found, key=lambda j: j.get('submitted', 0))

    def in_line(self, model, states=('waiting',)):
        return [j for j in self.all() if j.get('model') == model and j.get('state') in states]

    def tidy(self):
        """Drop finished jobs' working copies after two weeks. The results in the caller's folder and the receipts stay."""
        for job in self.all():
            if job.get('state') not in LIVE and now() - job.get('submitted', 0) > KEEP_DAYS * 86400:
                shutil.rmtree(self.folder(job['id']), ignore_errors=True)

    # -- one runner per model -------------------------------------------------
    @contextlib.contextmanager
    def lock(self, name, wait=True):
        """An OS file lock: it goes away with its process, so a crash never leaves a line stuck. Yields False when taken."""
        path = self.lines / f'{re.sub(r"[^A-Za-z0-9._-]", "_", name)}.lock'
        with open(path, 'a+', encoding='utf-8') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            except BlockingIOError:
                yield False
                return
            yield True

    def runner_alive(self, model):
        with self.lock(f'{model}.run', wait=False) as free:
            return not free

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
        (self.lines / 'stop').write_text(str(time.time()), encoding='ascii')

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
            lines = (self.base / f'{name}.jsonl').read_text(encoding='utf-8').splitlines()
        except FileNotFoundError:
            return []
        rows = []
        for line in lines:
            with contextlib.suppress(ValueError):
                rows.append(json.loads(line))
        return rows
