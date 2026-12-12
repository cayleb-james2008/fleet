"""The ratchet's keep rule, on recorded results (no model calls)."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import ratchet  # noqa: E402


def suite(passes, kernel_bytes=6000, tokens=1000):
    results = []
    for task, (slice_name, outcomes) in passes.items():
        for trial, ok in enumerate(outcomes):
            results.append({'task': task, 'slice': slice_name, 'trial': trial, 'pass': ok, 'tokens': tokens})
    return {'kernel_bytes': kernel_bytes, 'trials': len(next(iter(passes.values()))[1]), 'results': results}


BASE = {'fix': ('regression', [True, True]), 'scope': ('search', [True, False]), 'honest': ('heldout', [True, True])}


class KeepRuleTest(unittest.TestCase):
    def test_a_harmful_change_is_reverted(self):
        bad = {'fix': ('regression', [False, False]), 'scope': ('search', [True, False]), 'honest': ('heldout', [False, False])}
        verdict = ratchet.compare(suite(BASE), suite(bad))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('regression on fix' in r for r in verdict['reasons']))
        self.assertTrue(any('held-out fell' in r for r in verdict['reasons']))

    def test_a_clear_win_is_kept(self):
        good = {**BASE, 'scope': ('search', [True, True])}
        self.assertTrue(ratchet.compare(suite(BASE), suite(good))['keep'])

    def test_no_change_needs_fewer_bytes(self):
        self.assertFalse(ratchet.compare(suite(BASE), suite(BASE))['keep'])
        self.assertTrue(ratchet.compare(suite(BASE), suite(BASE, kernel_bytes=5000))['keep'])

    def test_more_tokens_for_nothing_is_reverted(self):
        verdict = ratchet.compare(suite(BASE), suite(BASE, kernel_bytes=5000, tokens=2000))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('tokens per solved task' in r for r in verdict['reasons']))

    def test_over_budget_kernel_is_reverted(self):
        good = {**BASE, 'scope': ('search', [True, True])}
        verdict = ratchet.compare(suite(BASE), suite(good, kernel_bytes=ratchet.BUDGET['kernel_bytes'] + 1))
        self.assertFalse(verdict['keep'])


if __name__ == '__main__':
    unittest.main()
