"""A machine that does the work, seen from here. It speaks a small file protocol with vm/worker.py: inbox in, outbox and events out."""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import queue
import secrets
import tarfile
import threading
import time
from pathlib import Path

from .colab import ColabError, clean
from .entries import workflows

VM = Path(__file__).resolve().parent / 'vm'
GRAPHS = Path(__file__).resolve().parent / 'graphs'
MARK = '@@FLEET '
REMOTE = 'content/fleet'
PART = 8 * 1024 * 1024  # Google's command gives each send 30 seconds, so a slow line needs small parts
SIGN_S = 90             # how often the worker hears from us while files take long to come home
BOOT = '''import base64, io, json, os, sys, tarfile
os.makedirs('/{root}', exist_ok=True)
tarfile.open(fileobj=io.BytesIO(base64.b64decode('{code}'))).extractall('/{root}', filter='data')
sys.path.insert(0, '/{root}')
for name in os.listdir('/{root}'):
    sys.modules.pop(name.removesuffix('.py'), None)  # what the line before this one loaded
import worker
worker.main('/{root}', json.loads(base64.b64decode('{config}')))
'''


def luggage(config):
    """What the machine needs of ours: its code and Fleet's workflows, then the model's own workflow if that is kept elsewhere."""
    return [*sorted([*VM.glob('*.py'), *GRAPHS.glob('*.json')]), *(path for path in workflows(config) if path.is_absolute())]


def bundle(config):
    """All of it packed small enough to travel inside the first command."""
    blob = io.BytesIO()
    with tarfile.open(fileobj=blob, mode='w:xz') as tar:
        for path in luggage(config):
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
    keep = ('id', 'type', 'prompt', 'inputs', 'called', 'options')
    ticket.write_text(json.dumps({**{k: job.get(k) for k in keep}, 'parts': [p.name for p in parts],
                                  'sha256': hashlib.sha256(data).hexdigest()}), encoding='utf-8')
    return [*parts, ticket]


class Machine:
    """Shared half. Reports arrive on a live line, or from the file the worker keeps when that line drops, goes quiet or skips some."""
    where = gpu = ''
    rate = 0.0
    endpoint = None

    def __init__(self, room):
        self.room = Path(room)
        self.room.mkdir(parents=True, exist_ok=True)
        self.events, self.lock = queue.Queue(), threading.Lock()
        self.process, self.listeners = None, []
        self.seen, self.gap, self.said_bye = 0, False, False  # number of the last report taken; are some missing before the newest; is it over
        self.heard = self.signed = time.time()
        self.log = open(self.room / 'machine.log', 'a', encoding='utf-8')

    # -- listening ----------------------------------------------------------------
    def start(self, process):
        self.process, self.heard = process, time.time()
        self.listeners = [threading.Thread(target=work, daemon=True) for work in (self._listen, *((self._grumble,) if process.stderr else ()))]
        for listener in self.listeners:
            listener.start()

    def _listen(self):
        for line in self.process.stdout:
            if line.startswith(MARK):
                self._take(line[len(MARK):], live=True)
            else:
                self.log.write(clean(line) + '\n')
        self.process.wait()
        self.events.put({'event': 'line-dropped'})

    def _grumble(self):
        for line in self.process.stderr:
            self.log.write(clean(line) + '\n')

    def _take(self, line, live=False):
        """One report, unless it came the other way before. The live line may lose some; then the file has to tell what they said."""
        try:
            event = json.loads(line)
        except ValueError:
            return False
        with self.lock:
            if event['n'] <= self.seen:
                return False
            if live and event['n'] > self.seen + 1:
                self.gap = True
                return False
            self.seen, self.heard = event['n'], time.time()
            self.said_bye = self.said_bye or event['event'] == 'bye'
            self.events.put(event)
        return True

    def next_event(self, timeout):
        try:
            return self.events.get(timeout=timeout) if timeout else self.events.get_nowait()
        except queue.Empty:
            return None

    def catch_up(self):
        """Read what the worker wrote down since. Returns how many reports are new, or None when it could not be reached."""
        copy = self.room / 'events.jsonl'
        try:
            self.fetch('events.jsonl', copy)
            lines = copy.read_text(encoding='utf-8').split('\n')
        except (ColabError, OSError):
            return None
        self.gap = False
        return sum(self._take(line) for line in lines)

    def last_words(self):
        """What the machine printed before it went away, for whoever asks why."""
        with contextlib.suppress(ValueError):
            self.log.flush()
        said = (self.room / 'machine.log').read_text(encoding='utf-8', errors='replace').strip()
        return clean(said.splitlines()[-1])[-300:] if said else ''

    # -- files ----------------------------------------------------------------------
    def send(self, folder, job):
        for path in pack_job(folder, job, self.room):
            self.put(path, f'inbox/{path.name}')
            path.unlink()

    def collect(self, event, dest):
        """Fetch a finished job's files, check they arrived whole, and unpack them. What has arrived need not come again."""
        blob, here = io.BytesIO(), [self.room / part for part in event['parts']]
        for part in here:
            self.sign_of_life()
            if not part.is_file():
                try:
                    self.fetch(f'outbox/{part.name}', part)
                except (ColabError, OSError):
                    part.unlink(missing_ok=True)
                    raise
            blob.write(part.read_bytes())
        for part in here:
            part.unlink()
        if hashlib.sha256(blob.getvalue()).hexdigest() != event['sha256']:
            raise ColabError('error', 'the files arrived damaged')
        blob.seek(0)
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=blob) as tar:
            tar.extractall(dest, filter='data')
        return sorted(p for p in dest.rglob('*') if p.is_file())

    def tell(self, word):
        """Leave the worker a word: `stop` ends it after the job it is on, `alive` keeps it from thinking nobody is there."""
        note = self.room / word
        note.write_text(word, encoding='ascii')
        try:
            self.put(note, f'inbox/{word}')
        except (ColabError, OSError):
            return False
        self.signed = time.time()
        return True

    def sign_of_life(self):
        if time.time() - self.signed > SIGN_S:
            self.tell('alive')

    def close(self):
        if self.process:
            if self.process.poll() is None:
                self.process.terminate()
            for listener in self.listeners:
                listener.join(10)
            self.process.stdout.close()
            if self.process.stderr:
                self.process.stderr.close()
        self.log.close()


