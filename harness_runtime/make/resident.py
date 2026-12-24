"""The LLM that stays on, served from this computer. Colab is only for work that ends, so nothing is ever served from there."""
from __future__ import annotations

import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import entries
from .here import free_gb
from .line import SETTINGS

UNIT = 'fleet-make-local-llm'


def ready(url):
    try:
        with urllib.request.urlopen(f'{url}/health', timeout=2) as answer:
            return answer.status == 200
    except (urllib.error.URLError, OSError):
        return False


def act(root, action):
    book = entries.load(root)
    resident, settings = book['settings'].get('resident'), {**SETTINGS, **book['settings']}
    if not resident:
        raise ValueError('no always-on LLM is set up here: add settings.resident to models.json in the make state folder')
    url = f'http://127.0.0.1:{resident["port"]}'
    doc = {'model': resident['title'], 'url': f'{url}/v1', 'state': 'on' if ready(url) else 'off'}
    if action == 'status':
        return doc
    if action == 'stop':
        subprocess.run(['systemctl', '--user', 'stop', UNIT], capture_output=True)
        return {**doc, 'state': 'on' if ready(url) else 'off'}
    if action != 'start':
        raise ValueError('use start, stop or status')
    if doc['state'] == 'on':
        return doc
    model = Path(resident['file']).expanduser()
    if not model.is_file():
        raise ValueError(f'the model file is not here: {model}')
    spare = free_gb() - settings['keep_free_gb']
    if spare < resident['ram_gb']:
        raise ValueError(f'this computer has {max(spare, 0):.0f} GB to spare and {resident["title"]} needs {resident["ram_gb"]}')
    server = shutil.which(resident.get('server', 'llama-server'))
    if not server:
        raise ValueError('llama-server is not installed')
    fence = ['taskset', '-c', settings['cpus']] if settings['cpus'] and shutil.which('taskset') else []
    # Lowest priority and a memory cap: whatever else this computer does comes first.
    done = subprocess.run(['systemd-run', '--user', '--collect', '--quiet', f'--unit={UNIT}', '-p', 'Nice=19', '-p', 'CPUWeight=1', '-p', 'IOWeight=1',
                           '-p', f'MemoryMax={resident["ram_gb"]}G', '-p', 'MemorySwapMax=0', *fence, server, '--model', str(model),
                           '--host', '127.0.0.1', '--port', str(resident['port']), '--alias', resident.get('alias', 'local'),
                           *map(str, resident.get('args', []))], capture_output=True, text=True)
    if done.returncode:
        raise ValueError(f'could not start it: {done.stderr.strip()[-300:]}')
    until = time.time() + 180
    while time.time() < until and not ready(url):
        if subprocess.run(['systemctl', '--user', 'is-active', '--quiet', UNIT]).returncode:
            raise ValueError(f'{resident["title"]} stopped while loading; see: journalctl --user -u {UNIT}')
        time.sleep(1)
    return {**doc, 'state': 'on' if ready(url) else 'loading'}
