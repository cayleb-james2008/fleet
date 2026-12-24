"""The two places a job can run. Both speak the same small file protocol to vm/worker.py: inbox in, outbox and events out."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import queue
import secrets
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

from .colab import ColabError

VM = Path(__file__).resolve().parent / 'vm'
GRAPHS = Path(__file__).resolve().parent / 'graphs'
MARK = '@@FLEET '
REMOTE = 'content/fleet'
PART = 32 * 1024 * 1024
BOOT = '''import base64, io, json, os, sys, tarfile
os.makedirs('/{root}', exist_ok=True)
tarfile.open(fileobj=io.BytesIO(base64.b64decode('{code}'))).extractall('/{root}', filter='data')
sys.path.insert(0, '/{root}')
for name in os.listdir('/{root}'):
    sys.modules.pop(name.removesuffix('.py'), None)  # what the line before this one loaded
import worker
worker.main('/{root}', json.loads(base64.b64decode('{config}')))
'''


def bundle():
    """Our own machine-side code and graphs, packed small enough to travel inside the first command."""
    blob = io.BytesIO()
    with tarfile.open(fileobj=blob, mode='w:xz') as tar:
        for path in sorted([*VM.glob('*.py'), *GRAPHS.glob('*.json')]):
            tar.add(path, arcname=path.name)
    return blob.getvalue()


def pack_job(folder, job, room):
    """One job as numbered parts plus a small ticket naming them; the ticket goes last, so half a job is never picked up."""
    blob = io.BytesIO()
    with tarfile.open(fileobj=blob, mode='w') as tar:
        for name in job['inputs']:
            tar.add(folder / 'in' / name, arcname=name)
    data, parts = blob.getvalue(), []
    for i in range(0, len(data), PART):
        part = room / f'{job["id"]}.in{len(parts):03d}'
        part.write_bytes(data[i:i + PART])
        parts.append(part)
    ticket = room / f'{job["id"]}.json'
    keep = ('id', 'type', 'prompt', 'inputs', 'options')
    ticket.write_text(json.dumps({**{k: job[k] for k in keep}, 'parts': [p.name for p in parts],
                                  'sha256': hashlib.sha256(data).hexdigest()}), encoding='utf-8')
    return [*parts, ticket]


class Machine:
    """Shared half: reads events from the worker's output, or from its events file if that line drops."""
    where = gpu = ''
    rate = 0.0

    def __init__(self, room):
        self.room = Path(room)
        self.room.mkdir(parents=True, exist_ok=True)
        self.events = queue.Queue()
        self.process = None
        self.seen = 0
        self.log = open(self.room / 'machine.log', 'a', encoding='utf-8')

    def _listen(self):
        for line in self.process.stdout:
            if line.startswith(MARK):
                self._take(line[len(MARK):])
            else:
                self.log.write(line)
        self.process.wait()
        self.events.put({'event': 'line-dropped'})

    def _take(self, line):
        try:
            event = json.loads(line)
        except ValueError:
            return
        self.seen += 1
        self.events.put(event)

    def start(self, process):
        self.process = process
        self.listener = threading.Thread(target=self._listen, daemon=True)
        self.listener.start()

    def next_event(self, timeout):
        try:
            return self.events.get(timeout=timeout)
        except queue.Empty:
            return None

    def catch_up(self):
        """After the live line dropped: read what the worker wrote down since. Returns False when the machine is gone."""
        copy = self.room / 'events.jsonl'
        try:
            self.fetch('events.jsonl', copy)
            lines = copy.read_text(encoding='utf-8').splitlines()
        except (ColabError, OSError):
            return False
        for line in lines[self.seen:]:
            self._take(line)
        return True

    def last_words(self):
        """What the machine printed before it went away, for whoever asks why."""
        self.log.flush()
        said = (self.room / 'machine.log').read_text(encoding='utf-8', errors='replace').strip()
        return said.splitlines()[-1][-300:] if said else ''

    def send(self, folder, job):
        for path in pack_job(folder, job, self.room):
            self.put(path, f'inbox/{path.name}')
            path.unlink()

    def collect(self, event, dest):
        """Fetch a finished job's files, check they arrived whole, and unpack them."""
        blob = io.BytesIO()
        for part in event['parts']:
            local = self.room / part
            self.fetch(f'outbox/{part}', local)
            blob.write(local.read_bytes())
            local.unlink()
        if hashlib.sha256(blob.getvalue()).hexdigest() != event['sha256']:
            raise ColabError('error', 'the files arrived damaged')
        blob.seek(0)
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=blob) as tar:
            tar.extractall(dest, filter='data')
        return sorted(p for p in dest.rglob('*') if p.is_file())

    def close(self):
        if self.process:
            if self.process.poll() is None:
                self.process.terminate()
            self.listener.join(10)
            self.process.stdout.close()
        self.log.close()