class ColabMachine(Machine):
    where = 'colab'

    def __init__(self, room, colab, name, gpu, high_mem=False):
        super().__init__(room)
        self.colab, self.name, self.gpu, self.high_mem = colab, name, gpu, high_mem
        self.asked = self.since = self.assigned = time.time()
        self.rate = self.balance_before = None
        self.root = f'{REMOTE}/turn-{secrets.token_hex(3)}'  # the next line on this machine starts in a folder of its own

    def note(self):
        """All that is needed to shut this machine down and book it, should nobody be left who knows it."""
        return {'name': self.name, 'gpu': self.gpu, 'high_mem': self.high_mem, 'asked': self.asked, 'endpoint': self.endpoint, 'since': self.since,
                'assigned': self.assigned, 'rate': self.rate, 'balance': self.balance_before}

    def open(self):
        """Ask Google for the card."""
        self.endpoint = self.colab.new(self.name, self.gpu, self.high_mem)
        self.since = self.assigned = time.time()

    def measure(self, before):
        """What this machine costs an hour: the account's rate now less the rate before. Not known if another machine came or went meanwhile."""
        for _ in range(3):
            with contextlib.suppress(ColabError):
                now = self.colab.usage()
                if now['machines'] == before['machines'] + 1 and now['rate'] > before['rate']:
                    self.rate = round(now['rate'] - before['rate'], 2)
                    return
            time.sleep(self.colab.pause / 2)

    def take_over(self, offer):
        """Go on with a machine another line rented. Its time and units count for this line from now."""
        self.endpoint, self.rate, self.asked, self.since, self.balance_before = (offer[k] for k in ('endpoint', 'rate', 'asked', 'since', 'balance'))
        self.assigned = time.time()

    def begin(self, config):
        script = self.room / 'boot.py'
        config = {**config, 'on_colab': True, 'comfy_home': f'/{REMOTE}/ComfyUI'}
        script.write_text(BOOT.format(root=self.root, code=base64.b64encode(bundle(config)).decode(),
                                      config=base64.b64encode(json.dumps(config).encode()).decode()), encoding='utf-8')
        self.start(self.colab.stream(self.name, script))

    def put(self, local, remote):
        self.colab.upload(self.name, local, f'{self.root}/{remote}')

    def fetch(self, remote, local):
        self.colab.download(self.name, f'{self.root}/{remote}', local)

    def on(self):
        """What Google says: True, False, or None when it cannot be asked now. Asking also mends a lost record of the machine's name."""
        try:
            return bool(self.colab.granted(self.name, self.gpu, self.high_mem))
        except ColabError:
            return None

    def rest(self):
        """End our own work there but keep the machine. True when the model is closed and the next line can start."""
        until = time.time() + 60
        if not self.tell('stop'):
            return False
        while time.time() < until:
            if self.said_bye and self.process.poll() is not None:
                return True
            if self.process.poll() is not None and self.catch_up() is None:
                return False
            time.sleep(0.2)
        return False

    def stop(self):
        if not self.endpoint:
            with contextlib.suppress(ColabError):
                self.endpoint = self.colab.granted(self.name, self.gpu, self.high_mem) or None
        gone = self.colab.stop(self.name, self.endpoint)
        self.close()
        return gone

    def balance(self):
        try:
            return self.colab.usage()['balance']
        except ColabError:
            return None
