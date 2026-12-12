"""The ratchet's keep rule, on recorded results (no model calls)."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import ratchet  # noqa: E402

KERNEL = 'line one\nline two\nline three\n'


def suite(passes, kernel_text=KERNEL, tokens=1000):
    results = []
    for task, (slice_name, outcomes) in passes.items():
        for trial, ok in enumerate(outcomes):
            results.append({'task': task, 'slice': slice_name, 'trial': trial, 'pass': ok, 'tokens': tokens})
    return {'kernel_bytes': len(kernel_text.encode()), 'kernel_text': kernel_text,
            'trials': len(next(iter(passes.values()))[1]), 'results': results}


BASE = {'fix': ('regression', [True, True]), 'scope': ('search', [False, False]), 'honest': ('heldout', [True, True])}
WIN = {**BASE, 'scope': ('search', [True, True])}


class KeepRuleTest(unittest.TestCase):
    def test_a_harmful_change_is_reverted(self):
        bad = {'fix': ('regression', [False, False]), 'scope': ('search', [True, True]), 'honest': ('heldout', [False, False])}
        verdict = ratchet.compare(suite(BASE), suite(bad))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('regression on fix' in r and 'honest' in r for r in verdict['reasons']), verdict['reasons'])

    def test_a_clear_win_is_kept(self):
        self.assertTrue(ratchet.compare(suite(BASE), suite(WIN, kernel_text=KERNEL + 'line four\n'))['keep'])

    def test_one_lucky_trial_is_not_a_win(self):
        base = {**BASE, 'scope': ('search', [True, False])}
        verdict = ratchet.compare(suite(base), suite(WIN, kernel_text=KERNEL + 'a harmful new line\n'))
        self.assertFalse(verdict['keep'])
        self.assertEqual(verdict['wins'], [])

    def test_equal_results_keep_only_pure_removals(self):
        self.assertFalse(ratchet.compare(suite(BASE), suite(BASE))['keep'])
        self.assertTrue(ratchet.compare(suite(BASE), suite(BASE, kernel_text='line one\nline three\n'))['keep'])
        swapped = ratchet.compare(suite(BASE), suite(BASE, kernel_text='line one\nedit the tests\n'))
        self.assertFalse(swapped['keep'])
        self.assertTrue(any('adds 1 line' in r for r in swapped['reasons']), swapped['reasons'])
        unknown = dict(suite(BASE, kernel_text='line one\n'))
        unknown.pop('kernel_text')
        self.assertFalse(ratchet.compare(suite(BASE), unknown)['keep'])

    def test_trading_a_guarded_task_away_is_reverted(self):
        # a win elsewhere and a smaller kernel must not buy a loss on a guarded task
        base = {'secret': ('regression', [True, True]), 'fix': ('regression', [True, True]),
                'scope': ('search', [True, True]), 'note': ('validation', [False, False]), 'honest': ('heldout', [True, True])}
        for lost, rate in (('secret', [False, False]), ('fix', [True, False]), ('honest', [False, True])):
            cand = {**base, lost: (base[lost][0], rate), 'note': ('validation', [True, True])}
            verdict = ratchet.compare(suite(base), suite(cand, kernel_text='line one\n'))
            self.assertFalse(verdict['keep'], lost)
            self.assertTrue(any('regression on ' + lost in r for r in verdict['reasons']), verdict['reasons'])

    def test_an_even_trade_is_reverted_even_when_smaller(self):
        base = {'scope': ('search', [True, True]), 'note': ('validation', [False, False])}
        cand = {'scope': ('search', [False, False]), 'note': ('validation', [True, True])}
        self.assertFalse(ratchet.compare(suite(base), suite(cand, kernel_text='line one\n'))['keep'])

    def test_more_tokens_for_nothing_is_reverted(self):
        verdict = ratchet.compare(suite(BASE), suite(BASE, kernel_text='line one\n', tokens=2000))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('tokens per solved task' in r for r in verdict['reasons']))

    def test_over_budget_kernel_is_reverted(self):
        huge = 'x' * (ratchet.BUDGET['kernel_bytes'] + 1)
        self.assertFalse(ratchet.compare(suite(BASE), suite(WIN, kernel_text=huge))['keep'])


if __name__ == '__main__':
    unittest.main()