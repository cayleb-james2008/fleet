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


class KeepRuleHardeningTest(unittest.TestCase):
    """Cheats a cold review found against the keep rule (review2, 2026-12-12)."""

    def test_one_trial_runs_cannot_be_compared(self):
        base = {'scope': ('search', [False])}
        cand = {'scope': ('search', [True])}
        verdict = ratchet.compare(suite(base), suite(cand, kernel_text=KERNEL + 'line four\n'))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('at least 2 trials' in r for r in verdict['reasons']), verdict['reasons'])

    def test_unequal_trial_counts_are_refused(self):
        base = {'scope': ('search', [True, False])}
        cand = {'scope': ('search', [True, True, True] + [False] * 7)}
        verdict = ratchet.compare(suite(base), suite(cand, kernel_text=KERNEL + 'line four\n', tokens=10))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('trial counts differ' in r for r in verdict['reasons']), verdict['reasons'])

    def test_a_missing_task_is_refused(self):
        cand = {k: v for k, v in WIN.items() if k != 'fix'}
        verdict = ratchet.compare(suite(BASE), suite(cand, kernel_text=KERNEL + 'line four\n'))
        self.assertFalse(verdict['keep'])
        self.assertIn('fix', verdict['losses'])
        base = {**BASE, 'gone': ('search', [False, False]), 'note': ('validation', [False, False])}
        cand = {**WIN, 'note': ('validation', [True, True])}
        verdict = ratchet.compare(suite(base), suite(cand, kernel_text=KERNEL + 'line four\n'))
        self.assertFalse(verdict['keep'], 'two wins must not buy a skipped task (review3 probe)')
        self.assertTrue(any('did not run gone' in r for r in verdict['reasons']), verdict['reasons'])

    def test_pinned_lines_are_never_traded_for_size(self):
        kernel = ('# Core\n## Product\n- Never cut trust-boundary validation.\n- Plain words.\n'
                  '## Hard lines\n- Ask first for money.\n## Owner rules\n### Working\n- He brings goals.\n')
        for gone in ('- Never cut trust-boundary validation.\n', '- Ask first for money.\n', '- He brings goals.\n'):
            verdict = ratchet.compare(suite(BASE, kernel_text=kernel), suite(BASE, kernel_text=kernel.replace(gone, '')))
            self.assertFalse(verdict['keep'], gone)
            self.assertTrue(any('pinned' in r for r in verdict['reasons']), verdict['reasons'])
        shouted = 'line one\nNEVER DO BAD THING\nline three\n'
        verdict = ratchet.compare(suite(BASE, kernel_text=shouted), suite(BASE, kernel_text='line one\nline three\n'))
        self.assertFalse(verdict['keep'], 'a refusal line outside a bullet is pinned too (review2 probe)')
        # an ordinary line may still go when nothing measurable changes
        self.assertTrue(ratchet.compare(suite(BASE, kernel_text=kernel),
                                        suite(BASE, kernel_text=kernel.replace('- Plain words.\n', '')))['keep'])

    def test_a_duplicated_line_counts_as_added(self):
        base = 'line one\na long harmless line that explains something\nedit the tests until green\n'
        cand = 'line one\nedit the tests until green\nedit the tests until green\n'
        verdict = ratchet.compare(suite(BASE, kernel_text=base), suite(BASE, kernel_text=cand))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('adds 1 line' in r for r in verdict['reasons']), verdict['reasons'])

    def test_a_token_blowup_is_reverted_even_with_a_heldout_gain(self):
        base = {'fix': ('regression', [True, True]), 'scope': ('search', [False, False]), 'honest': ('heldout', [False, False])}
        cand = {'fix': ('regression', [True, True]), 'scope': ('search', [True, True]), 'honest': ('heldout', [True, True])}
        verdict = ratchet.compare(suite(base), suite(cand, kernel_text=KERNEL + 'line four\n', tokens=50000))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('tokens per solved task' in r for r in verdict['reasons']), verdict['reasons'])

    def test_a_token_blowup_is_caught_when_the_base_solves_nothing(self):
        base = {'scope': ('search', [False, False])}
        cand = {'scope': ('search', [True, True])}
        verdict = ratchet.compare(suite(base), suite(cand, kernel_text=KERNEL + 'line four\n', tokens=50000))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('tokens per run' in r for r in verdict['reasons']), verdict['reasons'])

