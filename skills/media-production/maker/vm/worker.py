"""Runs on the machine that does the work: set the model up once, then take jobs from inbox/ until none are left.

Talks back in two ways that say the same thing: numbered lines on stdout (live) and events.jsonl (if the line drops or skips some).
If nobody sends work or stops the machine, or something hangs, it ends itself, so a crash at the other end cannot keep a bill running.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib
import json
import os
import shutil
import subprocess
import tarfile
import threading
import time
import traceback
import urllib.request
from pathlib import Path

MARK = '@@FLEET '
PART = 32 * 1024 * 1024  # Colab refuses a single file request much above this
PAUSES = (0, 5, 20, 60, 120)  # before each try to give the machine back


def again(work, times=3, pause=5):
    """A download now and then fails for no lasting reason."""
    for left in reversed(range(times)):
        try:
            return work()
        except Exception:
            if not left:
                raise
            time.sleep(pause)


class Worker:
    def __init__(self, root, config):
        self.root, self.config = Path(root).resolve(), config
        self.inbox, self.outbox, self.work = (self.root / n for n in ('inbox', 'outbox', 'work'))
        for folder in (self.inbox, self.outbox, self.work):
            folder.mkdir(parents=True, exist_ok=True)
        self.events = self.root / 'events.jsonl'
        self.log = self.root / 'log.txt'
        self.began, self.said = time.time(), 0
        self.lock, self.over, self.engine = threading.Lock(), threading.Event(), None
        self.allow('setting the model up', config.get('setup_max_s', 3600))

    # -- talking back -----------------------------------------------------------
    def emit(self, event, **fields):
        with self.lock:
            self.said += 1
            line = json.dumps({'event': event, 'n': self.said, 't': round(time.time(), 1), **fields}, ensure_ascii=False)
            with open(self.events, 'a', encoding='utf-8') as handle:
                handle.write(line + '\n')
            try:
                print(MARK + line, flush=True)
            except BrokenPipeError:  # on the owner's own computer: whoever started this is gone, and with them anybody to take the work
                self.quit()

    def say(self, text):
        self.emit('note', text=text)

    def sh(self, command, times=1, **kwargs):
        """Run a setup command with its output in log.txt; a failure carries the last lines."""
        def once():
            with open(self.log, 'a', encoding='utf-8') as log:
                log.write(f'\n$ {command}\n')
                log.flush()
                done = subprocess.run(command, shell=isinstance(command, str), stdout=log, stderr=subprocess.STDOUT, **kwargs)
            if done.returncode:
                raise RuntimeError(f'{str(command)[:120]} failed:\n{self.tail()}')
        again(once, times)

    def tail(self, chars=1500):
        try:
            return self.log.read_text(encoding='utf-8', errors='replace')[-chars:]
        except OSError:
            return ''

    # -- life of the machine ------------------------------------------------------
    def run(self):
        self.emit('hello', **hardware())
        threading.Thread(target=self.beat, daemon=True).start()
        try:
            self.engine = importlib.import_module(f'engine_{self.config["engine"]}').Engine(self)
            times = self.engine.setup()
            self.emit('ready', setup_s=round(time.time() - self.began, 1), **(times or {}))
            self.serve(self.engine)
        except BaseException as exc:  # the other end must hear why, whatever it was
            self.emit('broken', error=f'{type(exc).__name__}: {exc}'[-1800:], log=self.tail())
        finally:
            self.over.set()
            if self.engine:
                self.engine.close()

    def allow(self, what, seconds):
        """What is being done now, and when it must be over. The other end has a shorter limit; this one is for when nobody is there."""
        self.doing, self.until = what, time.time() + seconds

    def beat(self):
        while not self.over.wait(self.config.get('beat_s', 30)):
            self.emit('beat')
            if time.time() > self.until:
                self.emit('broken', error=f'{self.doing} took too long, so it was ended')
                if self.config.get('on_colab'):
                    release()
                self.quit()

    def quit(self):
        with contextlib.suppress(Exception):
            self.engine.close()  # the model runs in a process of its own
        os._exit(1)

    def serve(self, engine):
        last = time.time()
        while True:
            self.allow('waiting for work', self.config['idle_s'] + 600)
            over = 'told to stop' if (self.inbox / 'stop').exists() else 'its time is over' if time.time() - self.began > self.config['max_s'] else ''
            if over:
                self.emit('bye', why=over)
                return
            job = self.next_job()
            if job:
                self.allow('a job', self.config.get('job_max_s', 2700) + 120)
                self.do(engine, job)
                if not engine.alive():  # mostly a job too big for the card; the others need not fail with it
                    self.allow('loading the model again', self.config.get('setup_max_s', 3600))
                    self.say('The model stopped. Loading it again.')
                    engine.start()
                last = time.time()
                continue
            alive = self.inbox / 'alive'
            last = max(last, alive.stat().st_mtime if alive.exists() else 0)  # files on their way home over a slow line
            if time.time() - last > self.config['idle_s']:
                self.emit('bye', why='no work arrived')
                return
            time.sleep(0.5)

    def next_job(self):
        """The job that arrived first and is all there. Its ticket comes last, so one that does not add up was damaged on the way."""
        for path in sorted(self.inbox.glob('*.json'), key=lambda p: p.stat().st_mtime_ns):
            try:
                job = json.loads(path.read_text(encoding='utf-8'))
            except ValueError:
                if time.time() - path.stat().st_mtime < 60:
                    continue  # still being written
                job = {'id': path.stem, 'parts': [], 'sha256': ''}
            parts = [self.inbox / name for name in job['parts']]
            blob = b''.join(part.read_bytes() for part in parts if part.exists())
            for part in [path, *parts]:
                part.unlink(missing_ok=True)
            if hashlib.sha256(blob).hexdigest() != job['sha256']:
                self.emit('damaged', id=job['id'])
                continue
            (self.work / 'in.tar').write_bytes(blob)
            return job

    def do(self, engine, job):
        began = time.time()
        folder = self.work / job['id']
        shutil.rmtree(folder, ignore_errors=True)
        (folder / 'in').mkdir(parents=True)
        out = folder / 'out'
        out.mkdir()
        with tarfile.open(self.work / 'in.tar') as tar:
            tar.extractall(folder / 'in', filter='data')
        self.emit('started', id=job['id'])
        try:
            extra = engine.run(job, folder / 'in', out) or {}
            files = sorted(p for p in out.rglob('*') if p.is_file())
            if not files:
                raise RuntimeError('the model finished without making a file')
            packed = self.pack(job['id'], out, files)
            self.emit('done', id=job['id'], work_s=round(time.time() - began, 1), **packed, **extra)
        except Exception as exc:
            with open(self.log, 'a', encoding='utf-8') as log:
                log.write(traceback.format_exc())
            self.emit('failed', id=job['id'], work_s=round(time.time() - began, 1), error=f'{type(exc).__name__}: {exc}'[-1500:])
        shutil.rmtree(folder, ignore_errors=True)

    def pack(self, job_id, out, files):
        pack = self.outbox / f'{job_id}.tar'
        with tarfile.open(pack, 'w', dereference=True) as tar:  # what a link points to stays behind on this machine
            for path in files:
                tar.add(path, arcname=path.relative_to(out).as_posix())
        parts, digest = [], hashlib.sha256()
        with open(pack, 'rb') as handle:
            while chunk := handle.read(PART):
                name = f'{job_id}.{len(parts):03d}'
                (self.outbox / name).write_bytes(chunk)
                digest.update(chunk)
                parts.append(name)
        size = pack.stat().st_size
        pack.unlink()
        return {'parts': parts, 'sha256': digest.hexdigest(), 'bytes': size}


def hardware():
    """What this machine really is: Colab may hand out a smaller card than the name suggests."""
    try:
        row = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader,nounits'],
                             capture_output=True, text=True, timeout=30).stdout.strip().splitlines()[0]
        name, memory = (part.strip() for part in row.rsplit(',', 1))
        vram = round(int(memory) / 1024, 1)
    except (OSError, IndexError, ValueError, subprocess.SubprocessError):
        name, vram = '', 0
    return {'gpu_name': name, 'vram_gb': vram, 'disk_free_gb': round(shutil.disk_usage('/').free / 1e9), 'cpus': os.cpu_count()}


def release():
    """Give this Colab machine back from the inside (what google.colab.runtime.unassign does), and do not take silence for an answer."""
    address = os.environ.get('TBE_RUNTIME_ADDR')
    for pause in PAUSES if address else ():
        time.sleep(pause)
        try:
            urllib.request.urlopen(urllib.request.Request(f'http://{address}/unassign', data=b'', method='POST'), timeout=30)
        except OSError:
            continue
        return


def main(root, config):
    worker = Worker(root, config)
    if config.get('on_colab'):
        for old in worker.root.parent.glob('turn-*'):  # another line had this machine before
            if old != worker.root:
                shutil.rmtree(old, ignore_errors=True)
    try:
        worker.run()
    finally:
        told = (Path(root) / 'inbox' / 'stop').exists()
        if config.get('on_colab') and not told:
            time.sleep(config.get('grace_s', 90))  # the other end normally collects the last files and stops the machine first
            release()


if __name__ == '__main__':
    import sys
    main(sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding='utf-8')))
