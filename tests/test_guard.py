"""The daily guard must catch an app that lost the harness or could not be checked, read the improvement loop strictly,
repair drift once, and tell the vault only once a day."""
import json
import os
from datetime import datetime, timezone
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


def opencode_out(text, tools=0):
    lines = [{'type': 'tool_use', 'part': {'tool': 'read'}} for _ in range(tools)] + [{'type': 'text', 'part': {'text': text}}]
    return '\n'.join(json.dumps(line) for line in lines)


class AnswerTests(unittest.TestCase):
    def test_a_session_with_the_harness_passes(self):
        self.assertEqual(guard.answer_problems(GOOD), [])

    def test_a_session_without_it_is_caught(self):
        problems = guard.answer_problems('1) NOT GIVEN\n2) Plan, Code\n3) NOT GIVEN\n4) NOT GIVEN')
        self.assertEqual(len(problems), 4, problems)
        self.assertIn('Orient', problems[1])

    def test_each_app_output_is_read_with_its_tool_calls(self):
        self.assertEqual(guard.read_opencode(opencode_out('hi', tools=2)), ('hi', 2))
        agy = '\n'.join(json.dumps(e) for e in [
            {'event': 'step_update', 'step_update': {'step_index': 3, 'state': 'ACTIVE', 'step_type': 'tool'}},
            {'event': 'step_update', 'step_update': {'step_index': 3, 'state': 'DONE', 'step_type': 'tool'}},
            {'event': 'result', 'result': {'response': 'answer'}}])
        self.assertEqual(guard.read_agy(agy), ('answer', 1))
        claude = '\n'.join(json.dumps(e) for e in [
            {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Read'}, {'type': 'text', 'text': 'x'}]}},
            {'type': 'result', 'result': 'final'}])
        self.assertEqual(guard.read_claude(claude), ('final', 1))


class LiveProbeTests(unittest.TestCase):
    def probe(self, outputs):
        results = iter(outputs)
        with mock.patch.object(guard, 'sh', lambda *a, **k: next(results)):
            return guard.live_probe('opencode', [['x']] * len(outputs), guard.read_opencode)

    def test_an_answer_read_from_files_does_not_count_and_a_clean_retry_does(self):
        self.assertTrue(self.probe([(0, opencode_out(GOOD, tools=1), ''), (0, opencode_out(GOOD), '')])['ok'])
        only_tools = self.probe([(0, opencode_out(GOOD, tools=1), '')] * 2)
        self.assertIsNone(only_tools['ok'])
        self.assertIn('tool call', only_tools['detail'])

    def test_a_session_that_never_started_is_unchecked_and_a_used_up_plan_is_marked(self):
        self.assertIsNone(self.probe([(1, '', 'Error: model unavailable')])['ok'])
        used_up = self.probe([(1, "You've hit your weekly limit", '')])
        self.assertTrue(used_up.get('used_up'))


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

    def check(self, plugin=None):
        (self.home / '.claude' / 'settings.json').write_text(json.dumps(self.settings), encoding='utf-8')
        with mock.patch.dict(os.environ, {'HOME': str(self.home)}), mock.patch.object(guard, 'sh', lambda *a, **k: self.hook), \
                mock.patch.object(guard, 'PLUGIN', plugin or guard.PLUGIN):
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

    def test_a_plugin_that_stopped_registering_its_hook_is_caught(self):
        plugin = self.home / 'plugin'
        (plugin / 'hooks').mkdir(parents=True)
        (plugin / 'hooks' / 'hooks.json').write_text(json.dumps({'hooks': {'Stop': []}}), encoding='utf-8')
        self.assertIn('does not register its session-start hook', self.check(plugin)['detail'])


class DesktopTests(unittest.TestCase):
    def test_an_entry_that_runs_another_checkout_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / '.config' / 'Claude'
            config.mkdir(parents=True)
            (config / 'claude_desktop_config.json').write_text(json.dumps({'mcpServers': {'fleet': {
                'command': 'python3', 'args': ['/elsewhere/harness.py', 'mcp']}}}), encoding='utf-8')
            replies = [
                {'jsonrpc': '2.0', 'id': 2, 'result': {'tools': [{'name': 'harness_context', 'description': 'Start every conversation here: x'}]}},
                {'jsonrpc': '2.0', 'id': 3, 'result': {'content': [{'type': 'text', 'text': json.dumps(
                    {'rules': '# Core rules\n## Every session', 'project_note': '# Fleet'})}]}},
            ]
            with mock.patch.dict(os.environ, {'HOME': tmp}), \
                    mock.patch.object(guard, 'sh', lambda *a, **k: (0, '\n'.join(json.dumps(r) for r in replies), '')):
                result = guard.check_claude_desktop()
        self.assertFalse(result['ok'])
        self.assertIn('does not run this Fleet checkout', result['detail'])


class DesktopEdgeTests(unittest.TestCase):
    def check(self, entry):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / '.config' / 'Claude'
            config.mkdir(parents=True)
            (config / 'claude_desktop_config.json').write_text(json.dumps({'mcpServers': {'fleet': entry}}), encoding='utf-8')
            with mock.patch.dict(os.environ, {'HOME': tmp}), mock.patch.object(guard, 'sh', lambda *a, **k: (0, '', '')):
                return guard.check_claude_desktop()

    def test_a_malformed_or_missing_program_entry_fails_without_crashing(self):
        self.assertIn('not in claude_desktop_config.json', self.check('not a dict')['detail'])
        self.assertIn('not there', self.check({'command': '/no/such/python', 'args': [str(guard.PLUGIN / 'harness.py'), 'mcp']})['detail'])


class EvolveHealthTests(unittest.TestCase):
    def health(self, log_text, state=None):
        now = datetime(2026, 12, 13, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'evolve'
            folder.mkdir()
            if log_text is not None:
                (folder / 'log.md').write_text(log_text, encoding='utf-8')
            if state is not None:
                (folder / 'state.json').write_text(json.dumps(state), encoding='utf-8')
            with mock.patch.object(guard, 'state_dir', lambda: Path(tmp)):
                return guard.check_evolve(now)

    def test_a_dead_or_stuck_improvement_loop_is_caught(self):
        self.assertIn('never run', self.health(None)[0])
        self.assertIn('failed (2026-12-10)', self.health('- 2026-12-10T09:03Z FAILED: RuntimeError: x\n')[0])
        self.assertIn('failed (2026-12-12)', self.health('- 2026-12-12T09:03Z failed: lowercase\n')[0])
        self.assertIn('could not be read', self.health('- 2026-12-12T09:03Z ???\n')[0])
        self.assertIn('since 2026-12-04', self.health('- 2026-12-04T09:03Z NO CHANGE: 0 findings\n')[0])
        waiting = {'pending': [{'diff': 'x', 'since': '20261206-010101'}]}
        self.assertIn('waited 7 days', self.health('- 2026-12-12T09:03Z READY: waits\n', waiting)[0])
        undated = {'pending': [{'diff': 'x'}]}
        self.assertIn('no readable date', self.health('- 2026-12-12T09:03Z READY: waits\n', undated)[0])

    def test_a_healthy_loop_passes_even_when_it_rejects_a_change(self):
        self.assertEqual(self.health('- 2026-12-12T09:03Z REJECTED: reviewer m rejected: weak; unittest failed\n'), [])


class RunTests(unittest.TestCase):
    def run_guard(self, tmp, apps, wiring=([], []), evolve=(), setup_runs=None):
        state, vault = Path(tmp) / 'state', Path(tmp) / 'vault'
        vault.mkdir(exist_ok=True)
        (vault / 'Home.md').write_text('# Home\n', encoding='utf-8')
        if not (vault / 'inbox.md').exists():
            (vault / 'inbox.md').write_text('# Inbox\n', encoding='utf-8')
        wiring = iter(wiring)
        setup_runs = setup_runs if setup_runs is not None else []

        def fake_sh(command, **kwargs):
            if command[-1].endswith('install.py'):
                setup_runs.append(command)
            if command[:2] == ['systemctl', '--user']:
                return (0, 'active\n', '')
            return (0, 'abc1234\n', '')
        live = {app['app']: app for app in apps}
        with mock.patch.multiple(guard, state_dir=lambda: state, vault_root=lambda: vault, sh=fake_sh,
                                 check_wiring=lambda: next(wiring),
                                 check_claude_code=lambda: live.get('claude', {'app': 'claude', 'ok': True, 'detail': 'ok'}),
                                 check_claude_desktop=lambda: live.get('claude-desktop', {'app': 'claude-desktop', 'ok': True, 'detail': 'ok'}),
                                 probe_opencode=lambda: live.get('opencode', {'app': 'opencode', 'ok': True, 'detail': 'ok'}),
                                 probe_antigravity=lambda: live.get('antigravity', {'app': 'antigravity', 'ok': True, 'detail': 'ok'}),
                                 check_evolve=lambda: list(evolve),
                                 run_intake=lambda: ({'intake': {'channels': 6, 'new': 1, 'errors': []}}, '')):
            return guard.run_guard(), vault

    def test_an_app_that_could_not_be_checked_is_not_a_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            unchecked = [{'app': 'opencode', 'ok': None, 'detail': 'could not start a session (exit 1): x'},
                         {'app': 'antigravity', 'ok': None, 'detail': 'the session made 2 tool call(s), so its answer may come from files'}]
            result, vault = self.run_guard(tmp, unchecked)
            self.assertFalse(result['ok'])
            self.assertEqual(len([p for p in result['problems'] if 'could not be checked' in p]), 2)

    def test_a_used_up_claude_plan_is_surfaced_not_a_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, vault = self.run_guard(tmp, [{'app': 'claude-desktop', 'ok': None, 'used_up': True, 'detail': 'used up'}])
            self.assertFalse(result['ok'], result['problems'])
            self.assertTrue(any('claude-desktop: could not be checked: used up' in p for p in result['problems']), result['problems'])
            self.assertIn('claude-desktop: used up', result['unchecked'])
            self.assertEqual(result['fleet_commit'], 'abc1234')

    def test_a_crashing_status_is_a_wiring_problem_not_an_empty_pass(self):
        seq = iter([(1, '', 'Traceback: boom'), (0, '', ''), (0, 'within budget', '')])
        with mock.patch.object(guard, 'sh', lambda *a, **k: next(seq)), \
                mock.patch.object(guard, 'stale_copies', lambda: []):
            problems = guard.check_wiring()
        self.assertTrue(any('harness status failed (exit 1)' in p for p in problems), problems)
        healthy = iter([(0, '  claude          ok      fine\n', ''), (0, '', ''), (0, 'within budget', '')])
        with mock.patch.object(guard, 'sh', lambda *a, **k: next(healthy)), \
                mock.patch.object(guard, 'stale_copies', lambda: []):
            self.assertEqual(guard.check_wiring(), [])

    def test_the_guards_own_failed_run_does_not_count_as_broken_wiring(self):
        shown = ('  claude          ok      fine\n'
                 '  guard           MISSING  last run 2026-12-19: opencode could not be checked\n')
        seq = iter([(1, shown, ''), (0, '', ''), (0, 'within budget', '')])
        with mock.patch.object(guard, 'sh', lambda *a, **k: next(seq)), \
                mock.patch.object(guard, 'stale_copies', lambda: []):
            self.assertEqual(guard.check_wiring(), [])

    def test_another_missing_row_is_still_broken_wiring_while_the_guard_row_fails(self):
        shown = ('  claude          MISSING hook is off\n'
                 '  guard           MISSING  last run 2026-12-19: opencode could not be checked\n')
        seq = iter([(1, shown, ''), (0, '', ''), (0, 'within budget', '')])
        with mock.patch.object(guard, 'sh', lambda *a, **k: next(seq)), \
                mock.patch.object(guard, 'stale_copies', lambda: []):
            self.assertEqual(guard.check_wiring(), ['claude: hook is off'])

    def test_a_timer_that_is_not_exactly_active_is_a_problem(self):
        for state in ('error', '', 'inactive'):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as tmp:
                state_dir_path, vault = Path(tmp) / 'state', Path(tmp) / 'vault'
                vault.mkdir()
                (vault / 'Home.md').write_text('# Home\n', encoding='utf-8')

                def fake_sh(command, **kwargs):
                    if command[:2] == ['systemctl', '--user']:
                        return (1, state + '\n' if state else '', '')
                    return (0, 'abc1234\n', '')

                with mock.patch.multiple(guard, state_dir=lambda: state_dir_path, vault_root=lambda: vault,
                                         sh=fake_sh, check_wiring=lambda: [],
                                         check_claude_code=lambda: {'app': 'claude', 'ok': True, 'detail': 'ok'},
                                         check_claude_desktop=lambda: {'app': 'claude-desktop', 'ok': True, 'detail': 'ok'},
                                         probe_opencode=lambda: {'app': 'opencode', 'ok': True, 'detail': 'ok'},
                                         probe_antigravity=lambda: {'app': 'antigravity', 'ok': True, 'detail': 'ok'},
                                         check_evolve=lambda: [], run_intake=lambda: ({}, '')):
                    result = guard.run_guard()
                self.assertFalse(result['ok'], result['problems'])
                self.assertTrue(any('the daily guard timer is off' in p for p in result['problems']), result['problems'])

    def test_drift_is_repaired_once_and_a_lasting_problem_reaches_the_inbox_once_a_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            setup_runs = []
            bad = [{'app': 'antigravity', 'ok': False, 'detail': 'rule file not named'}]
            first, vault = self.run_guard(tmp, bad, wiring=(['rules: stale'], []), setup_runs=setup_runs)
            second, vault = self.run_guard(tmp, bad, wiring=([], []), setup_runs=setup_runs)
            self.assertEqual(len(setup_runs), 1)
            self.assertEqual(first['wiring'], [])
            self.assertFalse(first['ok'])
            self.assertFalse(second['ok'])
            inbox = (vault / 'inbox.md').read_text(encoding='utf-8')
            self.assertEqual(inbox.count('harness guard:'), 1)
            self.assertIn('antigravity: rule file not named', inbox)

    def test_a_check_that_crashes_is_recorded_as_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            def boom():
                raise KeyError('x')
            with mock.patch.object(guard, 'check_claude_desktop', boom):
                state, vault = Path(tmp) / 'state', Path(tmp) / 'vault'
                vault.mkdir()
                (vault / 'Home.md').write_text('# Home\n', encoding='utf-8')
                with mock.patch.multiple(guard, state_dir=lambda: state, vault_root=lambda: vault,
                                         sh=lambda *a, **k: (0, 'active\n', ''), check_wiring=lambda: [],
                                         check_claude_code=lambda: {'app': 'claude', 'ok': True, 'detail': 'ok'},
                                         probe_opencode=lambda: {'app': 'opencode', 'ok': True, 'detail': 'ok'},
                                         probe_antigravity=lambda: {'app': 'antigravity', 'ok': True, 'detail': 'ok'},
                                         check_evolve=lambda: [], run_intake=lambda: ({}, '')):
                    result = guard.run_guard()
            self.assertFalse(result['ok'])
            self.assertTrue(any('the check crashed: KeyError' in p for p in result['problems']), result['problems'])
            self.assertTrue((state / 'guard' / 'last.json').is_file())

    def test_a_dead_improvement_loop_fails_the_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, vault = self.run_guard(tmp, [], evolve=['the last self-improvement run failed (2026-12-10): x'])
            self.assertFalse(result['ok'])


class IntakeCheckTests(unittest.TestCase):
    def test_intake_that_reads_no_channel_or_does_not_finish_is_a_problem(self):
        with mock.patch.object(guard, 'sh', lambda *a, **k: (0, json.dumps({'checked': 1, 'intake': {'channels': 2, 'errors': ['a', 'b']}}), '')):
            self.assertIn('could not read any', guard.run_intake()[1])
        with mock.patch.object(guard, 'sh', lambda *a, **k: (1, '', 'boom')):
            self.assertIn('did not finish', guard.run_intake()[1])
        with mock.patch.object(guard, 'sh', lambda *a, **k: (0, json.dumps({'checked': 1, 'intake': {'channels': 2, 'errors': ['a']}}), '')):
            self.assertEqual(guard.run_intake()[1], '')
        with mock.patch.object(guard, 'sh', lambda *a, **k: (0, json.dumps({'checked': 1, 'intake': {'channels': 0}}), '')):
            self.assertIn('watches no channel', guard.run_intake()[1])


class StaleCopyTests(unittest.TestCase):
    def test_an_app_copy_that_drifted_from_the_source_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, plugin = Path(tmp) / 'home', Path(tmp) / 'plugin'
            (plugin / 'skills' / 'x').mkdir(parents=True)
            (plugin / 'plugin.json').write_text('{"version": "1.0.0"}', encoding='utf-8')
            (plugin / 'skills' / 'x' / 'SKILL.md').write_text('new text\n', encoding='utf-8')
            copy = home / '.gemini' / 'config' / 'plugins' / 'fleet' / 'skills' / 'x'
            copy.mkdir(parents=True)
            (copy / 'SKILL.md').write_text('new text\n', encoding='utf-8')
            with mock.patch.dict(os.environ, {'HOME': str(home), 'CODEX_HOME': str(home / '.codex')}), \
                    mock.patch.object(guard, 'PLUGIN', plugin):
                self.assertEqual(guard.stale_copies(), [])
                (copy / 'SKILL.md').write_text('old text\n', encoding='utf-8')
                self.assertEqual(guard.stale_copies(), ['antigravity'])


class DailyShortlistTests(unittest.TestCase):
    def test_run_guard_writes_daily_shortlist_to_state_and_vault(self):
        with tempfile.TemporaryDirectory() as tmp:
            state, vault = Path(tmp) / 'state', Path(tmp) / 'vault'
            vault.mkdir()
            (vault / 'Home.md').write_text('# Home\n', encoding='utf-8')
            (vault / 'inbox.md').write_text('# Inbox\n', encoding='utf-8')
            with mock.patch.multiple(
                guard,
                state_dir=lambda: state,
                vault_root=lambda: vault,
                sh=lambda *a, **k: (0, 'active\n', ''),
                check_wiring=lambda: [],
                check_claude_code=lambda: {'app': 'claude', 'ok': True, 'detail': 'ok'},
                check_claude_desktop=lambda: {'app': 'claude-desktop', 'ok': True, 'detail': 'ok'},
                probe_opencode=lambda: {'app': 'opencode', 'ok': True, 'detail': 'ok'},
                probe_antigravity=lambda: {'app': 'antigravity', 'ok': True, 'detail': 'ok'},
                check_evolve=lambda: [],
                run_intake=lambda: ({'intake': {'channels': 1, 'new': 0, 'errors': []}}, ''),
            ):
                result = guard.run_guard()
            self.assertTrue(result['ok'], result['problems'])
            state_shortlist = state / 'signals' / 'daily-shortlist.md'
            vault_shortlist = vault / 'harness' / 'daily-shortlist.md'
            self.assertTrue(state_shortlist.is_file())
            self.assertTrue(vault_shortlist.is_file())
            text = state_shortlist.read_text(encoding='utf-8')
            self.assertIn('# Daily Morning Shortlist', text)
            self.assertIn('Top 3 Proposals', text)
            self.assertEqual(text, vault_shortlist.read_text(encoding='utf-8'))

    def test_daily_shortlist_is_non_fatal_when_signals_or_ideate_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            state, vault = Path(tmp) / 'state', Path(tmp) / 'missing-vault'
            with mock.patch.multiple(
                guard,
                state_dir=lambda: state,
                vault_root=lambda: vault,
                sh=lambda *a, **k: (0, 'active\n', ''),
                check_wiring=lambda: [],
                check_claude_code=lambda: {'app': 'claude', 'ok': True, 'detail': 'ok'},
                check_claude_desktop=lambda: {'app': 'claude-desktop', 'ok': True, 'detail': 'ok'},
                probe_opencode=lambda: {'app': 'opencode', 'ok': True, 'detail': 'ok'},
                probe_antigravity=lambda: {'app': 'antigravity', 'ok': True, 'detail': 'ok'},
                check_evolve=lambda: [],
                run_intake=lambda: ({'intake': {'channels': 1, 'new': 0, 'errors': []}}, ''),
            ), mock.patch.dict(sys.modules, {'harness_runtime.signals': None, 'ideate': None}):
                result = guard.run_guard()
            self.assertTrue(result['ok'], result['problems'])
            state_shortlist = state / 'signals' / 'daily-shortlist.md'
            self.assertTrue(state_shortlist.is_file())
            self.assertIn('Non-fatal errors', state_shortlist.read_text(encoding='utf-8'))
            self.assertFalse((vault / 'harness' / 'daily-shortlist.md').exists())


class GuardModelDefaultTests(unittest.TestCase):
    def test_probes_omit_model_flags_unless_explicitly_set(self):
        seen_attempts = []

        def fake_live(app, attempts, reader):
            seen_attempts.append((app, attempts))
            return {'app': app, 'ok': True, 'detail': 'ok'}

        with mock.patch.object(guard, 'PROBE_MODELS', ()), \
             mock.patch.object(guard.shutil, 'which', return_value='/usr/bin/opencode'), \
             mock.patch.object(guard, 'live_probe', side_effect=fake_live):
            guard.probe_opencode()

        self.assertEqual(seen_attempts[0][0], 'opencode')
        self.assertTrue(all('-m' not in cmd for cmd in seen_attempts[0][1]))

        seen_attempts.clear()
        with mock.patch.object(guard, 'PROBE_MODELS', ('vendor/session-x',)), \
             mock.patch.object(guard.shutil, 'which', return_value='/usr/bin/opencode'), \
             mock.patch.object(guard, 'live_probe', side_effect=fake_live):
            guard.probe_opencode()
        self.assertTrue(all('-m' in cmd and cmd[cmd.index('-m') + 1] == 'vendor/session-x' for cmd in seen_attempts[0][1]))

        seen_attempts.clear()
        with mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch.object(guard.shutil, 'which', return_value='/usr/bin/claude'), \
             mock.patch.object(guard, 'live_probe', side_effect=fake_live):
            os.environ.pop('FLEET_GUARD_CLAUDE_MODEL', None)
            guard.probe_claude()
        self.assertEqual(seen_attempts[0][0], 'claude-live')
        self.assertNotIn('--model', seen_attempts[0][1][0])


if __name__ == '__main__':
    unittest.main()