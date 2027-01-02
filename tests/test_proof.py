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

    def test_no_words_arm_disables_word_recording_and_restoration(self):
        import subprocess, sys
        arms = self.use('proof.arms'); arms.HOME = self.home
        full = arms.build(self.home / 'arm-full', off=(), rules='# R\n', skills=[], vault=self.vault)
        nw = arms.build(self.home / 'arm-nw', off=('words',), rules='# R\n', skills=[], vault=self.vault)
        self.assertFalse((full / 'config/plugins/fleet/.no-words').exists())
        self.assertTrue((nw / 'config/plugins/fleet/.no-words').is_file())
        self.assertIn('--no-words', (nw / 'config/plugins/fleet/hooks.json').read_text())
        # Running the built no-words hook skips words.keep and returns empty on cut, while still injecting topic/project notes
        nw_hook = nw / 'config/plugins/fleet/fleet/hooks.py'
        r1 = subprocess.run([sys.executable, '-I', str(nw_hook), 'prompt', '--format', 'claude', '--no-words'], input=json.dumps({'session_id': 'nw', 'prompt': 'the egg game page', 'cwd': str(self.home)}), capture_output=True, text=True, timeout=20)
        self.assertEqual(r1.returncode, 0); self.assertIn('shop-game.md', json.loads(r1.stdout)['hookSpecificOutput']['additionalContext'])
        self.assertFalse((self.state / 'words/nw.jsonl').exists())
        self.use('words').add('nw-cut', {'t': 1000, 'text': 'fix the egg game', 'cwd': str(self.home)})
        r2 = subprocess.run([sys.executable, '-I', str(nw_hook), 'cut', '--format', 'claude', '--no-words'], input=json.dumps({'session_id': 'nw-cut'}), capture_output=True, text=True, timeout=20)
        self.assertEqual((r2.returncode, json.loads(r2.stdout)), (0, {}))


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
        for name in ('fine', 'no-good-result', 'broken', 'sealed/hidden-one'):
            (root / name).mkdir(parents=True); (root / name / 'job.json').write_text('{"ask": "hi"}'); (root / name / 'check.py').write_text('assert True\n')
        def known(job, out, tag, judged=True): return (None, 'MISSING') if job.name == 'no-good-result' else (job.name == 'fine', 'lune: no such file')
        run.known, run.room.missing, run.play, run.table = known, lambda: [], lambda jobs, *a: played.extend(j.name for j in jobs), lambda *a: None; out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(run.os, 'nice'): run.main(['--use', 'plain', '--out', str(self.home / 'out')])
        self.assertEqual(sorted(played), ['fine', 'no-good-result']); self.assertIn('broken: lune: no such file', out.getvalue()); self.assertIn('(a sealed case)', out.getvalue()); self.assertNotIn('hidden-one', out.getvalue())

    def test_a_big_pile_of_cases_is_sampled_newest_of_every_kind_first(self):
        run = self.use('proof.run'); jobs = []
        for day, kind in [*((f'2026-12-{d:02}', 'look') for d in range(1, 10)), ('2026-11-01', 'works'), ('2026-10-01', 'misread')]:
            d = self.home / f'cases/{day}-{kind}'; d.mkdir(parents=True); (d / 'job.json').write_text(json.dumps({'kind': kind})); jobs.append(d)
        self.assertEqual([j.name for j in run.pick(jobs, 4)], ['2026-10-01-misread', '2026-11-01-works', '2026-12-08-look', '2026-12-09-look']); self.assertEqual(len(run.pick(jobs, 50)), 11)

    def test_unchecked_placeholder_cases_are_not_picked(self):
        run = self.use('proof.run'); root = run.cases.root()
        for name, spec, chk in (
            ('ready-old', {'ask': 'hi', 'kind': 'works'}, 'assert True\n'),
            ('ready-new', {'ask': 'hi', 'kind': 'works', 'checked': True}, 'assert True\n'),
            ('draft-flag', {'ask': 'hi', 'kind': 'works', 'checked': False}, 'assert True\n'),
            ('draft-stub', {'ask': 'hi', 'kind': 'works'}, "fail('this check is not written yet')\n"),
            ('corrupt-spec', ['not', 'a', 'dict'], 'assert True\n'),
            ('empty-dict', {}, 'assert True\n'),
            ('blank-ask', {'ask': '   ', 'kind': 'works'}, 'assert True\n'),
            ('bad-kind', {'ask': 'hi', 'kind': ['look']}, 'assert True\n'),
            ('bad-checked-zero', {'ask': 'hi', 'checked': 0}, 'assert True\n'),
            ('bad-checked-one', {'ask': 'hi', 'checked': 1}, 'assert True\n'),
            ('bad-checked-null', {'ask': 'hi', 'checked': None}, 'assert True\n'),
            ('bad-checked-str', {'ask': 'hi', 'checked': 'yes'}, 'assert True\n'),
            ('zero-check', {'ask': 'hi', 'kind': 'works'}, '   \n'),
        ):
            d = root / name; d.mkdir(parents=True); (d / 'job.json').write_text(json.dumps(spec)); (d / 'check.py').write_text(chk)
        (root / 'missing-check').mkdir(parents=True); (root / 'missing-check/job.json').write_text('{"ask": "hi", "kind": "works"}')
        (root / 'nonutf8-check').mkdir(parents=True); (root / 'nonutf8-check/job.json').write_text('{"ask": "hi"}'); (root / 'nonutf8-check/check.py').write_bytes(b'\xff\xfe')
        # Nested job.json inside a case's home/ or .start/ snapshot is never picked as a separate case
        nested = root / 'ready-new/home/subproj'; nested.mkdir(parents=True); (nested / 'job.json').write_text('{"ask": "nested"}'); (nested / 'check.py').write_text('assert True\n')
        for name, raw in (('corrupt-json', b'{bad json'), ('empty-json', b''), ('non-utf8-json', b'\xff\xfe')):
            d = root / name; d.mkdir(parents=True); (d / 'job.json').write_bytes(raw); (d / 'check.py').write_text('assert True\n')
        self.assertEqual([j.name for j in run.find()], ['ready-new', 'ready-old'])
        # pick() survives corrupt and unhashable-kind job.json without crashing
        self.assertEqual(len(run.pick([root / 'bad-kind', root / 'corrupt-json', root / 'ready-new'], 10)), 3)
        # Explicit --only still finds a named draft if the user asks for it directly
        self.assertEqual([j.name for j in run.find('draft-stub')], ['draft-stub'])

    def test_sealed_later_case_and_rule_proof_safety(self):
        from unittest import mock
        run = self.use('proof.run'); rule = self.use('proof.rule'); root = run.cases.root()
        sc = root / 'sealed/later-one'; sc.mkdir(parents=True)
        (sc / 'job.json').write_text(json.dumps({'ask': 'hi', 'checked': 'later'}))
        (sc / 'check.py').write_text('assert True\n')
        checked_names = []; real_fit, real_table = run.fit, run.table
        run.cases.check = lambda name, wait=None: checked_names.append(name) or 0
        run.room.missing, run.fit, run.play, run.table = lambda: [], lambda jobs, *a: jobs, lambda *a: [], lambda *a: None
        with mock.patch.object(run.os, 'nice'): run.main(['--use', 'plain', '--out', str(self.home / 'out')])
        self.assertEqual(checked_names, ['sealed/later-one'])
        # fleet prove rule rejects missing file, rejects unchecked draft, and survives errored regression run
        self.assertEqual(rule.main(['--case', 'x', str(self.home / 'missing.md')]), 1)
        draft = root / 'my-draft'; draft.mkdir(parents=True)
        (draft / 'job.json').write_text(json.dumps({'ask': 'hi', 'checked': False}))
        (draft / 'check.py').write_text("fail('this check is not written yet')\n")
        self.assertFalse(rule.better({'rules/screens.md': 'new'}, 'my-draft', runs=1))
        ok_case = root / 'ok-one'; ok_case.mkdir(parents=True); (ok_case / 'job.json').write_text('{"ask": "hi", "checked": true}'); (ok_case / 'check.py').write_text('assert True\n')
        other = root / 'other-one'; other.mkdir(parents=True); (other / 'job.json').write_text('{"ask": "hi", "checked": true}'); (other / 'check.py').write_text('assert True\n')
        calls = [0]
        def fake_play(jobs, arms_list, *a):
            calls[0] += 1
            if calls[0] == 1: return [{'job': 'ok-one', 'arm': 'now', 'pass': False}, {'job': 'ok-one', 'arm': 'new', 'pass': True}]
            if calls[0] == 2: return [{'job': 'other-one', 'arm': 'new', 'pass': False}]
            return [{'job': 'other-one', 'arm': 'now', 'error': 'timeout'}, {'job': 'other-one', 'arm': 'now', 'pass': False}, {'job': 'other-one', 'arm': 'new', 'pass': True}]
        rule.arms.build = lambda *a, **k: None; run.play = fake_play; run.room.clear = lambda *a: None
        self.assertTrue(rule.better({'rules/screens.md': 'new'}, 'ok-one', runs=1))
        # All-errored runs never approve an unverified/breaking rule (Scenarios A/B/C)
        run.play = lambda jobs, arms_list, *a: [{'job': j.name, 'arm': x, 'error': 'timeout'} if x == 'now' else {'job': j.name, 'arm': x, 'pass': True} for j in jobs for x in arms_list]
        self.assertFalse(rule.better({'rules/screens.md': 'new'}, 'ok-one', runs=1))
        seq = [0]
        def err_others(jobs, arms_list, *a):
            seq[0] += 1
            if seq[0] == 1: return [{'job': 'ok-one', 'arm': 'now', 'pass': False}, {'job': 'ok-one', 'arm': 'new', 'pass': True}]
            return [{'job': 'other-one', 'arm': 'new', 'error': 'timeout'}]
        run.play = err_others
        self.assertFalse(rule.better({'rules/screens.md': 'new'}, 'ok-one', runs=1))
        # Unsettled checked: "later" case is settled via cases.check before rule.better runs
        later_t = root / 'later-target'; later_t.mkdir(parents=True)
        (later_t / 'job.json').write_text(json.dumps({'ask': 'hi', 'checked': 'later'})); (later_t / 'check.py').write_text('assert True\n')
        settled = []
        run.cases.check = lambda name, wait=None: settled.append(name) or 1
        self.assertFalse(rule.better({'rules/screens.md': 'new'}, 'later-target', runs=1))
        self.assertEqual(settled, ['later-target'])
        # Deleted repo skips only that case in fit() (RuntimeError, not SystemExit), and empty fit() exits 2
        gone = root / 'gone-repo'; gone.mkdir(parents=True)
        (gone / 'job.json').write_text(json.dumps({'ask': 'hi', 'repos': [{'path': str(self.home / 'deleted-repo'), 'start': 'deadbeef', 'good': 'deadbeef'}]}))
        (gone / 'check.py').write_text('assert True\n')
        kept = real_fit([gone], self.home / 'fit-out', workers=1)
        self.assertEqual(kept, [])
        # rule.better runs fit() on others so a deleted-repo sibling is skipped instead of rejecting good rules
        run.fit = real_fit
        calls2 = [0]
        def skip_gone_play(jobs, arms_list, *a):
            calls2[0] += 1
            if calls2[0] == 1: return [{'job': 'ok-one', 'arm': 'now', 'pass': False}, {'job': 'ok-one', 'arm': 'new', 'pass': True}]
            self.assertNotIn('gone-repo', [j.name for j in jobs])
            return [{'job': j.name, 'arm': 'new', 'pass': True} for j in jobs]
        run.play = skip_gone_play
        self.assertTrue(rule.better({'rules/screens.md': 'new'}, 'ok-one', runs=1))
        # fleet prove table with missing DIR exits 2 cleanly (no IndexError)
        self.assertEqual(run.main(['table']), 2)
        # table() tolerates non-dict result.json and missing kind under --by kind
        import contextlib, io
        tdir = self.home / 'tbl'; (tdir / 'plain/a/0').mkdir(parents=True); (tdir / 'plain/b/0').mkdir(parents=True)
        (tdir / 'plain/a/0/result.json').write_text('[1, 2, 3]')
        (tdir / 'plain/b/0/result.json').write_text(json.dumps({'job': 'b', 'arm': 'plain', 'pass': True, 'seconds': 5, 'in': 10, 'out': 1, 'cached': 0}))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): real_table(tdir, by='kind')
        self.assertIn('(unknown)', buf.getvalue())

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