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

    def test_shared_skills_report_a_missing_link_and_a_drifted_copy(self):
        self.env['PATH'] = f'{self.bin}:{self.home}/.local/bin'  # only the apps this test creates
        shared = self.home / '.agents' / 'skills' / 'demo-skill'
        shared.mkdir(parents=True)
        (shared / 'SKILL.md').write_text('---\nname: demo-skill\ndescription: demo\n---\nbody\n', encoding='utf-8')
        claude_bin = self.bin / 'claude'
        claude_bin.write_text(FAKE)
        claude_bin.chmod(0o755)
        (self.home / '.claude').mkdir()
        out = self.run_script('status.py').stdout
        self.assertRegex(out, r'skills\s+MISSING\s+claude lacks demo-skill')
        copy = self.home / '.claude' / 'skills' / 'demo-skill'
        copy.mkdir(parents=True)
        (copy / 'SKILL.md').write_text('---\nname: demo-skill\ndescription: an older copy\n---\nold body\n', encoding='utf-8')
        out = self.run_script('status.py').stdout
        self.assertRegex(out, r'skills\s+MISSING\s+claude has a different copy of demo-skill')
        (copy / 'SKILL.md').unlink()
        copy.rmdir()
        copy.symlink_to(shared)
        out = self.run_script('status.py').stdout
        self.assertRegex(out, r'skills\s+ok\s+.*1 shared skills .*the same files in every app')

    def test_a_drifted_file_beside_an_identical_skill_md_is_caught(self):
        """review2 #6: only SKILL.md was hashed, so a stale references/ or scripts/ file passed as the same copy."""
        self.env['PATH'] = f'{self.bin}:{self.home}/.local/bin'
        shared = self.home / '.agents' / 'skills' / 'demo-skill'
        (shared / 'references').mkdir(parents=True)
        (shared / 'SKILL.md').write_text('---\nname: demo-skill\ndescription: demo\n---\nbody\n', encoding='utf-8')
        (shared / 'references' / 'guide.md').write_text('current guide\n', encoding='utf-8')
        claude_bin = self.bin / 'claude'
        claude_bin.write_text(FAKE)
        claude_bin.chmod(0o755)
        copy = self.home / '.claude' / 'skills' / 'demo-skill'
        (copy / 'references').mkdir(parents=True)
        (copy / 'SKILL.md').write_text((shared / 'SKILL.md').read_text(), encoding='utf-8')
        (copy / 'references' / 'guide.md').write_text('stale guide\n', encoding='utf-8')
        out = self.run_script('status.py').stdout
        self.assertRegex(out, r'skills\s+MISSING\s+claude has a different copy of demo-skill')
        (copy / 'references' / 'guide.md').write_text('current guide\n', encoding='utf-8')
        (copy / '__pycache__').mkdir()
        (copy / '__pycache__' / 'x.pyc').write_bytes(b'cache')
        out = self.run_script('status.py').stdout
        self.assertNotRegex(out, r'different copy of demo-skill')

    def test_freebuff_is_ok_when_wired_and_missing_when_mcp_entry_drops(self):
        self.env['PATH'] = f'{self.bin}:{self.home}/.local/bin'
        fb = self.bin / 'freebuff-desktop'
        fb.write_text(FAKE)
        fb.chmod(0o755)
        done = self.run_script('install.py', '--apps', 'freebuff', '--no-memory', '--backup-dir', str(self.home / 'backup'))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        out = self.run_script('status.py').stdout
        self.assertRegex(out, r'freebuff\s+ok\s+rules \+ 11 shared skills')
        (self.home / '.agents' / 'mcp.json').write_text('{"mcpServers": {}}')
        out = self.run_script('status.py').stdout
        self.assertRegex(out, r'freebuff\s+MISSING\s+memory server not set')

    def test_swarm_drift_gets_its_own_advice(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
        import status
        only_swarm = status.advice(['swarm_upstream'])
        self.assertTrue(any('update-baseline' in line for line in only_swarm), only_swarm)
        self.assertFalse(any('fleet setup' in line for line in only_swarm), only_swarm)
        mixed = status.advice(['swarm_upstream', 'skills'])
        self.assertTrue(any('fleet setup' in line for line in mixed), mixed)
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
