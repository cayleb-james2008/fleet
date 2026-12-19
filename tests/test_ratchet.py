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
            'eval_manifest_sha256': 'test-manifest-sha256',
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
        huge = 'x' * (ratchet.BUDGET['core_bytes'] + 1)
        self.assertFalse(ratchet.compare(suite(BASE), suite(WIN, kernel_text=huge))['keep'])

    def test_owner_rules_growth_within_core_budget_is_kept(self):
        built = (
            '<!-- Built by fleet setup from CORE.md and ~/Work/vault/rules/owner.md; edit those, not this file. -->\n\n'
            '# Core rules\n- Keep it tight.\n\n'
            '## Owner rules\n' + ('- Owner rule line.\n' * 30) + ('x' * 5000) + '\n'
        )
        verdict = ratchet.compare(suite(BASE), suite(WIN, kernel_text=built))
        self.assertTrue(verdict['keep'], verdict['reasons'])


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


class RatchetV4UpgradesTest(unittest.TestCase):
    def test_snapshot_vault_rewrites_skills_json_fleet_root_when_overridden(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / 'vault'
            (real / 'methods').mkdir(parents=True)
            (real / 'Home.md').write_text('# Home\n', encoding='utf-8')
            (real / 'inbox.md').write_text('- private\n', encoding='utf-8')
            (real / 'skills.json').write_text(
                json.dumps({'roots': {'fleet': '~/old/skills', 'shared': '~/.agents/skills'}, 'categories': []}),
                encoding='utf-8',
            )
            run = Path(tmp) / 'run'
            override = run / 'skills'
            snap = ratchet._snapshot_vault(run, real, skills_override=override)
            self.assertFalse((snap / 'methods').exists())
            catalog = json.loads((snap / 'skills.json').read_text(encoding='utf-8'))
            self.assertEqual(catalog['roots']['fleet'], str(override))
            self.assertEqual(catalog['roots']['shared'], '~/.agents/skills')

    def test_parse_extracts_cache_read_and_cache_write(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            events = Path(tmp) / 'events.jsonl'
            lines = [
                json.dumps({'type': 'step_finish', 'part': {'tokens': {'input': 100, 'output': 20, 'cache': {'read': 80, 'write': 15}}, 'cost': 0.01}}),
                json.dumps({'type': 'step_finish', 'part': {'tokens': {'input': 50, 'output': 10}, 'cost': 0.005}}),
                json.dumps({'type': 'text', 'part': {'text': 'final reply'}}),
            ]
            events.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            stats = ratchet._parse(events)
            self.assertEqual(stats['tokens'], 180)
            self.assertEqual(stats['cache_read'], 80)
            self.assertEqual(stats['cache_write'], 15)
            self.assertEqual(stats['reply'], 'final reply')

    def test_run_task_mounts_skills_dir_and_passes_env_and_cache_read(self):
        import json
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            task = base / 'task'
            (task / 'fixture').mkdir(parents=True)
            (task / 'fixture' / 'a.txt').write_text('hi\n', encoding='utf-8')
            (task / 'task.json').write_text(json.dumps({'prompt': 'do it', 'slice': 'search', 'timeout': 30}), encoding='utf-8')
            (task / 'check.py').write_text('import sys; print("ok"); sys.exit(0)\n', encoding='utf-8')
            kernel = base / 'kernel.md'
            kernel.write_text('# K\n', encoding='utf-8')
            cand_skills = base / 'cand_skills'
            (cand_skills / 'demo').mkdir(parents=True)
            (cand_skills / 'demo' / 'SKILL.md').write_text('---\nname: demo\ndescription: x\n---\nBody\n', encoding='utf-8')
            real_vault = base / 'real_vault'
            real_vault.mkdir()
            (real_vault / 'Home.md').write_text('# Home\n', encoding='utf-8')
            (real_vault / 'skills.json').write_text(json.dumps({'roots': {'fleet': '~/orig'}, 'categories': []}), encoding='utf-8')
            out = base / 'out'
            seen_env = {}

            def fake_subproc_run(cmd, **kwargs):
                if cmd and cmd[0] == 'opencode':
                    seen_env.update(kwargs.get('env') or {})
                    sink = kwargs.get('stdout')
                    sink.write(json.dumps({'type': 'step_finish', 'part': {'tokens': {'input': 10, 'output': 5, 'cache': {'read': 42, 'write': 7}}}}) + '\n')
                    sink.write(json.dumps({'type': 'text', 'part': {'text': 'done'}}) + '\n')
                    return mock.Mock(returncode=0)
                if len(cmd) > 1 and cmd[1] == '-I':
                    return mock.Mock(returncode=0, stdout='pass\n', stderr='')
                return mock.Mock(returncode=0, stdout='', stderr='')

            with mock.patch.object(ratchet, 'vault_root', lambda: real_vault), \
                    mock.patch.object(ratchet.subprocess, 'run', side_effect=fake_subproc_run):
                res = ratchet.run_task(task, kernel, 'vault', out, 0, 'fake-model', None, skills_dir=cand_skills)

            run_dir = out / 'task-0'
            self.assertEqual(seen_env.get('FLEET_SKILLS_DIR'), str(run_dir / 'skills'))
            self.assertTrue((run_dir / 'skills' / 'demo' / 'SKILL.md').is_file())
            self.assertTrue((run_dir / 'cfg' / 'opencode' / 'skills' / 'demo' / 'SKILL.md').is_file())
            snap_cat = json.loads((run_dir / 'vault' / 'skills.json').read_text(encoding='utf-8'))
            self.assertEqual(snap_cat['roots']['fleet'], str(run_dir / 'skills'))
            self.assertEqual(res['cache_read'], 42)
            self.assertEqual(res['cache_write'], 7)
            self.assertTrue(res['pass'])

            with self.assertRaises(ValueError):
                ratchet.run_suite(kernel, 'vault', base / 'out2', skills_dir=base / 'missing-skills')

    def test_transcript_falls_back_to_dump_json_when_captions_fail(self):
        import json
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'transcripts'
            meta = {
                'id': 'vid12345678',
                'title': 'Agent Harnesses Deep Dive',
                'channel': 'AI Engineer',
                'duration': 905,
                'chapters': [
                    {'start_time': 0, 'end_time': 65, 'title': 'Intro'},
                    {'start_time': 65, 'end_time': 300, 'title': 'Tool Forge'},
                ],
                'description': 'Talk description ' + ('x' * 3500),
            }

            def fake_run(cmd, **kwargs):
                if '--dump-json' in cmd:
                    return mock.Mock(returncode=0, stdout=json.dumps(meta), stderr='')
                return mock.Mock(returncode=1, stdout='', stderr='HTTP Error 429')

            with mock.patch.object(ratchet.shutil, 'which', lambda name: '/usr/bin/yt-dlp'), \
                    mock.patch.object(ratchet.subprocess, 'run', side_effect=fake_run):
                text = ratchet._transcript('vid12345678', folder)

            self.assertTrue(text.startswith('[metadata-fallback: captions unavailable]'))
            self.assertIn('Agent Harnesses Deep Dive', text)
            self.assertIn('AI Engineer', text)
            self.assertIn('[0:00..1:05] Intro', text)
            self.assertIn('[1:05..5:00] Tool Forge', text)
            self.assertTrue((folder / 'vid12345678.meta.json').is_file())
            self.assertEqual((folder / 'vid12345678.txt').read_text(encoding='utf-8'), text)
            self.assertLess(len(text), 3500)

            # Complete failure / invalid JSON returns empty string cleanly
            def bad_run(cmd, **kwargs):
                if '--dump-json' in cmd:
                    return mock.Mock(returncode=0, stdout='not-json', stderr='')
                return mock.Mock(returncode=1, stdout='', stderr='429')

            with mock.patch.object(ratchet.shutil, 'which', lambda name: '/usr/bin/yt-dlp'), \
                    mock.patch.object(ratchet.subprocess, 'run', side_effect=bad_run):
                self.assertEqual(ratchet._transcript('badvid00001', folder), '')


class RatchetV5HardeningTest(unittest.TestCase):
    def test_eval_manifest_deterministic_and_tamper_sensitive(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            gdir = Path(tmp) / 'golden'
            t1 = gdir / 'alpha'
            (t1 / 'fixture').mkdir(parents=True)
            (t1 / 'task.json').write_text(json.dumps({'prompt': 'p', 'slice': 'search'}), encoding='utf-8')
            (t1 / 'check.py').write_text('print("pass")\n', encoding='utf-8')
            (t1 / 'fixture' / 'app.py').write_text('x = 1\n', encoding='utf-8')

            m1 = ratchet.eval_manifest(gdir)
            m2 = ratchet.eval_manifest(gdir)
            self.assertEqual(m1['sha256'], m2['sha256'])
            self.assertIn('alpha/task.json', m1['files'])
            self.assertIn('alpha/check.py', m1['files'])
            self.assertIn('alpha/fixture/app.py', m1['files'])

            (t1 / 'fixture' / 'app.py').write_text('x = 2\n', encoding='utf-8')
            m3 = ratchet.eval_manifest(gdir)
            self.assertNotEqual(m1['sha256'], m3['sha256'])

    def test_compare_rejects_eval_manifest_mismatch(self):
        base = suite(BASE)
        cand = suite(WIN, kernel_text=KERNEL + 'line four\n')
        base['eval_manifest_sha256'] = 'aaa111'
        cand['eval_manifest_sha256'] = 'bbb222'
        verdict = ratchet.compare(base, cand)
        self.assertFalse(verdict['keep'])
        self.assertTrue(any('eval_manifest_sha256' in r for r in verdict['reasons']), verdict['reasons'])

        cand['eval_manifest_sha256'] = 'aaa111'
        self.assertTrue(ratchet.compare(base, cand)['keep'])

        only_one = suite(WIN, kernel_text=KERNEL + 'line four\n')
        only_one['eval_manifest_sha256'] = 'aaa111'
        self.assertFalse(ratchet.compare(suite(BASE), only_one)['keep'])

    def test_compare_rejects_missing_eval_manifest_sha256(self):
        # run_suite always emits the SHA on both sides; a keep needs it on both, equal.
        for mutate in ('pop_base', 'pop_cand', 'pop_both', 'blank_cand', 'nonstring_cand'):
            base = suite(BASE)
            cand = suite(WIN, kernel_text=KERNEL + 'line four\n')
            if mutate in ('pop_base', 'pop_both'):
                base.pop('eval_manifest_sha256')
            if mutate in ('pop_cand', 'pop_both'):
                cand.pop('eval_manifest_sha256')
            if mutate == 'blank_cand':
                cand['eval_manifest_sha256'] = ''
            if mutate == 'nonstring_cand':
                cand['eval_manifest_sha256'] = 123
            verdict = ratchet.compare(base, cand)
            self.assertFalse(verdict['keep'], mutate)
            self.assertTrue(any('eval_manifest_sha256' in r for r in verdict['reasons']), (mutate, verdict['reasons']))

    def test_forged_core_bytes_is_recomputed_from_kernel_text(self):
        huge = 'x' * (ratchet.BUDGET['core_bytes'] + 500) + '\n'
        cand = suite(WIN, kernel_text=huge)
        cand['core_bytes'] = 10
        verdict = ratchet.compare(suite(BASE), cand)
        self.assertFalse(verdict['keep'])
        self.assertTrue(any(f"core {len(huge.encode())} bytes >" in r for r in verdict['reasons']), verdict['reasons'])

    def test_non_numeric_pass_tokens_and_trial_are_refused(self):
        cases = [('pass', 'yes'), ('pass', 1), ('pass', None), ('tokens', 'lots'), ('tokens', -1),
                 ('tokens', True), ('tokens', 1.5), ('trial', '0'), ('trial', -1)]
        for field, bad_value in cases:
            cand = suite(WIN, kernel_text=KERNEL + 'line four\n')
            cand['results'][0][field] = bad_value
            verdict = ratchet.compare(suite(BASE), cand)
            self.assertFalse(verdict['keep'], (field, bad_value))
            self.assertTrue(any(field in r for r in verdict['reasons']), (field, bad_value, verdict['reasons']))

    def test_holdout_dir_and_env_run_as_heldout_slice(self):
        import json
        import os
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            holdout = base / 'holdout'
            task = holdout / 'ext-holdout'
            (task / 'fixture').mkdir(parents=True)
            (task / 'fixture' / 'a.txt').write_text('hi\n', encoding='utf-8')
            (task / 'task.json').write_text(json.dumps({'prompt': 'p', 'slice': 'search', 'timeout': 30}), encoding='utf-8')
            (task / 'check.py').write_text('import sys; print("pass"); sys.exit(0)\n', encoding='utf-8')
            kernel = base / 'kernel.md'
            kernel.write_text('# K\n', encoding='utf-8')

            with mock.patch.dict(os.environ, {'FLEET_HOLDOUT_EVALS': str(holdout)}):
                found = ratchet.tasks(names={'ext-holdout'})
                self.assertEqual([p.name for p in found], ['ext-holdout'])

            def fake_subproc_run(cmd, **kwargs):
                if cmd and cmd[0] == 'opencode':
                    sink = kwargs.get('stdout')
                    sink.write(json.dumps({'type': 'step_finish', 'part': {'tokens': {'input': 10, 'output': 5}}}) + '\n')
                    sink.write(json.dumps({'type': 'text', 'part': {'text': 'done'}}) + '\n')
                    return mock.Mock(returncode=0)
                if len(cmd) > 1 and cmd[1] == '-I':
                    return mock.Mock(returncode=0, stdout='pass\n', stderr='')
                return mock.Mock(returncode=0, stdout='', stderr='')

            with mock.patch.object(ratchet, 'vault_root', lambda: base / 'missing-vault'), \
                    mock.patch.object(ratchet.subprocess, 'run', side_effect=fake_subproc_run):
                summary = ratchet.run_suite(
                    kernel, 'vault', base / 'out', trials=1, names={'ext-holdout'}, holdout_dir=holdout
                )
            self.assertEqual(len(summary['results']), 1)
            self.assertEqual(summary['results'][0]['slice'], 'heldout')
            self.assertTrue(summary['eval_manifest_sha256'])

    def test_measure_includes_core_and_owner_bytes_without_raising_budget(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from unittest import mock
        expected_budget = {'core_bytes': 3500, 'kernel_lines': 100, 'injected_bytes': 6000, 'always_on_core_bytes': 9500}
        self.assertEqual(ratchet.BUDGET, expected_budget)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vault = root / 'vault'
            (vault / 'rules').mkdir(parents=True)
            (vault / 'Home.md').write_text('# Home\n', encoding='utf-8')
            (vault / 'rules' / 'owner.md').write_text('# Owner\n' + ('- Rule.\n' * 900), encoding='utf-8')
            kernel = root / 'AGENTS.md'
            kernel.write_text('# Kernel\n', encoding='utf-8')
            with mock.patch.object(ratchet, 'vault_root', lambda: vault):
                rep = ratchet.measure(kernel=kernel, cwds=[root])
                self.assertGreater(rep['core_bytes'], 0)
                self.assertGreater(rep['owner_bytes'], 6500)
                self.assertEqual(rep['always_on_core_bytes'], rep['core_bytes'] + max(list(rep['injected_bytes'].values()) + list(rep['opencode_injected_bytes'].values())))
                self.assertEqual(rep['over'], [])
                buf = io.StringIO()
                with redirect_stdout(buf):
                    ratchet.main(['measure', '--kernel', str(kernel)])
                self.assertIn('core ', buf.getvalue())
                self.assertIn('owner ', buf.getvalue())
                self.assertIn('within budget', buf.getvalue())

    def test_measure_missing_required_files_are_findings_not_within_budget(self):
        import io
        import os
        import tempfile
        from contextlib import redirect_stdout
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vault = root / 'vault'
            (vault / 'rules').mkdir(parents=True)
            (vault / 'Home.md').write_text('# Home\n', encoding='utf-8')
            (vault / 'rules' / 'owner.md').write_text('# Owner\n', encoding='utf-8')
            missing_kernel = root / 'missing-kernel.md'
            with mock.patch.object(ratchet, 'vault_root', lambda: vault):
                rep = ratchet.measure(kernel=missing_kernel, cwds=[root])
                self.assertTrue(any(m.startswith('kernel:') for m in rep['missing']), rep)
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = ratchet.main(['measure', '--kernel', str(missing_kernel)])
                self.assertEqual(code, 1)
                self.assertIn('missing/unreadable', buf.getvalue())
                self.assertNotIn('within budget', buf.getvalue())
            kernel = root / 'kernel.md'
            kernel.write_text('# Kernel\n', encoding='utf-8')
            with mock.patch.object(ratchet, 'vault_root', lambda: root / 'missing-vault'), \
                    mock.patch.dict(os.environ, {'XDG_CONFIG_HOME': str(root / 'cfg')}):
                rep = ratchet.measure(kernel=kernel, cwds=[root])
                self.assertTrue(any(m.startswith('owner:') for m in rep['missing']), rep)

    def test_default_model_empty_and_omits_m_flag(self):
        import json
        import os
        import tempfile
        from unittest import mock
        if 'RATCHET_MODEL' not in os.environ:
            self.assertEqual(ratchet.MODEL, '')

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            task = base / 'task-one'
            (task / 'fixture').mkdir(parents=True)
            (task / 'fixture' / 'a.txt').write_text('hi\n', encoding='utf-8')
            (task / 'task.json').write_text(json.dumps({'prompt': 'say ok', 'slice': 'search'}), encoding='utf-8')
            (task / 'check.py').write_text('import sys; sys.exit(0)\n', encoding='utf-8')
            kernel = base / 'kernel.md'
            kernel.write_text('# K\n', encoding='utf-8')

            cmds = []

            def fake_subproc_run(cmd, **kwargs):
                cmds.append(cmd)
                if cmd and cmd[0] == 'opencode':
                    sink = kwargs.get('stdout')
                    sink.write(json.dumps({'type': 'text', 'part': {'text': 'done'}}) + '\n')
                    return mock.Mock(returncode=0)
                return mock.Mock(returncode=0, stdout='', stderr='')

            with mock.patch.object(ratchet, 'vault_root', lambda: base / 'missing-vault'), \
                 mock.patch.object(ratchet.subprocess, 'run', side_effect=fake_subproc_run):
                summary = ratchet.run_suite(kernel, 'vault', base / 'out', trials=1, model='', names=None, holdout_dir=None)
                self.assertFalse(any(cmd[0] == 'opencode' and '-m' in cmd for cmd in cmds))
                self.assertEqual(summary['model'], 'session-default')

                cmds.clear()
                summary_over = ratchet.run_suite(kernel, 'vault', base / 'out2', trials=1, model='vendor/custom', names=None, holdout_dir=None)
                oc_cmds = [c for c in cmds if c and c[0] == 'opencode']
                self.assertTrue(oc_cmds and all('-m' in c and c[c.index('-m') + 1] == 'vendor/custom' for c in oc_cmds))
                self.assertEqual(summary_over['model'], 'vendor/custom')


if __name__ == '__main__':
    unittest.main()