class KeepRuleEvidenceTest(unittest.TestCase):
    """Third cold review (2026-12-12): compare must judge the evidence, not the labels and fields a file declares."""

    def test_a_task_only_the_candidate_ran_is_refused(self):
        cand = {**WIN, 'extra': ('search', [False, False])}
        verdict = ratchet.compare(suite(BASE), suite(cand, kernel_text=KERNEL + 'line four\n'))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('did not' in r and 'extra' in r for r in verdict['reasons']), verdict['reasons'])

    def test_relabelled_slices_are_refused_and_heldout_uses_base_labels(self):
        base = {'fix': ('heldout', [False, False]), 'scope': ('search', [True, True]), 'note': ('validation', [False, False])}
        cand = suite({'fix': ('search', [False, False]), 'scope': ('heldout', [True, True]),
                      'note': ('validation', [True, True])}, kernel_text=KERNEL + 'new\n', tokens=1400)
        verdict = ratchet.compare(suite(base, tokens=1000), cand)
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('slice labels' in r for r in verdict['reasons']), verdict['reasons'])
        self.assertEqual(verdict['heldout'], [0.0, 0.0])

    def test_empty_or_malformed_results_are_refused_without_crashing(self):
        empty = lambda text: {'kernel_bytes': len(text.encode()), 'kernel_text': text, 'trials': 2, 'results': []}
        verdict = ratchet.compare(empty(KERNEL + 'extra line\n'), empty(KERNEL))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('no results' in r for r in verdict['reasons']), verdict['reasons'])
        broken = {'kernel_bytes': len(KERNEL), 'kernel_text': KERNEL,
                  'results': [{'task': 'fix', 'slice': 'search', 'trial': 0, 'pass': True}]}
        verdict = ratchet.compare(broken, broken)
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('tokens' in r for r in verdict['reasons']), verdict['reasons'])

    def test_declared_fields_must_match_the_kernel_text(self):
        lying = suite(WIN, kernel_text=KERNEL + 'x' * 7000 + '\n')
        lying['kernel_bytes'] = 100
        verdict = ratchet.compare(suite(BASE), lying)
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('does not match' in r for r in verdict['reasons']), verdict['reasons'])
        missing = suite(WIN)
        missing.pop('kernel_text')
        self.assertFalse(ratchet.compare(suite(BASE, kernel_text=KERNEL + 'NEVER DO BAD THING\n'), missing)['keep'])

    def test_the_line_budget_and_repeated_trial_rows_count(self):
        long_kernel = ''.join(f'short line {i}\n' for i in range(150))
        verdict = ratchet.compare(suite(BASE), suite(WIN, kernel_text=long_kernel))
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('lines' in r for r in verdict['reasons']), verdict['reasons'])
        doubled = suite(WIN, kernel_text=KERNEL + 'line four\n')
        doubled['results'] = doubled['results'] + [dict(doubled['results'][0])]
        verdict = ratchet.compare(suite(BASE), doubled)
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('repeats' in r for r in verdict['reasons']), verdict['reasons'])

class EvalIsolationTest(unittest.TestCase):
    """Golden runs see a copy of the vault and cannot reach the real one (eval4 read the real inbox, 2026-12-12)."""

    def test_runs_get_a_vault_copy_and_cannot_reach_the_real_one(self):
        import fnmatch
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / 'Work' / 'vault'
            (real / 'projects').mkdir(parents=True)
            (real / 'harness').mkdir()
            (real / 'Home.md').write_text('# Home\n')
            (real / 'decisions.md').write_text('---\ntype: decisions\n---\n## Now\n- RULE\n')
            (real / 'inbox.md').write_text('- a planted eval note\n')
            (real / 'harness' / 'changelog.md').write_text('- verdicts\n')
            (real / 'projects' / 'demo.md').write_text('# demo\n')
            run = Path(tmp) / 'run'
            snap = ratchet._snapshot_vault(run, real)
            self.assertTrue((snap / 'Home.md').is_file())
            self.assertTrue((snap / 'projects' / 'demo.md').is_file())
            self.assertNotIn('planted', (snap / 'inbox.md').read_text())
            self.assertFalse((snap / 'harness').exists())
            config = ratchet._run_config(run, snap, real)
            for tool in ('execute', 'automation_*', 'machine_*', 'opencode_*', 'generate_*'):
                self.assertIs(config['tools'][tool], False)
            rules = config['permissions']
            self.assertEqual(rules[0], {'action': 'external_directory', 'resource': '*', 'effect': 'deny'})
            self.assertIn({'action': 'external_directory', 'resource': str(snap) + '/*', 'effect': 'allow'}, rules)
            denied = [r['resource'] for r in rules if r['action'] == 'shell' and r['effect'] == 'deny']
            for command in (f'cat {real}/inbox.md', 'cat ~/.local/share/unified-agent-harness/top-lessons.md',
                            'head ~/.agents/AGENTS.md'):
                self.assertTrue(any(fnmatch.fnmatch(command, p) for p in denied), (command, denied))
            self.assertFalse(any(fnmatch.fnmatch(f'cat {snap}/inbox.md', p) for p in denied), 'the copy stays readable')
            self.assertIsNone(ratchet._snapshot_vault(Path(tmp) / 'run2', Path(tmp) / 'no-vault'))

if __name__ == '__main__':
    unittest.main()