import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'install.py'
# Stands in for each app's CLI: records the call, and fails when told to.
FAKE = '#!/bin/sh\necho "$(basename "$0") $*" >> "$FAKE_LOG"\n[ -n "$FAKE_FAIL" ] && { echo boom; exit 3; }\nexit 0\n'


def snapshot(root):
    seen = {}
    for path in sorted(root.rglob('*')):
        key = str(path.relative_to(root))
        if path.is_symlink():
            seen[key] = ('link', os.readlink(path))
        elif path.is_file():
            seen[key] = ('file', path.read_text())
    return seen


class InstallTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.home = base / 'home'
        self.backup = base / 'backup'
        bin_dir = base / 'bin'
        bin_dir.mkdir()
        # systemctl too: installing the agent shell reloads systemd, and a test must never reach the real one.
        for name in ('claude', 'codex', 'agy', 'opencode', 'freebuff-desktop', 'systemctl'):
            (bin_dir / name).write_text(FAKE)
            (bin_dir / name).chmod(0o755)
        self.log = base / 'calls.log'
        self.env = {'HOME': str(self.home), 'PATH': f'{bin_dir}:/usr/bin:/bin', 'FAKE_LOG': str(self.log),
                    'PYTHONDONTWRITEBYTECODE': '1'}
        files = {
            '.agents/AGENTS.md': '<!-- host header -->\n',
            '.config/unified-harness/owner.md': '## Mine\n\nprivate rule\n',
            '.claude/CLAUDE.md': 'old claude rules\n',
            '.claude/skills/ultra-loop/SKILL.md': 'old loop\n',
            '.claude/skills/keep-me/SKILL.md': 'unrelated\n',
            '.claude/agents/architect.md': 'old role\n',
            '.codex/config.toml': 'model = "x"\n',
            '.agents/skills/ultra-loop/SKILL.md': 'shared loop\n',
            '.config/opencode/opencode.jsonc': '{ // mine\n}\n',
            '.config/opencode/skills/house-frontend/SKILL.md': 'old ui\n',
            '.gemini/config/plugins/autonomy-core/plugin.json': '{}',
            '.gemini/config/skills.json': '{"entries": [{"path": "~/mine"}], "exclude": ["theirs"]}\n',
        }
        for name, text in files.items():
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def run_installer(self, *args, **env):
        return subprocess.run([sys.executable, str(SCRIPT), '--no-memory', *args], env={**self.env, **env},
                              capture_output=True, text=True, timeout=60)

    def test_dry_run_changes_nothing(self):
        before = snapshot(self.home)
        done = self.run_installer('--retire', '--dry-run', '--backup-dir', str(self.backup))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('would run claude plugin install', done.stdout)
        self.assertEqual(snapshot(self.home), before)
        self.assertFalse(self.backup.exists())
        self.assertFalse(self.log.exists())

    def test_install_then_restore_returns_the_original_home(self):
        before = snapshot(self.home)
        done = self.run_installer('--retire', '--backup-dir', str(self.backup))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        shared = self.home / '.agents/AGENTS.md'
        text = shared.read_text()
        self.assertTrue(text.startswith('<!-- Built by fleet setup from CORE.md and '), text[:120])
        self.assertNotIn('<!-- host header -->', text)
        self.assertIn('# Core rules', text)
        self.assertIn('private rule', text)
        for link in ('.claude/CLAUDE.md', '.codex/AGENTS.md', '.gemini/config/AGENTS.md', '.config/opencode/AGENTS.md'):
            self.assertEqual(os.readlink(self.home / link), str(shared), link)
        self.assertFalse((self.home / '.claude/skills/ultra-loop').exists())
        self.assertFalse((self.home / '.claude/agents/architect.md').exists())
        self.assertTrue((self.home / '.claude/skills/keep-me/SKILL.md').exists())
        self.assertTrue((self.home / '.agents/skills/ultra-loop/SKILL.md').exists())
        self.assertIn('enabled = false', (self.home / '.codex/config.toml').read_text())
        self.assertTrue((self.home / '.config/opencode/skills/house-frontend').is_symlink())
        self.assertEqual((self.home / '.config/opencode/opencode.jsonc').read_text(), '{ // mine\n}\n')
        self.assertIn('MANUAL', done.stdout)
        # Antigravity and OpenCode also read the shared skill folder: replaced copies are switched off there.
        manifest = json.loads((self.home / '.gemini/config/skills.json').read_text())
        self.assertEqual(manifest['exclude'], ['theirs', 'ultra-loop'])
        self.assertEqual(manifest['entries'], [{'path': '~/mine'}])
        self.assertIn('"action": "skill", "resource": "ultra-loop", "effect": "deny"', done.stdout)
        self.assertTrue((self.home / '.config/opencode/agents/architect.md').is_symlink())
        self.assertTrue((self.home / '.config/opencode/agents/verifier.md').is_symlink())
        self.assertTrue((self.home / '.config/opencode/plugins/fleet-opencode').is_symlink())
        self.assertEqual(os.readlink(self.home / '.config/opencode/plugins/fleet-opencode'), str(SCRIPT.parents[1] / 'opencode-plugin'))
        self.assertFalse((self.home / '.config/opencode/plugins/fleet.ts').exists())
        calls = self.log.read_text()
        self.assertIn('codex plugin add fleet@fleet-local', calls)
        self.assertIn('agy plugin disable autonomy-core', calls)

        undone = self.run_installer('--restore', str(self.backup))
        self.assertEqual(undone.returncode, 0, undone.stderr)
        self.assertEqual(snapshot(self.home), before)
        calls = self.log.read_text()
        self.assertIn('claude plugin uninstall fleet@fleet-local', calls)
        self.assertIn('agy plugin enable autonomy-core', calls)

    def test_command_line_opencode_command_and_desktop_entry_are_installed_and_undone(self):
        desktop = self.home / '.config/Claude/claude_desktop_config.json'
        desktop.parent.mkdir(parents=True)
        desktop.write_text(json.dumps({'mcpServers': {'other': {'command': 'x'}, 'pharos': {'command': 'old'}}, 'keep': 1}))
        before = snapshot(self.home)
        done = self.run_installer('--backup-dir', str(self.backup))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        wrapper = self.home / '.local/bin/fleet'
        self.assertTrue(os.access(wrapper, os.X_OK))
        self.assertIn('harness.py', wrapper.read_text())
        ui_wrapper = self.home / '.local/bin/fleet-ui'
        self.assertTrue(os.access(ui_wrapper, os.X_OK))
        self.assertIn('main.mjs', ui_wrapper.read_text())
        self.assertIn('Load the `fleet` skill', (self.home / '.config/opencode/commands/fleet.md').read_text())
        codex_mkt = self.home / '.local/share/unified-agent-harness/codex-marketplace'
        self.assertTrue((codex_mkt / 'plugins/fleet/.codex-plugin/plugin.json').is_file())
        self.assertFalse((codex_mkt / 'plugins/fleet/plugin.json').exists())
        self.assertEqual(
            json.loads((codex_mkt / '.agents/plugins/marketplace.json').read_text())['plugins'][0]['source']['path'],
            './plugins/fleet',
        )
        servers = json.loads(desktop.read_text())
        self.assertEqual(sorted(servers['mcpServers']), ['fleet', 'other'])
        self.assertEqual(servers['keep'], 1)
        self.assertEqual(self.run_installer('--restore', str(self.backup)).returncode, 0)
        self.assertEqual(snapshot(self.home), before)

    def test_the_earlier_registration_is_retired_only_where_it_exists(self):
        clean = self.run_installer('--backup-dir', str(self.backup))
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        self.assertNotIn('unified-agent-harness@', self.log.read_text())
        self.assertNotIn('uninstall unified-agent-harness', self.log.read_text())
        self.log.unlink()
        old = 'pharos@unified-harness-local'
        (self.home / '.claude').mkdir(exist_ok=True)
        (self.home / '.claude/settings.json').write_text(
            json.dumps({
                'enabledPlugins': {old: True},
                'hooks': {
                    'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'guard.py'}]}],
                    'SessionStart': [{'hooks': [{'type': 'command', 'command': '/usr/bin/python3 -I /home/u/Work/projects/unified-agent-harness/plugins/unified-agent-harness/scripts/decisions_hook.py'}]}],
                },
            })
        )
        (self.home / '.gemini/config/hooks.json').write_text(
            json.dumps({
                'unified-guard': {'PreToolUse': [{'matcher': 'run_command', 'hooks': [{'command': 'guard.py'}]}]},
                'stop-verification-gate': {'Stop': [{'command': 'stop_gate.py'}]},
            })
        )
        (self.home / '.codex/config.toml').write_text('[plugins."%s"]\nenabled = true\n' % old)
        (self.home / '.gemini/config/plugins/pharos').mkdir(parents=True, exist_ok=True)
        again = self.run_installer('--backup-dir', str(self.backup.parent / 'second'))
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        calls = self.log.read_text()
        self.assertIn(f'claude plugin uninstall {old}', calls)
        self.assertIn(f'codex plugin remove {old}', calls)
        self.assertIn('agy plugin uninstall pharos', calls)
        claude_cfg = json.loads((self.home / '.claude/settings.json').read_text())
        self.assertNotIn('unified-agent-harness', json.dumps(claude_cfg))
        self.assertNotIn('SessionStart', claude_cfg.get('hooks', {}))
        self.assertIn('PreToolUse', claude_cfg.get('hooks', {}))
        ag_hooks = json.loads((self.home / '.gemini/config/hooks.json').read_text())
        self.assertIn('unified-guard', ag_hooks)
        self.assertNotIn('stop-verification-gate', ag_hooks)


    def test_freebuff_gets_shared_skills_rules_and_mcp_and_restore_undoes_it(self):
        mcp = self.home / '.agents/mcp.json'
        mcp.write_text(json.dumps({'mcpServers': {'other': {'command': 'x'}}, 'keep': 1}))
        before = snapshot(self.home)
        done = self.run_installer('--apps', 'freebuff', '--backup-dir', str(self.backup))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        shared = self.home / '.agents/AGENTS.md'
        self.assertEqual(os.readlink(self.home / '.AGENTS.md'), str(shared))
        for skill in ('fleet', 'build-and-verify', 'memory-and-improvement'):
            link = self.home / '.agents/skills' / skill
            self.assertTrue(link.is_symlink(), link)
            self.assertTrue((link / 'SKILL.md').is_file())
        servers = json.loads(mcp.read_text())
        self.assertEqual(servers['mcpServers']['other'], {'command': 'x'})
        self.assertEqual(servers['keep'], 1)
        self.assertIn('harness.py', json.dumps(servers['mcpServers']['fleet']))
        self.assertFalse((self.home / '.agents/hooks.json').exists())
        self.assertEqual(self.run_installer('--restore', str(self.backup)).returncode, 0)
        self.assertEqual(snapshot(self.home), before)

    def test_a_failing_app_cli_is_reported_and_not_journalled_as_done(self):
        done = self.run_installer('--apps', 'claude', '--backup-dir', str(self.backup), FAKE_FAIL='1')
        self.assertEqual(done.returncode, 1)
        self.assertIn('FAILED', done.stderr)
        entries = json.loads((self.backup / 'manifest.json').read_text())
        self.assertFalse([entry for entry in entries if entry['op'] == 'run'])

    def test_second_run_refuses_to_reuse_a_backup(self):
        self.assertEqual(self.run_installer('--apps', 'claude', '--backup-dir', str(self.backup)).returncode, 0)
        again = self.run_installer('--apps', 'claude', '--backup-dir', str(self.backup))
        self.assertNotEqual(again.returncode, 0)
        self.assertIn('already holds a manifest', again.stderr)


if __name__ == '__main__':
    unittest.main()
