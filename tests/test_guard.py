"""The daily guard must catch an app that lost the harness, repair drift once, and tell the vault only once a day."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import guard  # noqa: E402

GOOD = ('1) ~/.agents/AGENTS.md\n2) Orient, Define done, Build, Prove, Compound\n3) ~/Work/vault\n'
        '4) ~/Work/vault/projects/fleet.md')


class AnswerTests(unittest.TestCase):
    def test_a_session_with_the_harness_passes(self):
        self.assertEqual(guard.answer_problems(GOOD), [])

    def test_a_session_without_it_is_caught(self):
        problems = guard.answer_problems('1) NOT GIVEN\n2) Plan, Code\n3) NOT GIVEN\n4) NOT GIVEN')
        self.assertEqual(len(problems), 4, problems)
        self.assertIn('Orient', problems[1])

    def test_a_session_that_could_not_start_is_not_a_pass(self):
        verdict = guard._verdict('opencode', 1, '', 'Error: model unavailable')
        self.assertIsNone(verdict['ok'])


class ClaudeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        (self.home / '.agents').mkdir()
        (self.home / '.agents' / 'AGENTS.md').write_text('# Core rules\n', encoding='utf-8')
        (self.home / '.claude').mkdir()
        (self.home / '.claude' / 'CLAUDE.md').symlink_to(self.home / '.agents' / 'AGENTS.md')
        self.settings = {'enabledPlugins': {'fleet@fleet-local': True}, 'autoMemoryEnabled': False}
        hook = json.dumps({'hookSpecificOutput': {'additionalContext': 'VAULT (memory for every app): x. Project notes '
                                                  'for this folder: ~/Work/vault/projects/fleet.md'}})
        self.hook = (0, hook, '')

    def tearDown(self):
        self.tmp.cleanup()

    def check(self):
        (self.home / '.claude' / 'settings.json').write_text(json.dumps(self.settings), encoding='utf-8')
        with mock.patch.dict(os.environ, {'HOME': str(self.home)}), mock.patch.object(guard, 'sh', lambda *a, **k: self.hook):
            return guard.check_claude_code()

    def test_the_harness_wiring_passes(self):
        self.assertTrue(self.check()['ok'])

    def test_a_second_memory_store_is_caught(self):
        self.settings['autoMemoryEnabled'] = True
        self.settings['enabledPlugins']['remember@claude-plugins-official'] = True
        detail = self.check()['detail']
        self.assertIn('auto memory', detail)
        self.assertIn('remember plugin', detail)

    def test_a_broken_rule_link_or_hook_is_caught(self):
        (self.home / '.claude' / 'CLAUDE.md').unlink()
        self.hook = (0, '{}', '')
        result = self.check()
        self.assertFalse(result['ok'])
        self.assertIn('CLAUDE.md', result['detail'])
        self.assertIn('session-start hook', result['detail'])


class EvolveHealthTests(unittest.TestCase):
    def test_a_dead_improvement_loop_is_caught(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 13, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / 'evolve' / 'log.md'
            log.parent.mkdir()
            with mock.patch.object(guard, 'state_dir', lambda: Path(tmp)):
                self.assertIn('never run', guard.check_evolve(now)[0])
                log.write_text('- 2026-12-10T09:03Z FAILED: RuntimeError: checkout must be clean\n', encoding='utf-8')
                self.assertIn('failed (2026-12-10)', guard.check_evolve(now)[0])
                log.write_text('- 2026-12-12T09:03Z REJECTED: reviewer rejected: weak\n', encoding='utf-8')
                self.assertEqual(guard.check_evolve(now), [])
                log.write_text('- 2026-12-04T09:03Z NO CHANGE: 0 findings\n', encoding='utf-8')
                self.assertIn('since 2026-12-04', guard.check_evolve(now)[0])


class RunTests(unittest.TestCase):
    def test_drift_is_repaired_once_and_a_lasting_problem_reaches_the_inbox_once_a_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            state, vault = Path(tmp) / 'state', Path(tmp) / 'vault'
            vault.mkdir()
            (vault / 'Home.md').write_text('# Home\n', encoding='utf-8')
            (vault / 'inbox.md').write_text('# Inbox\n', encoding='utf-8')
            wiring = iter([['rules: stale'], []])
            setup_runs = []

            def fake_sh(command, **kwargs):
                if command[-1].endswith('install.py'):
                    setup_runs.append(command)
                if command[:2] == ['systemctl', '--user']:
                    return (0, 'active\n', '')
                return (0, 'checked 3 watched repos\n', '')
            bad_app = {'app': 'antigravity', 'ok': False, 'detail': 'rule file not named'}
            with mock.patch.multiple(guard, state_dir=lambda: state, vault_root=lambda: vault, sh=fake_sh,
                                     check_wiring=lambda: next(wiring), check_claude_code=lambda: {'app': 'claude', 'ok': True, 'detail': 'ok'},
                                     check_claude_desktop=lambda: {'app': 'claude-desktop', 'ok': True, 'detail': 'ok'},
                                     probe_opencode=lambda: {'app': 'opencode', 'ok': True, 'detail': 'ok'},
                                     probe_antigravity=lambda: bad_app, check_evolve=lambda: []):
                first = guard.run_guard()
                wiring = iter([[], []])
                second = guard.run_guard()
            self.assertEqual(len(setup_runs), 1)
            self.assertEqual(first['wiring'], [])
            self.assertFalse(first['ok'])
            self.assertFalse(second['ok'])
            inbox = (vault / 'inbox.md').read_text(encoding='utf-8')
            self.assertEqual(inbox.count('harness guard:'), 1)
            self.assertIn('antigravity: rule file not named', inbox)
            self.assertTrue((state / 'guard' / 'last.json').is_file())


if __name__ == '__main__':
    unittest.main()
