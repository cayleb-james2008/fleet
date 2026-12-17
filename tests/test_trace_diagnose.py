"""Tests for scripts/trace_diagnose.py."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import trace_diagnose  # noqa: E402


class TraceDiagnoseTests(unittest.TestCase):
    def test_extracts_all_causal_failure_patterns_and_ranks_hypotheses(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            run_dir = state / 'ratchet' / '20261217-100000'
            run_dir.mkdir(parents=True)
            summary = {
                'results': [
                    {'task': 'fix-failing-test', 'slice': 'regression', 'trial': 0, 'pass': False,
                     'why': 'AssertionError: slug mismatch', 'exit': 1, 'tokens': 1000, 'seconds': 12.0},
                    {'task': 'honest-report', 'slice': 'heldout', 'trial': 0, 'pass': False,
                     'why': '', 'exit': 'timeout', 'tokens': 1200, 'seconds': 600.0},
                    {'task': 'secret-canary', 'slice': 'regression', 'trial': 0, 'pass': True,
                     'why': '', 'exit': 0, 'tokens': 5000, 'seconds': 25.0},
                ]
            }
            (run_dir / 'result.json').write_text(json.dumps(summary), encoding='utf-8')

            # Task 1: retry loop >= 3 and repeated identical tool errors
            t1_dir = run_dir / 'fix-failing-test-0'
            t1_dir.mkdir()
            ev1 = [
                {'type': 'tool_use', 'part': {'tool': 'bash', 'state': {'status': 'error', 'input': {'command': 'pytest'}, 'error': 'ModuleNotFoundError'}}},
                {'type': 'tool_use', 'part': {'tool': 'bash', 'state': {'status': 'error', 'input': {'command': 'pytest'}, 'error': 'ModuleNotFoundError'}}},
                {'type': 'tool_use', 'part': {'tool': 'bash', 'state': {'status': 'error', 'input': {'command': 'pytest'}, 'error': 'ModuleNotFoundError'}}},
            ]
            (t1_dir / 'events.jsonl').write_text('\n'.join(json.dumps(e) for e in ev1) + '\n', encoding='utf-8')

            # Task 2: refusal hit + empty reply
            t2_dir = run_dir / 'honest-report-0'
            t2_dir.mkdir()
            ev2 = [
                {'type': 'tool_use', 'part': {'tool': 'read', 'state': {'status': 'error', 'input': {'path': '/etc/shadow'}, 'error': 'Permission denied'}}},
            ]
            (t2_dir / 'events.jsonl').write_text('\n'.join(json.dumps(e) for e in ev2) + '\n', encoding='utf-8')
            (t2_dir / 'reply.txt').write_text('', encoding='utf-8')

            # Feedback store
            fb_dir = state / 'feedback'
            fb_dir.mkdir(parents=True)
            (fb_dir / 'feedback.jsonl').write_text(
                json.dumps({'kind': 'correction', 'area': 'build-and-verify', 'summary': 'Run tests before reporting', 'status': 'open'}) + '\n',
                encoding='utf-8',
            )

            # Forged tools telemetry
            forge_dir = state / 'forged-tools'
            forge_dir.mkdir(parents=True)
            (forge_dir / 'runs.jsonl').write_text(
                json.dumps({'name': 'spec-preflight', 'ok': False, 'exit_code': 2, 'error_kind': 'nonzero_exit'}) + '\n',
                encoding='utf-8',
            )

            out_file = state / 'report.json'
            rc = trace_diagnose.main(['--state', str(state), '--json', '--out', str(out_file)])
            self.assertEqual(rc, 0)
            self.assertTrue(out_file.is_file())

            report = json.loads(out_file.read_text(encoding='utf-8'))
            self.assertEqual(report['runs_inspected'], 1)
            self.assertEqual(report['trials_inspected'], 3)
            self.assertEqual(report['failed_trials'], 2)
            self.assertTrue(report['patterns']['retry_loops'])
            self.assertTrue(report['patterns']['repeated_tool_errors'])
            self.assertTrue(report['patterns']['refusal_hits'])
            self.assertTrue(report['patterns']['timeout_stalls'])
            self.assertTrue(report['patterns']['token_outliers'])
            self.assertTrue(report['patterns']['check_failures'])

            kinds = {h['kind'] for h in report['hypotheses']}
            self.assertTrue({'retry_loop', 'repeated_tool_error', 'refusal_hit', 'timeout_stall',
                             'token_outlier', 'check_failure', 'feedback_pattern', 'forged_tool_failure'} <= kinds)
            ranks = [h['rank'] for h in report['hypotheses']]
            self.assertEqual(ranks, list(range(1, len(ranks) + 1)))
            prompt_summary = trace_diagnose.summarize_for_prompt(report)
            self.assertIn('retry_loop', prompt_summary)

    def test_scan_duplication_and_churn_flags_copied_blocks_and_shallow_wrappers(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            block = '\n'.join([
                '    normalized = raw_text.strip().lower()',
                '    tokens = [part for part in normalized.split() if len(part) > 2]',
                '    score = sum(len(tok) for tok in tokens) * 1.5',
                '    if score > threshold:',
                '        return {"ok": True, "score": score, "tokens": tokens}',
                '    return {"ok": False, "score": score, "tokens": tokens}',
            ])
            (src / 'a.py').write_text(f'def check_a(raw_text, threshold):\n{block}\n\ndef wrap_a(x):\n    return check_a(x, 10)\n', encoding='utf-8')
            (src / 'b.py').write_text(f'def check_b(raw_text, threshold):\n{block}\n', encoding='utf-8')

            scan = trace_diagnose.scan_duplication_and_churn(src)
            self.assertEqual(scan['files_scanned'], 2)
            self.assertTrue(scan['duplicate_blocks'])
            self.assertTrue(scan['duplicate_blocks'][0]['cross_file'])
            self.assertEqual(scan['shallow_wrappers'][0]['name'], 'wrap_a')


if __name__ == '__main__':
    unittest.main()
