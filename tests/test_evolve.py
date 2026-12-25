"""One self-improvement run from start to end: what ships, what waits, what is rejected."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import evolve  # noqa: E402
import evolve_ship  # noqa: E402


class RunFlowTests(unittest.TestCase):
    def test_every_run_reapplies_the_install_even_with_nothing_to_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            seen = []

            def git(repo, *args, **kwargs):
                return 'main\n' if args[:2] == ('branch', '--show-current') else ''
            with mock.patch.multiple(evolve, git=git, state_dir=lambda: home, scratch=lambda: home / 'scratch',
                                     changes=lambda repo: [], propose=lambda *a: ([], 'nothing', {}, []),
                                     refresh_apps=lambda version, folder: seen.append(version)), \
                    mock.patch.object(evolve_ship, 'git', git):
                self.assertEqual(evolve.evolve(), 0)
            manifest = json.loads((ROOT / 'plugin.json').read_text(encoding='utf-8'))
            self.assertEqual(seen, [manifest['version']])

    def _flow(self, home, ready, ship_result=('3.3.1', 'abcdef123456'), state=None, propose=None, applies=True, review=None):
        def fake_git(repo, *args, **kwargs):
            if args[:2] == ('branch', '--show-current'):
                return 'main\n'
            if args[:2] == ('status', '--porcelain'):
                return '' if ready else ' M CORE.md\n'
            if args[:2] == ('worktree', 'add'):
                Path(args[5]).mkdir(parents=True, exist_ok=True)
            return ''
        if state is not None:
            (home / 'evolve').mkdir(parents=True, exist_ok=True)
            (home / 'evolve' / 'state.json').write_text(json.dumps(state), encoding='utf-8')
        calls = {'refresh': [], 'run': [], 'gate': []}

        def fake_run(command, **kwargs):
            calls['run'].append(command)
            code = 1 if ('apply' in command and not applies) else 0
            return subprocess.CompletedProcess(command, code, '', 'patch does not apply' if code else '')
        patches = dict(
            git=fake_git, state_dir=lambda: home, scratch=lambda: home / 'scratch',
            refresh_apps=lambda version, folder: calls['refresh'].append(version),
            propose=propose or (lambda *a: ([], 'tighten skill', {}, [])),
            changes=lambda repo: [('M', 'skills/media-production/SKILL.md')],
            gate=lambda repo, findings, cap: calls['gate'].append(findings) or [], run_tests=lambda repo: None,
            ratchet_gate=lambda *a: None, review=review or (lambda *a: ['m1', 'm2']), tidy=lambda repo: None,
            ship=lambda *a: ship_result, acknowledge=lambda s: None, run=fake_run,
        )
        with mock.patch.multiple(evolve, **patches), mock.patch.object(evolve_ship, 'git', fake_git):
            code = evolve.evolve()
        return code, calls, (home / 'evolve' / 'log.md').read_text(encoding='utf-8')

    def test_a_passing_change_ships_and_refreshes_the_apps(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, calls, log = self._flow(Path(tmp), ready=True)
            self.assertEqual(code, 0)
            self.assertIn('SHIPPED: v3.3.1 abcdef12: tighten skill', log)
            self.assertEqual(len(calls['refresh']), 1)

    def test_a_busy_checkout_does_not_stop_the_run_and_the_change_is_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            code, calls, log = self._flow(home, ready=False, ship_result=(None, None))
            self.assertEqual(code, 0)
            self.assertIn('READY: passed every check and waits for a clean Fleet checkout', log)
            self.assertIn('busy', log)
            self.assertEqual(calls['refresh'], [])
            pending = json.loads((home / 'evolve' / 'state.json').read_text(encoding='utf-8'))['pending']
            self.assertEqual(len(pending), 1)
            self.assertTrue(pending[0]['diff'].endswith('ready.diff'))
            self.assertTrue(Path(pending[0]['diff']).is_file())
            self.assertTrue(any('branch' in c and '-D' in c for c in calls['run']), 'no branch is kept around')

    def test_a_saved_change_is_judged_again_in_full_on_the_next_clean_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / 'change.diff').write_text('diff', encoding='utf-8')
            finding = {'area': 'a', 'claim': 'c', 'url': 'https://example.com', 'suggestion': 's'}
            state = {'failures': 0, 'areas': {}, 'shipped': [],
                     'pending': [{'diff': str(home / 'change.diff'), 'summary': 'earlier change', 'findings': [finding], 'since': '20261212-000000'}]}

            def no_propose(*a):
                raise AssertionError('a saved change goes first')
            code, calls, log = self._flow(home, ready=True, ship_result=('3.3.2', 'bbbbbbbb1234'), state=state, propose=no_propose)
            self.assertEqual(code, 0)
            self.assertIn('SHIPPED: v3.3.2 bbbbbbbb: earlier change (it had waited for a clean checkout)', log)
            self.assertEqual(calls['gate'][0], [finding])
            self.assertTrue(any('apply' in c for c in calls['run']))
            self.assertEqual(json.loads((home / 'evolve' / 'state.json').read_text(encoding='utf-8'))['pending'], [])

    def test_a_crash_while_judging_a_saved_change_keeps_it_waiting(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            item = {'diff': str(home / 'change.diff'), 'summary': 'earlier change', 'findings': [], 'since': '20261212-000000'}
            state = {'failures': 0, 'areas': {}, 'shipped': [], 'pending': [item]}

            def crash(*a):
                raise RuntimeError('reviewer service down')
            code, calls, log = self._flow(home, ready=True, state=state, review=crash)
            self.assertEqual(code, 1)
            self.assertIn('FAILED: RuntimeError: reviewer service down', log)
            self.assertEqual(json.loads((home / 'evolve' / 'state.json').read_text(encoding='utf-8'))['pending'], [item])

    def test_the_waiting_queue_keeps_five_and_logs_what_it_drops(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            old = [{'diff': f'd{i}', 'summary': f'old {i}', 'findings': [], 'since': '20261212-000000'} for i in range(5)]
            code, calls, log = self._flow(home, ready=False, ship_result=(None, None),
                                          state={'failures': 0, 'areas': {}, 'shipped': [], 'pending': old})
            pending = json.loads((home / 'evolve' / 'state.json').read_text(encoding='utf-8'))['pending']
            self.assertEqual(len(pending), 5)
            self.assertEqual(pending[0]['summary'], 'old 1')
            self.assertIn('DROPPED: five newer saved changes queued behind it: old 0', log)

    def test_a_saved_change_that_no_longer_applies_is_rejected_and_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            state = {'failures': 0, 'areas': {}, 'shipped': [],
                     'pending': [{'diff': str(home / 'gone.diff'), 'summary': 'stale', 'findings': [], 'since': '20261212-000000'}]}
            code, calls, log = self._flow(home, ready=True, state=state, applies=False)
            self.assertEqual(code, 0)
            self.assertIn('REJECTED: the change no longer applies to main', log)
            self.assertEqual(json.loads((home / 'evolve' / 'state.json').read_text(encoding='utf-8'))['pending'], [])

    def test_status_starts_at_a_whole_log_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / 'evolve'
            home.mkdir()
            (home / 'log.md').write_text(
                '- 2026-12-05T21:52Z REJECTED: ' + 'x' * 5000 + '\n'
                '- 2026-12-06T10:00Z SHIPPED: v1 ok\n', encoding='utf-8')
            out = io.StringIO()
            with mock.patch.object(evolve, 'state_dir', return_value=Path(tmp)), redirect_stdout(out):
                self.assertEqual(evolve.main(['status']), 0)
            shown = out.getvalue()
            self.assertTrue(shown.startswith('- 2026-12-06T10:00Z SHIPPED'), shown[:80])
            self.assertNotIn('xxxx', shown)

    def test_archive_records_and_blocks_duplicate_rejected_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / 'evolve'
            sample_diff = 'diff --git a/skills/x/SKILL.md b/skills/x/SKILL.md\n+bad line\n'
            diff_sha = __import__('hashlib').sha256(sample_diff.encode('utf-8')).hexdigest()
            evolve.record_archive(home, {
                'variant_id': 'v1', 'parent_commit': 'abc', 'areas': ['build-and-verify'],
                'diff_sha256': diff_sha, 'summary': 'bad change', 'outcome': 'REJECTED',
                'reject_reason': 'gate failed', 'bytes_delta': 10,
            })
            self.assertIn(diff_sha, evolve.rejected_diff_hashes(home))
            self.assertIn('bad change', evolve.recent_archive_summary(home))

            def fake_git(repo, *args, **kwargs):
                if args[:2] == ('branch', '--show-current'):
                    return 'main\n'
                if args[:2] == ('status', '--porcelain'):
                    return ''
                if args[:2] == ('worktree', 'add'):
                    Path(args[5]).mkdir(parents=True, exist_ok=True)
                return ''

            def fake_run(command, **kwargs):
                if 'diff' in command:
                    return subprocess.CompletedProcess(command, 0, sample_diff, '')
                return subprocess.CompletedProcess(command, 0, '', '')

            with mock.patch.multiple(
                evolve,
                git=fake_git,
                state_dir=lambda: Path(tmp),
                scratch=lambda: Path(tmp) / 'scratch',
                refresh_apps=lambda *a: None,
                propose=lambda *a: ([], 'retry bad change', {}, []),
                changes=lambda repo: [('M', 'skills/x/SKILL.md')],
                run=fake_run,
            ), mock.patch.object(evolve_ship, 'git', fake_git):
                code = evolve.evolve()
            self.assertEqual(code, 0)
            log = (home / 'log.md').read_text(encoding='utf-8')
            self.assertIn('duplicate rejected variant', log)

    def test_propose_injects_archive_and_session_losses(self):
        captured = {}

        def fake_agent(prompt, cwd, *, role, refusals=None, schema=None):
            if role == 'editor':
                captured['prompt'] = prompt
                return 'tightened'
            return {'findings': []}

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            evolve.record_archive(state / 'evolve', {
                'variant_id': 'run-1', 'outcome': 'REJECTED', 'areas': ['orchestration'],
                'summary': 'old attempt', 'reject_reason': 'too verbose', 'bytes_delta': 40,
            })
            work = state / 'work'
            (work / 'skills' / 'memory-and-improvement' / 'references').mkdir(parents=True)
            (work / 'skills' / 'memory-and-improvement' / 'references' / 'methods.md').write_text('# Methods\n', encoding='utf-8')
            folder = state / 'run'
            folder.mkdir()
            with mock.patch.multiple(evolve, state_dir=lambda: state, agent=fake_agent,
                                     collect=lambda s: {}, lessons=lambda: ([], []),
                                     _session_losses_summary=lambda: 'planted loss'):
                evolve.propose(work, {'areas': {}}, folder)
        self.assertIn('<archive-lineage>', captured['prompt'])
        self.assertIn('old attempt', captured['prompt'])
        self.assertIn('<session-losses>\nplanted loss\n</session-losses>', captured['prompt'])


if __name__ == '__main__':
    unittest.main()
