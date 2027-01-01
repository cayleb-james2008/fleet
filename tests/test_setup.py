"""Setup in a home that is not yours: every app is told, every setting that was there stays, and undo leaves no trace."""
import json, os, subprocess, sys, unittest
from base import Home, ROOT

SETTINGS = '''{
  // mine, with an address in it
  "$schema": "https://opencode.ai/config.json",
  "model": "x/y", // keep
  "mcp": {
    "servers": {
      // an older Fleet's tool server
      "fleet": {
        "type": "local",
        "command": ["python3", "/x/fleet/harness.py", "mcp"]
      },
      "other": { "type": "local", "command": ["o"] },
    }
  },
}
'''


class Setup(Home):
    def setUp(self):
        super().setUp(); stub = self.home / 'stub'; stub.mkdir(); self.calls = self.home / 'calls.log'
        for app in ('claude', 'codex', 'agy', 'opencode', 'freebuff-desktop'): f = stub / app; f.write_text(f'#!/bin/sh\necho "{app} $*" >> "{self.calls}"\n'); f.chmod(0o755)
        for name in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'XDG_RUNTIME_DIR', 'FLEET_VAULT', 'HARNESS_HOME'): os.environ.pop(name, None)
        os.environ['PATH'] = f'{stub}{os.pathsep}/usr/bin{os.pathsep}/bin'
        self.settings = self.home / '.config/opencode/opencode.jsonc'; self.settings.parent.mkdir(parents=True); self.settings.write_text(SETTINGS)
        skills = self.home / '.agents/skills'; (skills / 'theirs').mkdir(parents=True); (skills / 'theirs/SKILL.md').write_text('mine'); (skills / 'gone').symlink_to(ROOT / 'skills/gone')

    def fleet(self, *a):
        done = subprocess.run([sys.executable, str(ROOT / 'harness.py'), *a], capture_output=True, text=True, timeout=60); return done.returncode, done.stdout + done.stderr

    def files(self):
        skip = ('stub', 'calls.log', '.local/share/unified-agent-harness/install-backups', 'vault', '.local/share/unified-agent-harness/vault')
        return {str(p.relative_to(self.home)): (os.readlink(p) if p.is_symlink() else p.read_bytes()) for p in self.home.rglob('*') if (p.is_symlink() or p.is_file()) and not str(p.relative_to(self.home)).startswith(skip)}

    def test_in_and_out_again(self):
        before = self.files(); code, said = self.fleet('setup'); self.assertEqual(code, 0, said); shared = self.home / '.agents/AGENTS.md'
        self.assertIn('## Hard lines', shared.read_text())
        for page in ('.claude/CLAUDE.md', '.codex/AGENTS.md', '.gemini/config/AGENTS.md', '.config/opencode/AGENTS.md', '.AGENTS.md'): self.assertEqual((self.home / page).resolve(), shared.resolve())
        new = self.settings.read_text(); self.assertIn('// mine, with an address in it', new); self.assertIn('"model": "x/y", // keep', new); self.assertIn('"other"', new); self.assertIn('plugins/fleet-opencode', new); self.assertNotIn('harness.py', new)
        self.assertFalse((self.home / '.agents/skills/gone').is_symlink()); self.assertTrue((self.home / '.claude/skills/theirs').is_symlink())
        calls = self.calls.read_text()
        for call in ('claude plugin install fleet@fleet-local', 'codex plugin add fleet@fleet-local', 'agy plugin install'): self.assertIn(call, calls)
        backup = next((self.home / '.local/share/unified-agent-harness/install-backups').iterdir()); code, said = self.fleet('setup', '--restore', str(backup))
        self.assertEqual(code, 0, said); self.assertEqual(self.files(), before)

    def test_a_dry_run_and_a_second_run_change_nothing(self):
        before = self.files(); self.assertEqual(self.fleet('setup', '--dry-run')[0], 0); self.assertEqual(self.files(), before)
        self.fleet('setup'); once = self.files(); self.fleet('setup'); self.assertEqual(self.files(), once)

    def test_status_says_what_is_missing(self):
        code, said = self.fleet('status'); self.assertEqual(code, 1); self.assertIn('opencode: ', said); self.assertIn('not switched on', said)
        self.fleet('setup'); said = self.fleet('status')[1]; self.assertIn('opencode: live', said); self.assertIn('the hook: answers', said)

    def test_settings_that_cannot_be_read_are_left_alone(self):
        self.settings.write_text('{ "model": '); code, said = self.fleet('setup'); self.assertEqual(code, 1); self.assertIn('by hand', said); self.assertEqual(self.settings.read_text(), '{ "model": ')


if __name__ == '__main__': unittest.main()