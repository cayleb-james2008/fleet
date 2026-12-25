"""No Fleet command may start a second OpenCode server on the live database."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from harness_runtime.private_opencode import drop_database, private_env  # noqa: E402


class PrivateOpenCodeTest(unittest.TestCase):
    def test_every_private_server_has_its_own_database(self):
        users = []
        for path in [*(ROOT / 'scripts').glob('*.py'), *(ROOT / 'harness_runtime').rglob('*.py')]:
            text = path.read_text(encoding='utf-8')
            starts = len(re.findall(r'''['"]opencode['"],\s*['"]run['"]''', text))
            if starts and re.search(r'''['"]--standalone['"]''', text):
                users.append(path.name)
                self.assertIn('private_env(', text, f'{path.name} starts a private server on the live database')
        self.assertIn('ratchet.py', users)  # the pattern above still finds them

    @unittest.skipUnless(shutil.which('opencode'), 'OpenCode is not installed')
    def test_a_private_server_writes_only_in_its_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            homes = {f'XDG_{name}_HOME': str(folder / name.lower()) for name in ('CONFIG', 'DATA', 'STATE', 'CACHE')}
            done = subprocess.run(['opencode', 'models', '--standalone'], cwd=tmp, env={**os.environ, **homes, **private_env(folder)},
                                  capture_output=True, text=True, timeout=90)
            self.assertEqual(done.returncode, 0, done.stderr[-500:])
            self.assertTrue((folder / 'opencode.db').is_file(), 'it opened another database')
            drop_database(folder)
            self.assertEqual(list(folder.glob('opencode.db*')), [])


if __name__ == '__main__':
    unittest.main()