"""Tests for scripts/feedback.py closed-loop Trust Pyramid routing and session mining."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

import feedback  # noqa: E402


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / 'state'
        self.vault = self.root / 'vault'
        self.vault.mkdir(parents=True)
        (self.vault / 'Home.md').write_text('# Home\n', encoding='utf-8')
        (self.vault / 'inbox.md').write_text('# Inbox\n', encoding='utf-8')
        self.fb_path = self.state / 'feedback' / 'feedback.jsonl'

    def test_scrubs_home_paths_and_dedups_through_trust_pyramid(self):
        env = {
            **os.environ,
            'HARNESS_HOME': str(self.state),
            'FLEET_VAULT': str(self.vault),
            'HARNESS_NO_HINDSIGHT': '1',
        }
        with mock.patch.dict(os.environ, env, clear=False):
            r1 = feedback.record_feedback(
                'friction',
                'cli-ergonomics',
                f'Command failed in {Path.home()}/secret/proj\nwith multiline',
                evidence=f'stderr at /Users/otheruser/app/run.py',
                feedback_path=self.fb_path,
                state_root=self.state,
            )
            self.assertEqual(r1['count'], 1)
            self.assertEqual(r1['status'], 'open')
            self.assertEqual(r1['routed_to'], 'none')
            self.assertNotIn(str(Path.home()), r1['summary'])
            self.assertNotIn('/Users/otheruser', r1['evidence'])
            self.assertNotIn('\n', r1['summary'])
            self.assertTrue(r1['id'].startswith('fb_'))

            # 2nd occurrence (same normalized text, different spacing/case) -> Rule B: lessons.py
            r2 = feedback.record_feedback(
                'friction',
                'cli-ergonomics',
                f'command failed in  {Path.home()}/secret/proj with multiline',
                feedback_path=self.fb_path,
                state_root=self.state,
            )
            self.assertEqual(r2['id'], r1['id'])
            self.assertEqual(r2['count'], 2)
            self.assertEqual(r2['status'], 'routed')
            self.assertEqual(r2['routed_to'], 'lesson')
            lessons_text = (self.state / 'top-lessons.md').read_text(encoding='utf-8')
            self.assertIn('[cli-ergonomics]', lessons_text)

            # 3rd occurrence -> Rule C: proposals.md + vault/inbox.md + 2x auto-repeated lesson note
            r3 = feedback.record_feedback(
                'friction',
                'cli-ergonomics',
                f'Command failed in {Path.home()}/secret/proj with multiline',
                feedback_path=self.fb_path,
                state_root=self.state,
            )
            self.assertEqual(r3['count'], 3)
            self.assertEqual(r3['status'], 'routed')
            self.assertEqual(r3['routed_to'], 'proposal')
            proposals = (self.state / 'proposals.md').read_text(encoding='utf-8')
            self.assertIn(r3['signature'], proposals)
            self.assertIn(r3['pyramid_target'], proposals)
            inbox = (self.vault / 'inbox.md').read_text(encoding='utf-8')
            self.assertIn(r3['signature'], inbox)
            auto_notes = list((self.state / 'lessons').glob('auto-repeated-*.md'))
            self.assertEqual(len(auto_notes), 1)

            # 4th occurrence increments count without duplicating proposal/inbox entry
            r4 = feedback.record_feedback(
                'friction',
                'cli-ergonomics',
                f'Command failed in {Path.home()}/secret/proj with multiline',
                feedback_path=self.fb_path,
                state_root=self.state,
            )
            self.assertEqual(r4['count'], 4)
            self.assertEqual((self.vault / 'inbox.md').read_text(encoding='utf-8').count(r3['signature']), 1)

    def test_rule_a_routes_tool_failure_to_forge_when_tool_exists(self):
        fake_forge = mock.Mock()
        fake_forge.list_tools.return_value = [{'name': 'slug-check', 'kind': 'verifier'}]
        with mock.patch.dict(sys.modules, {'harness_runtime.forge': fake_forge}):
            # Also patch attribute on harness_runtime if already imported
            import harness_runtime
            with mock.patch.object(harness_runtime, 'forge', fake_forge, create=True):
                rec = feedback.record_feedback(
                    'tool_failure',
                    'tool-forge',
                    'slug-check accepted uppercase',
                    tool_name='slug-check',
                    feedback_path=self.fb_path,
                    state_root=self.state,
                )
        self.assertEqual(rec['routed_to'], 'forge_feedback')
        self.assertEqual(rec['pyramid_target'], 'forge-tool')
        self.assertEqual(rec['status'], 'routed')
        fake_forge.add_feedback.assert_called_once()
        call_args = fake_forge.add_feedback.call_args
        self.assertEqual(call_args[0][0], 'slug-check')
        self.assertEqual(call_args[0][1]['kind'], 'negative')

    def test_list_summary_and_resolve_lifecycle(self):
        r1 = feedback.record_feedback(
            'missed_skill', 'skills', 'Missed tool-forge skill on CLI build',
            feedback_path=self.fb_path, state_root=self.state,
        )
        r2 = feedback.record_feedback(
            'regression', 'ratchet', 'Keep rule allowed regression',
            feedback_path=self.fb_path, state_root=self.state,
        )
        all_items = feedback.list_feedback(feedback_path=self.fb_path)
        self.assertEqual(len(all_items), 2)
        self.assertEqual(len(feedback.list_feedback(kind='regression', feedback_path=self.fb_path)), 1)

        resolved = feedback.resolve_feedback(r1['id'], status='resolved', feedback_path=self.fb_path)
        self.assertEqual(resolved['status'], 'resolved')
        self.assertEqual(len(feedback.list_feedback(status='open', feedback_path=self.fb_path)), 1)

        summary = feedback.feedback_summary(days=30, feedback_path=self.fb_path)
        self.assertEqual(summary['total'], 2)
        self.assertEqual(summary['open'], 1)
        self.assertEqual(summary['resolved'], 1)
        self.assertEqual(summary['by_kind']['missed_skill'], 1)
        self.assertEqual(summary['by_kind']['regression'], 1)

        with self.assertRaises(KeyError):
            feedback.resolve_feedback('fb_doesnotexist', feedback_path=self.fb_path)

        # Recording same signature after resolve starts a fresh open entry with distinct id
        r1_again = feedback.record_feedback(
            'missed_skill', 'skills', 'Missed tool-forge skill on CLI build',
            feedback_path=self.fb_path, state_root=self.state,
        )
        self.assertNotEqual(r1_again['id'], r1['id'])
        self.assertEqual(r1_again['status'], 'open')

    def test_mine_sessions_is_read_only_and_detects_pipes_inline_python_and_pushback(self):
        tdir = self.root / 'transcripts'
        tdir.mkdir()
        tfile = tdir / 'session1.jsonl'
        lines = [
            json.dumps({'type': 'tool_use', 'part': {'state': {'input': {'command': f'fleet status | head -n 5 # {Path.home()}/x'}}}}),
            json.dumps({'type': 'tool_use', 'part': {'state': {'input': {'command': 'python3 -c "import json; print(1)"'}}}}),
            json.dumps({'type': 'USER_INPUT', 'content': '<USER_REQUEST>No, stop doing that and actually check the file first.</USER_REQUEST>'}),
            json.dumps({'role': 'user', 'content': "Why did you edit the wrong file? Don't do that."}),
            'not json at all',
        ]
        original = '\n'.join(lines) + '\n'
        tfile.write_text(original, encoding='utf-8')

        findings = feedback.mine_sessions(paths=[tdir], limit=10)
        self.assertGreaterEqual(len(findings), 3)
        patterns = {f['pattern'] for f in findings}
        self.assertIn('pipe_head', patterns)
        self.assertIn('python_inline', patterns)
        self.assertIn('user_pushback', patterns)
        for item in findings:
            self.assertNotIn(str(Path.home()), item['summary'])
            self.assertNotIn(str(Path.home()), item['file'])
        self.assertEqual(tfile.read_text(encoding='utf-8'), original)

    def test_cli_subcommands_with_state_and_json(self):
        env = {**os.environ, 'HARNESS_NO_HINDSIGHT': '1', 'FLEET_VAULT': str(self.vault)}
        script = str(ROOT / 'scripts' / 'feedback.py')

        def run_cli(*args):
            return subprocess.run(
                [sys.executable, script, *args],
                env=env, capture_output=True, text=True, timeout=20,
            )

        rec = run_cli(
            '--state', str(self.state),
            'record', '--kind', 'correction', '--area', 'tests',
            '--summary', 'Always test error paths', '--json',
        )
        self.assertEqual(rec.returncode, 0, rec.stderr)
        rec_data = json.loads(rec.stdout)
        self.assertEqual(rec_data['kind'], 'correction')

        lst = run_cli('--state', str(self.state), 'list', '--json')
        self.assertEqual(lst.returncode, 0, lst.stderr)
        self.assertEqual(len(json.loads(lst.stdout)), 1)

        summ = run_cli('--state', str(self.state), 'summary', '--days', '7', '--json')
        self.assertEqual(summ.returncode, 0, summ.stderr)
        self.assertEqual(json.loads(summ.stdout)['total'], 1)

        res = run_cli('--state', str(self.state), 'resolve', rec_data['id'], '--status', 'retired', '--json')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)['status'], 'retired')


if __name__ == '__main__':
    unittest.main()
