"""ComfyUI, headless on this machine: pictures, video, music, sound, voice and 3D all run as a saved graph plus its weights."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import comfy_run
import weights

SOURCE = 'https://github.com/Comfy-Org/ComfyUI'
KINDS = {'.wav': 'AUDIO', '.mp3': 'AUDIO', '.flac': 'AUDIO', '.ogg': 'AUDIO', '.mp4': 'VIDEO', '.webm': 'VIDEO', '.mov': 'VIDEO'}


def graph_for(graph, count):
    """The entry names one graph for every job, or one per number of input files: {"0": "words.json", "1": "picture.json"}."""
    return graph if isinstance(graph, str) else graph[str(count)]


def see_through(path):
    """Is this picture cut out already? One without any see-through spot is not, whatever its format."""
    from PIL import Image
    with Image.open(path) as picture:
        return ('A' in picture.getbands() or 'transparency' in picture.info) and picture.convert('RGBA').getchannel('A').getextrema()[0] < 255


def on_white(path):
    """The same picture without see-through spots. ComfyUI drops them and shows whatever colour lies underneath, mostly black."""
    from PIL import Image, ImageOps
    with Image.open(path) as picture:
        picture = ImageOps.exif_transpose(picture).convert('RGBA')
    flat = path.with_name(f'{path.stem}-white.png')
    Image.alpha_composite(Image.new('RGBA', picture.size, 'white'), picture).convert('RGB').save(flat)
    return flat


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


class Engine:
    def __init__(self, worker):
        self.worker, self.config = worker, worker.config
        self.home = Path(self.config.get('comfy_home') or worker.root / 'ComfyUI')
        self.port = free_port()
        self.server = f'http://127.0.0.1:{self.port}'
        self.process = None

    def setup(self):
        times = {}
        with ThreadPoolExecutor(2) as pool:  # the packages and the weights do not wait for each other
            packages = pool.submit(self.timed, times, 'install_s', self.install)
            files = pool.submit(self.timed, times, 'download_s', lambda: weights.fetch(self.worker, self.home / 'models'))
            packages.result()
            times['download_gb'] = files.result()
        self.timed(times, 'server_s', self.start)
        return times

    @staticmethod
    def timed(times, name, work):
        begun = time.time()
        out = work()
        times[name] = round(time.time() - begun, 1)
        return out

    def install(self):
        """ComfyUI, then what this model adds to it. A machine that ran another model has the first part already."""
        there, needs = (self.home / 'main.py').is_file(), []
        if there and not self.config.get('on_colab'):
            return  # the owner's own ComfyUI is used as it is
        if not there:
            self.worker.say('Setting up ComfyUI.')
            building = self.worker.root / 'comfy-new'  # the weights are already arriving in self.home/models
            self.worker.sh(['git', 'clone', '-q', '--depth', '1', '--branch', self.config['comfy'], SOURCE, str(building)], times=3)
            self.worker.sh(f'mkdir -p "{self.home}" && cp -rn "{building}/." "{self.home}/"')
            needs.append(self.home / 'requirements.txt')
        for address, commit in (self.config.get('nodes') or {}).items():
            folder = self.home / 'custom_nodes' / address.rstrip('/').split('/')[-1]
            if not folder.is_dir():
                self.worker.sh(['git', 'clone', '-q', address, str(folder)], times=3)
                self.worker.sh(['git', '-C', str(folder), 'checkout', '-q', commit])
                needs.append(folder / 'requirements.txt')
        wanted = [arg for path in needs if path.is_file() for arg in ('-r', str(path))] + self.config.get('pip', [])
        if wanted:
            self.worker.sh(['uv', 'pip', 'install', '-q', '--system', '--break-system-packages', *wanted], times=3)
        for command in self.config.get('before', []):
            self.worker.sh(command, cwd=self.home)

    def start(self):
        self.worker.say('Starting ComfyUI.')
        # --disable-metadata: prompts and graphs must not travel inside files that ship in a game.
        command = [sys.executable, 'main.py', '--listen', '127.0.0.1', '--port', str(self.port), '--disable-auto-launch', '--disable-metadata',
                   *self.config.get('comfy_flags', [])]
        self.process = subprocess.Popen(command, cwd=self.home, stdout=open(self.worker.log, 'a'), stderr=subprocess.STDOUT,
                                        env={**os.environ, 'PYTHONUNBUFFERED': '1'})
        until = time.time() + 300
        while time.time() < until:
            if self.process.poll() is not None:
                raise RuntimeError(f'ComfyUI stopped while starting:\n{self.worker.tail()}')
            try:
                urllib.request.urlopen(f'{self.server}/api/system_stats', timeout=5).read()
                return
            except OSError:
                time.sleep(0.5)
        raise RuntimeError(f'ComfyUI did not start:\n{self.worker.tail()}')

    def run(self, job, inputs, out):
        given = sorted(inputs.iterdir())
        text = (self.worker.root / Path(graph_for(self.config['graph'], len(given))).name).read_text(encoding='utf-8')
        graph, wants_cutout = json.loads(text), '{{CUTOUT}}' in text
        lowered = {k: most for k, most in self.config.get('at_most', {}).items() if job['options'][k] > most}  # what this card has the memory for
        options = {**job['options'], **lowered}
        values = {**self.config.get('fill', {}), 'PROMPT': job['prompt'], **{k.upper(): v for k, v in options.items()}, 'COUNT': len(given)}
        if wants_cutout:
            values['CUTOUT'] = see_through(given[0])
        kinds = [KINDS.get(path.suffix, 'IMAGE') for path in given]
        names = self.config.get('input_names') or [f'IN{i}_{kind}' for i, kind in enumerate(kinds, 1)]
        for name, kind, path in zip(names, kinds, given):
            values[name] = str(on_white(path) if kind == 'IMAGE' and not wants_cutout and see_through(path) else path)
        try:
            done = comfy_run.run(self.server, graph, values, out, timeout=self.config.get('job_max_s', 2700))
        except SystemExit as exc:
            raise RuntimeError(str(exc)) from None
        except OSError as exc:
            if self.alive():
                raise
            raise RuntimeError(f'ComfyUI ended during this job, mostly for lack of memory ({exc}):\n{self.worker.tail(600)}') from None
        return {'model_s': done['seconds'], **({'lowered_for_this_card': lowered} if lowered else {})}

    def alive(self):
        return bool(self.process) and self.process.poll() is None

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(20)
            except subprocess.TimeoutExpired:
                self.process.kill()  # the next line on this machine needs the card's memory
