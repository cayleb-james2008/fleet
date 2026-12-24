"""This computer as the machine, kept to spare capacity: lowest priority, a memory cap, and off the cores the owner keeps free."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import machines
from .machines import GRAPHS, Machine


def free_gb():
    """Memory this computer could give to a job right now."""
    try:
        text = Path('/proc/meminfo').read_text(encoding='ascii')
        return int(re.search(r'MemAvailable:\s+(\d+)', text).group(1)) / 1048576
    except (OSError, AttributeError):
        return 0.0


def has_systemd():
    return shutil.which('systemd-run') and os.environ.get('FLEET_MAKE_PLAIN') != '1'


class LocalMachine(Machine):
    """If the runner dies, the worker notices at its next report that nobody listens, and ends too."""
    where, name = 'this machine', 'this machine'
    balance_before = None

    def __init__(self, room, limits):
        super().__init__(room)
        self.limits, self.unit = limits, f'fleet-make-{self.room.name}'
        self.root = self.room / 'vm'
        self.since = self.assigned = time.time()

    def open(self):
        self.root.mkdir(parents=True, exist_ok=True)
        for path in [*machines.VM.glob('*.py'), *GRAPHS.glob('*.json')]:
            shutil.copyfile(path, self.root / path.name)

    def begin(self, config):
        settings = self.root / 'config.json'
        settings.write_text(json.dumps({**config, 'on_colab': False}), encoding='utf-8')
        command = [config.get('worker_python') or sys.executable, '-u', str(self.root / 'worker.py'), str(self.root), str(settings)]
        self.start(subprocess.Popen(self.fenced(command), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, bufsize=1))

    def fenced(self, command):
        if self.limits.get('cpus') and shutil.which('taskset'):
            command = ['taskset', '-c', self.limits['cpus'], *command]
        if has_systemd():
            return ['systemd-run', '--user', '--pipe', '--wait', '--quiet', '--collect', f'--unit={self.unit}', '-p', 'Nice=19',
                    '-p', 'CPUWeight=1', '-p', 'IOWeight=1', '-p', f'MemoryMax={self.limits["ram_gb"]}G', '-p', 'MemorySwapMax=0', *command]
        return ['nice', '-n', '19', *command]

    def put(self, local, remote):
        target = self.root / remote
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(local, target)

    def fetch(self, remote, local):
        shutil.copyfile(self.root / remote, local)

    def on(self):
        return self.process.poll() is None

    def stop(self):
        self.tell('stop')
        try:
            self.process.wait(timeout=20)
        except (subprocess.TimeoutExpired, AttributeError):
            if has_systemd():
                subprocess.run(['systemctl', '--user', 'stop', self.unit], capture_output=True)
        self.close()
        shutil.rmtree(self.root, ignore_errors=True)
        return True

    def balance(self):
        return None
