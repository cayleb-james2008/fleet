"""`fleet status` must say plainly what is and is not set up, and exit non-zero when something is missing."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FAKE = '#!/bin/sh\nexit 0\n'


class StatusTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / 'home'
        self.home.mkdir()
        self.bin = Path(temp.name) / 'bin'
        self.bin.mkdir()
        self.env = {'HOME': str(self.home), 'PATH': f'{self.bin}:{self.home}/.local/bin:/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'}

    def run_script(self, script, *args):
        return subprocess.run([sys.executable, str(ROOT / 'scripts' / script), *args], env=self.env,
                              capture_output=True, text=True, timeout=60)

    def test_a_bare_machine_is_reported_missing(self):
        done = self.run_script('status.py')
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertRegex(done.stdout, r'rules\s+MISSING')
        self.assertRegex(done.stdout, r'hooks\s+(MISSING|skip)')
        self.assertRegex(done.stdout, r'command\s+MISSING')
        self.assertIn('fleet setup', done.stdout)

    def test_hooks_reported_ok_when_opencode_wired(self):
        self.env['PATH'] = f'{self.bin}:{self.home}/.local/bin'
        (self.bin / 'opencode').write_text(FAKE)
        (self.bin / 'opencode').chmod(0o755)
        done = self.run_script('install.py', '--apps', 'opencode', '--no-memory', '--backup-dir', str(self.home / 'backup'))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        out = self.run_script('status.py').stdout
        self.assertRegex(out, r'opencode\s+ok')
        self.assertRegex(out, r'hooks\s+ok')

    def test_status_says_where_the_live_links_point_when_run_from_another_checkout(self):
        (self.bin / 'opencode').write_text(FAKE)
        (self.bin / 'opencode').chmod(0o755)
        done = self.run_script('install.py', '--apps', 'opencode', '--no-memory', '--backup-dir', str(self.home / 'backup'))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        other = self.home / 'other-checkout'
        for link in (self.home / '.config' / 'opencode' / 'skills').iterdir():
            target = other / 'skills' / link.name
            target.mkdir(parents=True, exist_ok=True)
            link.unlink()
            link.symlink_to(target)
        (other / 'plugin.json').write_text('{"version": "9.9.9"}', encoding='utf-8')
        out = self.run_script('status.py').stdout
        self.assertIn(f'skill links point to {other}', out)
        self.assertNotIn('skill links missing', out)
        self.assertIn('Run `fleet setup` only from the checkout you want installed.', out)

    def test_after_setup_the_rules_and_command_are_ok(self):
        for name in ('claude', 'codex', 'agy', 'opencode'):
            (self.bin / name).write_text(FAKE)
            (self.bin / name).chmod(0o755)
        done = self.run_script('install.py', '--no-memory', '--backup-dir', str(self.home / 'backup'))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        out = self.run_script('status.py').stdout
        self.assertRegex(out, r'rules\s+ok')
        self.assertRegex(out, r'opencode\s+ok')
        self.assertRegex(out, r'hooks\s+MISSING')  # fake agy/claude didn't copy plugin bundles
        self.assertRegex(out, r'command\s+ok')
        self.assertRegex(out, r'codex\s+MISSING')  # the fake CLI registered nothing, and status says so


if __name__ == '__main__':
    unittest.main()