class ColabMachine(Machine):
    where = 'colab'

    def __init__(self, room, colab, name, gpu):
        super().__init__(room)
        self.colab, self.name, self.gpu, self.endpoint = colab, name, gpu, None
        self.root = f'{REMOTE}/turn-{secrets.token_hex(3)}'  # the next line on this machine starts in a folder of its own

    def open(self, high_mem=False):
        """Ask Google for the card. The account's hourly rate before and after tells what this machine costs."""
        before = self.colab.usage()
        self.balance_before, self.rate = before['balance'], None
        self.endpoint = self.colab.new(self.name, self.gpu, high_mem)
        self.since = self.assigned = time.time()
        try:
            self.rate = round(max(self.colab.usage()['rate'] - before['rate'], 0.0), 2)
        except ColabError:
            pass  # the machine is ours and must be used or stopped; its units are then reported as not measured

    def take_over(self, offer):
        """Go on with a machine another line rented. Its time and units count for this line from now."""
        self.endpoint, self.rate, self.since, self.balance_before = (offer[k] for k in ('endpoint', 'rate', 'since', 'balance'))
        self.assigned = time.time()

    def begin(self, config):
        script = self.room / 'boot.py'
        config = {**config, 'on_colab': True, 'comfy_home': f'/{REMOTE}/ComfyUI'}
        script.write_text(BOOT.format(root=self.root, code=base64.b64encode(bundle()).decode(),
                                      config=base64.b64encode(json.dumps(config).encode()).decode()), encoding='utf-8')
        self.start(self.colab.stream(self.name, script, self.log))

    def put(self, local, remote):
        self.colab.upload(self.name, local, f'{self.root}/{remote}')

    def fetch(self, remote, local):
        self.colab.download(self.name, f'{self.root}/{remote}', local)

    def rest(self):
        """End our own work there but keep the machine. True when the model is closed and the next line can start."""
        if self.process.poll() is None:
            word = self.room / 'stop'
            word.write_text('stop', encoding='ascii')
            try:
                self.put(word, 'inbox/stop')
                self.process.wait(60)
            except (ColabError, subprocess.TimeoutExpired):
                return False
        return True

    def stop(self):
        gone = self.colab.stop(self.name, self.endpoint)
        self.close()
        return gone

    def balance(self):
        try:
            return self.colab.usage()['balance']
        except ColabError:
            return None


class LocalMachine(Machine):
    """This computer, kept to spare capacity: lowest priority, a memory cap, and off the cores the owner keeps free."""
    where, name, assigned = 'this machine', 'this machine', 0
    balance_before = None

    def __init__(self, room, limits):
        super().__init__(room)
        self.limits, self.unit = limits, f'fleet-make-{self.room.name}'
        self.root = self.room / 'vm'

    def open(self):
        self.assigned = time.time()
        self.root.mkdir(parents=True, exist_ok=True)
        for path in [*VM.glob('*.py'), *GRAPHS.glob('*.json')]:
            shutil.copyfile(path, self.root / path.name)

    def begin(self, config):
        settings = self.root / 'config.json'
        settings.write_text(json.dumps({**config, 'on_colab': False}), encoding='utf-8')
        command = [config.get('worker_python') or sys.executable, '-u', str(self.root / 'worker.py'), str(self.root), str(settings)]
        self.start(subprocess.Popen(self.fenced(command), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=self.log,
                                    text=True, bufsize=1))

    def fenced(self, command):
        if self.limits.get('cpus') and shutil.which('taskset'):
            command = ['taskset', '-c', self.limits['cpus'], *command]
        if shutil.which('systemd-run') and os.environ.get('FLEET_MAKE_PLAIN') != '1':
            return ['systemd-run', '--user', '--pipe', '--wait', '--quiet', '--collect', f'--unit={self.unit}', '-p', 'Nice=19',
                    '-p', 'CPUWeight=1', '-p', 'IOWeight=1', '-p', f'MemoryMax={self.limits["ram_gb"]}G', '-p', 'MemorySwapMax=0', *command]
        return ['nice', '-n', '19', *command]

    def put(self, local, remote):
        target = self.root / remote
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(local, target)

    def fetch(self, remote, local):
        shutil.copyfile(self.root / remote, local)

    def stop(self):
        (self.root / 'inbox').mkdir(parents=True, exist_ok=True)
        (self.root / 'inbox' / 'stop').touch()
        try:
            self.process.wait(timeout=20)
        except (subprocess.TimeoutExpired, AttributeError):
            if shutil.which('systemctl') and os.environ.get('FLEET_MAKE_PLAIN') != '1':
                subprocess.run(['systemctl', '--user', 'stop', self.unit], capture_output=True)
        self.close()
        shutil.rmtree(self.root, ignore_errors=True)
        return True

    def balance(self):
        return None
