"""The measuring tool: fair arms, honest numbers, and one failed run that never ends the others."""
import json, threading, time, unittest
from base import Home


class Arms(Home):
    def test_hard_lines_stay_when_the_rules_go(self):
        text = '# How\nbe nice\n\n## Hard lines\n- never spend\n\n# The user\n- likes blue\n- Hard lines, theirs: never open x\n'; kept = self.use('proof.arms').hard_lines(text)
        self.assertIn('never spend', kept); self.assertIn('never open x', kept); self.assertNotIn('blue', kept); self.assertNotIn('nice', kept)

    def test_a_part_that_is_out_stays_out_when_a_rule_is_tried(self):
        arms = self.use('proof.arms'); arms.HOME = self.home; (self.vault / 'rules').mkdir(exist_ok=True); (self.vault / 'rules/screens.md').write_text('when: page\n# Old\n'); new = {'rules/screens.md': 'when: page\n# New\n'}
        pages = lambda off: arms.build(self.home / 'arm', off=off, rules='# R\n', skills=[], edit=new, vault=self.vault) / 'home' / self.vault.relative_to(self.home) / 'rules'
        self.assertIn('New', (pages(()) / 'screens.md').read_text()); self.assertFalse((pages(('topics',)) / 'screens.md').exists())

    def test_many_runs_can_ask_for_the_same_day(self):
        arms = self.use('proof.arms'); arms.HOME = self.home; got = []
        jobs = [threading.Thread(target=lambda: got.append(arms.memory('2026-01-01', self.home / 'days', self.vault))) for _ in range(12)]
        for j in jobs: j.start()
        for j in jobs: j.join()
        self.assertEqual(len(got), 12); self.assertTrue((got[0] / 'vault/projects/shop-game.md').is_file())


class Runs(Home):
    def test_one_failed_run_is_only_its_own(self):
        run = self.use('proof.run'); jobs = [self.home / 'cases/a', self.home / 'cases/b']; run.attempt = lambda job, arm, n, *rest: 1 / 0 if job.name == 'a' else {'job': 'b', 'arm': arm, 'n': n, 'pass': True, 'why': ''}
        got = run.play(jobs, ['plain'], 3, 'm', self.home, self.home, workers=2, quiet=True); self.assertEqual(sum('error' in r for r in got), 3); self.assertEqual(sum(bool(r.get('pass')) for r in got), 3)

    def test_a_run_that_was_killed_is_played_again_and_never_a_miss(self):
        run = self.use('proof.run'); job = self.home / 'cases/a'; job.mkdir(parents=True); (job / 'job.json').write_text('{"ask": "hi"}'); run.setup = lambda *a: None; seen = []
        run.agy = lambda *a: (137 if not seen else 0, 1.0, {'reply': 'half', 'tools': 1, 'steps': 1, 'in': 0, 'out': 0, 'cached': 0, 'names': {}}); run.check = lambda *a: seen.append(1) or (True, 'ok')
        play = lambda: run.attempt(job, 'plain', 0, 'm', self.home / 'out', self.home / 'arms'); self.assertIn('killed', play()['error']); self.assertFalse(seen); self.assertFalse(list((self.home / 'out').glob('*/*/*/result.json')))
        seen.append(1); self.assertTrue(play()['pass'])

    def test_the_table_counts_sealed_cases_only_in_total(self):
        import contextlib, io
        run = self.use('proof.run'); base = {'arm': 'plain', 'n': 0, 'seconds': 9, 'in': 10, 'out': 1, 'cached': 0, 'why': ''}
        for i, r in enumerate(({'job': 'open-one', 'pass': True}, {'job': 'secret-one', 'pass': False, 'sealed': True}, {'job': 'open-one', 'error': 'x'})): d = self.home / f'out/plain/{r["job"]}/{i}'; d.mkdir(parents=True); (d / 'result.json').write_text(json.dumps({**base, **r}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out): run.table(self.home / 'out')
        said = out.getvalue(); self.assertIn('open-one', said); self.assertNotIn('secret-one', said); self.assertIn('(sealed)', said); self.assertIn('50%', said); self.assertIn('1 runs did not count', said)

    def test_a_case_whose_check_cannot_run_here_is_left_out_and_said(self):
        import contextlib, io
        from unittest import mock
        run = self.use('proof.run'); root = run.cases.root(); played = []
        for name in ('fine', 'no-good-result', 'broken', 'sealed/hidden-one'): (root / name).mkdir(parents=True); (root / name / 'job.json').write_text('{"ask": "hi"}')
        def known(job, out, tag, judged=True): return (None, 'MISSING') if job.name == 'no-good-result' else (job.name == 'fine', 'lune: no such file')
        run.known, run.room.missing, run.play, run.table = known, lambda: [], lambda jobs, *a: played.extend(j.name for j in jobs), lambda *a: None; out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(run.os, 'nice'): run.main(['--use', 'plain', '--out', str(self.home / 'out')])
        self.assertEqual(sorted(played), ['fine', 'no-good-result']); self.assertIn('broken: lune: no such file', out.getvalue()); self.assertIn('(a sealed case)', out.getvalue()); self.assertNotIn('hidden-one', out.getvalue())

    def test_a_big_pile_of_cases_is_sampled_newest_of_every_kind_first(self):
        run = self.use('proof.run'); jobs = []
        for day, kind in [*((f'2026-12-{d:02}', 'look') for d in range(1, 10)), ('2026-11-01', 'works'), ('2026-10-01', 'misread')]:
            d = self.home / f'cases/{day}-{kind}'; d.mkdir(parents=True); (d / 'job.json').write_text(json.dumps({'kind': kind})); jobs.append(d)
        self.assertEqual([j.name for j in run.pick(jobs, 4)], ['2026-10-01-misread', '2026-11-01-works', '2026-12-08-look', '2026-12-09-look']); self.assertEqual(len(run.pick(jobs, 50)), 11)

    def test_a_judge_who_never_answers_does_not_hold_up_the_chat(self):
        judge = self.use('proof.judge'); judge.room.room = lambda *a, **k: []; judge.room.go = lambda argv, out, err, seconds: (out.write_text('hm'), 1); out = self.home / 'checked'; out.mkdir()
        (out / 'judge.json').write_text(json.dumps([{'ask': 'is it blue', 'want': 'yes', 'images': ['a.png']}])); t = time.monotonic(); self.assertIsNone(judge.settle(out, 6)[0]); self.assertLess(time.monotonic() - t, 9)

    def test_the_third_voice_is_only_asked_when_two_differ(self):
        judge = self.use('proof.judge'); out = self.home / 'checked'; out.mkdir(); asked = []
        (out / 'judge.json').write_text(json.dumps([{'ask': 'same', 'want': 'yes'}, {'ask': 'split', 'want': 'no'}]))
        judge.vote = lambda q, folder, model, *rest: asked.append(q['ask']) or ('yes' if q['ask'] == 'same' or 'carbon' in model else 'no', 'seen'); good, why = judge.settle(out)
        self.assertTrue(good); self.assertEqual((asked.count('same'), asked.count('split')), (2, 3)); self.assertIn('[1/3 yes, want no]', why)

    def test_the_range_narrows_with_more_runs(self):
        sure = self.use('proof.run').sure; wide, close = sure(3, 5), sure(60, 100); self.assertGreater(wide[1] - wide[0], close[1] - close[0]); self.assertTrue(close[0] < .6 < close[1]); self.assertEqual(sure(0, 0), (0, 1))


if __name__ == '__main__': unittest.main()