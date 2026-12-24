"""Shared ground for the `fleet make` tests: a state folder, a pretend model, and a stand-in for Google's command."""
import json
import os
import shutil
import signal
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FAKES = ROOT / 'tests' / 'make_fakes'

if sys.platform != 'win32':
    from harness_runtime.make import api, machines  # noqa: E402
    from harness_runtime.make.colab import Colab  # noqa: E402
    from harness_runtime.make.line import Line  # noqa: E402
    from harness_runtime.make.store import Store  # noqa: E402
PRETEND = {'type': 'picture', 'title': 'Pretend', 'license': 'MIT', 'engine': 'pretend', 'vram_gb': 20, 'inputs': [0, 3],
           'options': {'count': 1, 'seconds': 0.0, 'seed': 1, 'fast': False}}


@unittest.skipIf(sys.platform == 'win32', "Google's colab command needs Linux or macOS")
class MakeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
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

    def plan(self, **plan):
        (self.cloud / 'plan.json').write_text(json.dumps(plan))

    def models(self, settings=None, **changes):
        path = self.root / 'make' / 'models.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'defaults': {'picture': next(iter(changes))}, 'models': {k: {**PRETEND, **v} for k, v in changes.items()},
                                    'settings': {'linger_s': 0.2, 'retry_s': 0.2, 'give_up_s': 0.5, 'keep_free_gb': 0, 'cpus': '', **(settings or {})}}))

    def submit(self, prompt='a fox', **kw):
        """Hand a job in without starting a runner process: the test runs the line itself, in the open."""
        with mock.patch.object(api, 'start_runner'):
            return api.submit(self.root, 'picture', prompt, out=str(self.out), **kw)

    def run_line(self, model='pretend'):
        Line(self.root, model).run()

    def job(self, job):
        return Store(self.root).load(job['id'])

    def calls(self, name):
        rows = [json.loads(line) for line in (self.cloud / 'calls.log').read_text().splitlines()]
        return [r for r in rows if r[0] == name]

    def assertNothingLeftOn(self):
        path = self.cloud / 'state.json'
        self.assertEqual(json.loads(path.read_text()) if path.exists() else {}, {}, 'a machine was left running')
        self.assertEqual(list((self.root / 'make' / 'lines').glob('*.machine')), [])
