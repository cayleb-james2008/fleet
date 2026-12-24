"""Models without ComfyUI nodes: one small file per model, script_<name>.py, with load(config) and make(job, files, out).

It runs in a Python environment of its own, so its packages cannot upset ours. It loads once and then takes one job after another.
On the owner's computer the environment and the model files stay in config['keep'] between runs.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import weights

UV = 'uv==0.13.12'  # the version every entry's packages were resolved with


class Engine:
    def __init__(self, worker):
        self.worker, self.config = worker, worker.config
        self.keep = Path(self.config.get('keep') or worker.root)
        self.folder = self.keep / self.config.get('folder', '')  # where the model's own code sits, if it brings any
        self.process = None

    def setup(self):
        begun = time.time()
        self.keep.mkdir(parents=True, exist_ok=True)
        python = self.install()
        installed = time.time()
        moved = weights.fetch(self.worker, self.keep / 'model')
        fetched = time.time()
        self.python = python
        self.start()
        return {'install_s': round(installed - begun, 1), 'download_s': round(fetched - installed, 1), 'download_gb': moved,
                'load_s': round(time.time() - fetched, 1)}

    def start(self):
        """Load the model, at first or again after a job was too much for it."""
        self.close()
        self.worker.say('Loading the model.')
        settings = self.worker.root / 'script.json'
        settings.write_text(json.dumps({**self.config, 'home': str(self.keep / 'model')}), encoding='utf-8')
        env = {**os.environ, 'HF_HUB_DISABLE_PROGRESS_BARS': '1', 'PYTHONPATH': str(self.folder),
               **{k: os.path.expandvars(v) for k, v in self.config.get('env', {}).items()}}
        with open(self.worker.log, 'a') as log:
            self.process = subprocess.Popen([self.python, '-u', str(self.worker.root / 'host.py'), f'script_{self.config["script"]}', str(settings)],
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True, cwd=self.folder, env=env,
                                            start_new_session=True)
        self.answer()

    def alive(self):
        return bool(self.process) and self.process.poll() is None

    def install(self):
        """The model's own environment. What was installed is written down, so an unchanged one is used as it is."""
        recipe = json.dumps([self.config.get(k) for k in ('before', 'python', 'pip', 'python_path')])
        room, note = self.keep / 'env', self.keep / 'installed.json'
        python = str(self.keep / self.config['python_path']) if 'python_path' in self.config else str(room / 'bin/python')
        if note.is_file() and note.read_text(encoding='utf-8') == recipe:
            return python
        self.worker.say('Installing what the model needs.')
        if self.config.get('on_colab'):
            self.worker.sh([sys.executable, '-m', 'pip', 'install', '-q', UV], times=3)
        for command in self.config.get('before', []):
            self.worker.sh(command, cwd=self.keep)
        if 'python_path' not in self.config:
            self.worker.sh(['uv', 'venv', '-q', '--clear', '--python', self.config['python'], str(room)])
            self.worker.sh(['uv', 'pip', 'install', '-q', '--python', python, *self.config['pip']], times=3)
        note.write_text(recipe, encoding='utf-8')
        return python

    def answer(self):
        """The script's reply to the last thing it was asked."""
        line = self.process.stdout.readline()
        if not line:
            self.process.wait()
            raise RuntimeError(f'the model ended, mostly for lack of memory:\n{self.worker.tail()}')
        reply = json.loads(line)
        if 'error' in reply:
            raise RuntimeError(reply['error'])
        return reply

    def run(self, job, inputs, out):
        self.process.stdin.write(json.dumps({'job': job, 'inputs': str(inputs), 'out': str(out)}) + '\n')
        self.process.stdin.flush()
        return self.answer()

    def close(self):
        if not self.process:
            return
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGTERM)  # with whatever the script started itself
        self.process.communicate()
        self.process = None
