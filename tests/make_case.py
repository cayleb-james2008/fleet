"""Shared ground for the `fleet make` tests: a state folder, a pretend model, and a stand-in for Google's command."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FAKES = ROOT / 'tests' / 'make_fakes'
VM = ROOT / 'harness_runtime' / 'make' / 'vm'  # what runs on the machine itself

if sys.platform != 'win32':
    from harness_runtime.make import api, machines  # noqa: E402
    from harness_runtime.make.colab import Colab  # noqa: E402
    from harness_runtime.make.line import Line  # noqa: E402
    from harness_runtime.make.store import Store  # noqa: E402
PRETEND = {'type': 'picture', 'title': 'Pretend', 'license': 'MIT', 'engine': 'pretend', 'vram_gb': 20, 'inputs': [0, 3], 'files': 'any', 'beat_s': 0.2,
           'options': {'count': 1, 'seconds': 0.0, 'seed': 1, 'fast': False}}


class ScriptCase(unittest.TestCase):
    """Ground for a script of the machine that is tested by itself."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)


@unittest.skipIf(sys.platform == 'win32', "Google's colab command needs Linux or macOS")
class MakeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.cloud, self.root, self.out = self.base / 'cloud', self.base / 'state', self.base / 'out'
        self.cloud.mkdir()
        self.plan(G4='ok')
        code = self.base / 'vm'
        shutil.copytree(machines.VM, code, ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copyfile(FAKES / 'engine_pretend.py', code / 'engine_pretend.py')
        colab = self.base / 'colab'
        colab.write_text(f'#!/bin/sh\nexec {sys.executable} {FAKES / "colab.py"} "$@"\n')
        colab.chmod(0o755)
        self.models(pretend={})
        for patch in (mock.patch.dict(os.environ, {'FAKE_COLAB': str(self.cloud), 'FLEET_COLAB': str(colab), 'FLEET_MAKE_PLAIN': '1'}),
                      mock.patch.object(machines, 'VM', code), mock.patch.object(signal, 'signal'), mock.patch.object(Colab, 'pause', 0.05)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.switch_off)

    def switch_off(self):
        """No program of a machine outlives its test."""
        for machine in self.on().values():
            for pid in machine['pids']:
                try:
                    os.killpg(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass

    # -- setting the scene
    def plan(self, **plan):
        (self.cloud / 'plan.json').write_text(json.dumps(plan))

    def network(self, on):
        flag = self.cloud / 'offline'
        flag.unlink(missing_ok=True) if on else flag.touch()

    def models(self, settings=None, **changes):
        path = self.root / 'make' / 'models.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        pictures = [name for name, change in changes.items() if change.get('type', 'picture') == 'picture']
        path.write_text(json.dumps({'defaults': {'picture': pictures}, 'models': {k: {**PRETEND, **v} for k, v in changes.items()},
                                    'settings': {'linger_s': 0.2, 'retry_s': 0.2, 'give_up_s': 0.5, 'keep_free_gb': 0, 'cpus': '', **(settings or {})}}))

    def machine(self, name, by='fleet', gpu='G4', endpoint='e1'):
        """A machine that is on at Google, whoever asked for it."""
        path = self.cloud / 'machines.json'
        doc = json.loads(path.read_text()) if path.exists() else {}
        path.write_text(json.dumps({**doc, endpoint: {'gpu': gpu, 'id': name, 'by': by, 'started': time.time(), 'pids': []}}))

    # -- doing
    def submit(self, prompt='a fox', **kw):
        """Hand a job in without starting a runner process: the test runs the line itself, in the open."""
        with mock.patch.object(api, 'start_runner'):
            return api.submit(self.root, None if 'model' in kw else 'picture', prompt, out=str(self.out), **kw)

    def run_line(self, model='pretend'):
        Line(self.root, model).run()

    def start(self, model='pretend'):
        thread = threading.Thread(target=self.run_line, args=(model,))
        thread.start()
        self.addCleanup(thread.join, 40)
        return thread

    def start_real_runner(self):
        """A process of its own, which a test can kill."""
        code = ('import sys; sys.path[:0] = [%r]\nfrom pathlib import Path\nfrom harness_runtime.make import colab, machines\nmachines.VM = Path(%r)\ncolab.Colab.pause = 0.05\n'
                'from harness_runtime.make.line import Line\nLine(%r, "pretend").run()') % (str(ROOT), str(self.base / 'vm'), str(self.root))
        runner = subprocess.Popen([sys.executable, '-c', code], start_new_session=True)
        self.addCleanup(runner.wait)
        self.addCleanup(runner.kill)
        return runner

    def until(self, true, seconds=20):
        end = time.time() + seconds
        while not true():
            self.assertLess(time.time(), end, 'waited in vain')
            time.sleep(0.02)

    def wait_for(self, job, state, seconds=20):
        self.until(lambda: self.job(job)['state'] == state, seconds)

    # -- looking
    def job(self, job):
        return Store(self.root).load(job['id'])

    def rows(self, name):
        path = self.cloud / name
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def calls(self, name):
        return [row for row in self.rows('calls.log') if row[0] == name]

    def on(self):
        """Machines that are on at Google right now, whoever knows about them."""
        path = self.cloud / 'machines.json'
        return json.loads(path.read_text()) if path.exists() else {}

    def granted(self):
        """How many machines Google handed out to Fleet, over the whole test."""
        return sum(m['by'] == 'fleet' for m in [*self.rows('ledger.jsonl'), *self.on().values()])

    def markers(self):
        return sorted(p.stem for p in (self.root / 'make' / 'lines').glob('*.machine'))

    def assertNothingLeftOn(self):
        self.assertEqual({k: m for k, m in self.on().items() if m['by'] == 'fleet'}, {}, 'a machine was left running')
        self.assertEqual(self.markers(), [])
