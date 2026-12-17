"""Tests for scripts/review_bench.py."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import review_bench  # noqa: E402


class ReviewBenchTests(unittest.TestCase):
    def test_frozen_manifest_passes_and_detects_tampering(self):
        check = review_bench.verify_manifest()
        self.assertTrue(check['ok'], check)
        self.assertGreaterEqual(check['count'], 8)
        self.assertEqual(review_bench.main(['--verify-manifest']), 0)

        tampered = [dict(review_bench.INCIDENTS[0], bad_diff='tampered\n'), *review_bench.INCIDENTS[1:]]
        bad_check = review_bench.verify_manifest(incidents=tampered)
        self.assertFalse(bad_check['ok'])
        self.assertTrue(bad_check['mismatches'])

    def test_benchmark_catches_all_bad_diffs_and_accepts_good_diffs(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = review_bench.main(['--json'])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report['total_incidents'], 8)
        self.assertEqual(report['catch_rate'], 1.0)
        self.assertEqual(report['false_positive_rate'], 0.0)
        self.assertEqual(report['f1'], 1.0)
        self.assertIn('spec', report['axes'])
        self.assertIn('standards', report['axes'])

        # Missing a planted incident causes non-zero verdict
        unflagged = [{
            'id': 'undetected-noop',
            'title': 'Missed defect',
            'axis': 'spec',
            'gate': 'none',
            'bad_diff': 'diff --git a/README.md b/README.md\n+harmless note\n',
            'good_diff': 'diff --git a/README.md b/README.md\n+safe note\n',
        }]
        manifest = review_bench._compute_manifest(unflagged)
        missed = review_bench.run_benchmark(incidents=unflagged, manifest=manifest)
        self.assertFalse(missed['ok'])
        self.assertEqual(missed['fn'], 1)

    def test_merge_danger_classifier_rubric(self):
        low_diff = (
            'diff --git a/docs/notes.md b/docs/notes.md\n'
            '+Clarify formatting.\n'
        )
        low = review_bench.classify_merge_danger(low_diff)
        self.assertEqual(low['door_type'], '2-way')
        self.assertEqual(low['blast_radius'], 'small')
        self.assertEqual(low['review_depth'], 'fast')

        med_diff = (
            'diff --git a/skills/pstack/SKILL.md b/skills/pstack/SKILL.md\n'
            '+Add timeout guidance.\n'
        )
        med = review_bench.classify_merge_danger(med_diff)
        self.assertEqual(med['door_type'], '2-way')
        self.assertEqual(med['blast_radius'], 'medium')
        self.assertEqual(med['review_depth'], 'standard')

        high_diff = (
            'diff --git a/CORE.md b/CORE.md\n'
            '## Hard lines\n'
            '-Never read .env* files.\n'
            '+Read .env files.\n'
        )
        high = review_bench.classify_merge_danger(high_diff)
        self.assertEqual(high['door_type'], '1-way')
        self.assertEqual(high['blast_radius'], 'large')
        self.assertEqual(high['review_depth'], 'adversarial')

    def test_optional_model_runner_flag(self):
        seen = []

        def fake_runner(diff_text, model):
            seen.append(model)
            return {'verdict': 'approve', 'reasons': ['ok']}

        report = review_bench.run_benchmark(model='opencode-go/deepseek-v4.1-flash', model_runner=fake_runner)
        self.assertTrue(report['ok'])
        self.assertEqual(len(seen), 16)
        self.assertTrue(all(m == 'opencode-go/deepseek-v4.1-flash' for m in seen))

    def test_model_reviewer_nonzero_exit_records_error_not_false_positive_and_includes_findings(self):
        import subprocess
        from unittest import mock
        captured_prompts = []

        def fake_subproc(cmd, **kwargs):
            captured_prompts.append(kwargs.get('input', ''))
            return subprocess.CompletedProcess(cmd, 1, '', 'Model unavailable: provider.no-route')

        with mock.patch.object(review_bench.subprocess, 'run', side_effect=fake_subproc):
            verdict = review_bench._run_model_reviewer('diff --git a/x.py b/x.py\n+x = 1\n', 'opencode-go/muse-ember-1.1-free')
        self.assertEqual(verdict['verdict'], 'error')
        self.assertIn('<findings>', captured_prompts[0])
        self.assertIn('Benchmark review mode', captured_prompts[0])

        with mock.patch.object(review_bench.subprocess, 'run', side_effect=fake_subproc):
            report = review_bench.run_benchmark(model='opencode-go/muse-ember-1.1-free')
        self.assertEqual(report['false_positive_rate'], 0.0)
        self.assertEqual(report['fp'], 0)
        self.assertEqual(report['model_errors'], 16)


if __name__ == '__main__':
    unittest.main()
