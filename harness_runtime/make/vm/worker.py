"""Runs on the machine that does the work: set the model up once, then take jobs from inbox/ until none are left.

Talks back in two ways that say the same thing: lines on stdout (live) and events.jsonl (if the line drops).
If nobody sends work or stops the machine, it ends itself, so a crash at the other end cannot keep a bill running.
"""
from __future__ import annotations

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


class Worker:
    def __init__(self, root, config):
        self.root, self.config = Path(root).resolve(), config
        self.inbox, self.outbox, self.work = (self.root / n for n in ('inbox', 'outbox', 'work'))
        for folder in (self.inbox, self.outbox, self.work):
            folder.mkdir(parents=True, exist_ok=True)
        self.events = self.root / 'events.jsonl'
        self.log = self.root / 'log.txt'
        self.began = time.time()
        self.lock, self.over = threading.Lock(), threading.Event()

    # -- talking back -----------------------------------------------------------
    def emit(self, event, **fields):
        line = json.dumps({'event': event, 't': round(time.time(), 1), **fields}, ensure_ascii=False)
        with self.lock:
            with open(self.events, 'a', encoding='utf-8') as handle:
                handle.write(line + '\n')
            print(MARK + line, flush=True)

    def say(self, text):
        self.emit('note', text=text)

    def sh(self, command, **kwargs):
        """Run a setup command with its output in log.txt; a failure carries the last lines."""
        with open(self.log, 'a', encoding='utf-8') as log:
            log.write(f'\n$ {command}\n')
            log.flush()
            done = subprocess.run(command, shell=isinstance(command, str), stdout=log, stderr=subprocess.STDOUT, **kwargs)
        if done.returncode:
            raise RuntimeError(f'{str(command)[:120]} failed:\n{self.tail()}')

    def tail(self, chars=1500):
        try:
            return self.log.read_text(encoding='utf-8', errors='replace')[-chars:]
        except OSError:
            return ''

    # -- life of the machine ------------------------------------------------------
    def run(self):
        self.emit('hello', **hardware())
        threading.Thread(target=self.beat, daemon=True).start()
        engine = None
        try:
            engine = importlib.import_module(f'engine_{self.config["engine"]}').Engine(self)
            times = engine.setup()
            self.emit('ready', setup_s=round(time.time() - self.began, 1), **(times or {}))
            self.serve(engine)
        except BaseException as exc:  # the other end must hear why, whatever it was
            self.emit('broken', error=f'{type(exc).__name__}: {exc}'[-1800:], log=self.tail())
        finally:
            self.over.set()
            if engine:
                engine.close()

    def beat(self):
        while not self.over.wait(30):
            self.emit('beat')

    def serve(self, engine):
        last = time.time()
        while True:
            job = self.next_job()
            if job:
                self.do(engine, job)
                last = time.time()
                continue
            if (self.root / 'inbox' / 'stop').exists():
                self.emit('bye', why='told to stop')
                return
            if time.time() - last > self.config['idle_s'] or time.time() - self.began > self.config['max_s']:
                self.emit('bye', why='no work arrived')
                return
            time.sleep(0.5)

    def next_job(self):
        for path in sorted(self.inbox.glob('*.json')):
            try:
                job = json.loads(path.read_text(encoding='utf-8'))
                blob = b''.join((self.inbox / name).read_bytes() for name in job['parts'])
            except (OSError, ValueError):
                continue  # still arriving
            if hashlib.sha256(blob).hexdigest() != job['sha256']:
                continue
            pack = self.work / 'in.tar'
            pack.write_bytes(blob)
            path.unlink()
            for name in job['parts']:
                (self.inbox / name).unlink()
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
        with tarfile.open(pack, 'w') as tar:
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
    """Give this Colab machine back from the inside (what google.colab.runtime.unassign does)."""
    address = os.environ.get('TBE_RUNTIME_ADDR')
    if address:
        urllib.request.urlopen(urllib.request.Request(f'http://{address}/unassign', data=b'', method='POST'), timeout=30)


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
