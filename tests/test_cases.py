"""A correction becomes a test; what was learned is filed; nothing is lost on the way."""
import contextlib, io, json, shutil, time, unittest
from base import Home

PRIVATE = '.' + 'env'


def quiet(f, *a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): code = f(*a)
    return code, out.getvalue()


class Case(Home):
    def chat(self):
        """They ask, the agent does something else, they come back."""
        d = self.repo(); words = self.use('words'); (d / 'draft.txt').write_text('mine'); (d / PRIVATE).write_text('A=1')
        words.add('s', {'t': 1000, 'text': 'make the title of the egg game page two', 'cwd': str(d)}); words.later('s', 1000, [str(d)])
        (d / 'page.html').write_text('<h1>three</h1>')
        words.add('s', {'t': 2000, 'text': 'bro it says three', 'cwd': str(d)}); words.later('s', 2000, [str(d)]); return d

    def test_a_snapshot_changes_nothing_in_the_repo(self):
        d = self.chat(); before = self.git(d, 'status', '--porcelain'), (d / '.git/index').read_bytes(); top = self.git(d, 'rev-parse', 'HEAD')
        commit = self.use('words').snapshot(d)
        self.assertEqual(before, (self.git(d, 'status', '--porcelain'), (d / '.git/index').read_bytes())); self.assertEqual(top, self.git(d, 'rev-parse', 'HEAD'))
        self.assertEqual(self.git(d, 'show', f'{commit}:draft.txt'), 'mine'); self.assertNotIn(PRIVATE, self.git(d, 'ls-tree', '--name-only', commit))

    def test_a_snapshot_holds_the_whole_project_however_big(self):
        d = self.repo('big'); git = lambda *a: self.git(d, *a); snapshot = self.use('words').snapshot; (d / 'src').mkdir()
        for i in range(700): (d / f'src/f{i:04}.txt').write_text(f'{i}\n')
        git('add', '.'); git('commit', '-qm', 'big')
        self.assertEqual(snapshot(d), git('rev-parse', 'HEAD'), 'nothing was changed: it is the last commit itself')
        (d / 'src/f0699.txt').write_text('changed\n'); (d / 'new.txt').write_text('new\n'); (d / 'src/f0001.txt').unlink(); seen = git('ls-tree', '-r', '--name-only', snapshot(d)).split()
        self.assertEqual((len(seen), 'new.txt' in seen, 'src/f0001.txt' in seen), (701, True, False))
        (d / PRIVATE).write_text('A=1'); (d / 'tokens.css').write_text('a{}'); git('add', '-f', PRIVATE, 'tokens.css'); git('commit', '-qm', 'oops'); seen = git('ls-tree', '--name-only', snapshot(d)).split()
        self.assertEqual((PRIVATE in seen, 'tokens.css' in seen), (False, True))

    def test_it_replays_from_where_they_asked(self):
        self.chat(); case = self.use('case'); quiet(case.main, ['says', 'three']); job = next(case.root().iterdir()); spec = json.loads((job / 'job.json').read_text())
        self.assertEqual((spec['ask'], spec['complaint']), ('make the title of the egg game page two', 'bro it says three'))
        page = lambda tag: (case.lay(job, tag) / 'code/shop-game/page.html').read_text()
        self.assertEqual((page('start'), page('bad')), ('<h1>one</h1>', '<h1>three</h1>')); self.assertIn('NO CHECK YET', quiet(case.main, [])[1])

    def test_words_that_also_fit_the_first_request_find_where_they_came_back(self):
        d = self.chat(); words = self.use('words'); words.add('p', {'t': 3000, 'text': 'the price is cut off on the shop page', 'cwd': str(d)}); words.add('p', {'t': 4000, 'text': "it's broken, the price is still cut off", 'cwd': str(d)})
        case = self.use('case'); quiet(case.main, ['price', 'is', 'cut', 'off']); spec = json.loads((next(case.root().iterdir()) / 'job.json').read_text())
        self.assertEqual((spec['ask'], spec['complaint']), ('the price is cut off on the shop page', "it's broken, the price is still cut off"))

    def test_a_follow_up_that_names_nothing_still_keeps_what_they_got(self):
        """'no, the other one' says no project: the agent's own steps do, and the reply is kept too."""
        d = self.repo(); chat = self.home / 'chat.jsonl'; page = d / 'page.html'
        turn = lambda *rows: chat.write_text((chat.read_text() if chat.exists() else '') + ''.join(json.dumps(r) + '\n' for r in rows))
        ask = lambda text: self.hook('prompt', 'claude', {'session_id': 'c', 'prompt': text, 'cwd': str(self.home), 'transcript_path': str(chat)})
        wait = lambda n: [time.sleep(.05) for _ in range(200) if len([r for r in self.use('words').load(self.state / 'words/c.jsonl') if r['at']]) < n]
        ask('make the title bigger please'); time.sleep(1.1)  # no project is named, and nothing was done yet
        page.write_text('<h1>huge</h1>'); self.git(d, 'commit', '-qam', 'bigger')
        turn({'type': 'user', 'message': {'content': 'make the title bigger please'}}, {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Bash', 'input': {'command': f'cd {d} && sed -i s/one/huge/ page.html'}}]}},
             {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'The title is huge now.'}]}})
        ask('no bro, the other one'); wait(1); page.write_text('<h1>two</h1>')  # fixed before anybody saves the case
        case = self.use('case'); said = quiet(case.main, ['no bro'])[1]; job = next(case.root().iterdir()); page_at = lambda tag: (case.lay(job, tag) / 'code/shop-game/page.html').read_text()
        self.assertEqual((page_at('start'), page_at('bad')), ('<h1>one</h1>', '<h1>huge</h1>')); self.assertEqual((job / 'bad/reply.txt').read_text(), 'The title is huge now.'); self.assertIn('good/reply.txt', said)
        ask('and make it red'); wait(2); self.assertEqual(self.git(d, 'show', self.use('words').load(self.state / 'words/c.jsonl')[-1]['at'][str(d)] + ':page.html'), '<h1>two</h1>')

    def test_an_unfixed_case_is_no_test(self):
        d = self.chat(); case = self.use('case'); quiet(case.main, ['says', 'three']); job = next(case.root().iterdir()); time.sleep(1.1); code, said = quiet(case.main, ['check', job.name]); self.assertEqual(code, 1); self.assertIn('fix it first', said)
        self.git(d, 'commit', '-qam', 'the same files, only committed'); self.assertIn('fix it first', quiet(case.main, ['check', job.name])[1])

    def test_a_check_for_names_only_this_fix_has_is_no_test(self):
        d = self.chat(); case = self.use('case'); quiet(case.main, ['says', 'three']); job = next(case.root().iterdir()); (d / 'page.html').write_text('<h1 id="headline">two</h1>')
        (job / 'check.py').write_text("import re\nt = open('page.html').read()\nassert re.search(r'id=\"headline\">two', t)\n")
        code, said = quiet(case.main, ['check', job.name]); self.assertEqual(code, 1); self.assertIn('headline', said); self.assertIn('another good fix', said)
        (d / 'page.html').write_text('<h1></h1><script>title(1 + 1)</script>'); (job / 'check.py').write_text("t = open('page.html').read()\nassert 'title(1 + 1)' in t\n"); self.assertIn('title(1 + 1)', quiet(case.main, ['check', job.name])[1])  # its own code
        (job / 'check.py').write_text("# the headline\nt = open('page.html').read()\nassert 'two' in t, 'the headline is not two'\n"); self.assertEqual(case.own_names(job, json.loads((job / 'job.json').read_text())), [])

    def test_pictures_nobody_could_judge_now_are_judged_before_the_case_counts(self):
        d = self.chat(); case = self.use('case'); run = self.use('proof.run'); quiet(case.main, ['says', 'three']); job = next(case.root().iterdir()); (d / 'page.html').write_text('<h1>two</h1>'); job_json = lambda: json.loads((job / 'job.json').read_text())
        run.vet = lambda *a: ['good: LATER, the pictures were not judged', "bad: right (fails) ''", "nothing: right (fails) ''"]; code, said = quiet(case.main, ['check', job.name]); self.assertEqual((code, job_json()['checked']), (0, 'later')); self.assertIn('Go on', said); good = job_json()['repos']
        (d / 'page.html').write_text('<h1>nine</h1>'); self.assertEqual(quiet(case.check, job.name, None)[0], 1)  # still nobody: it does not count
        run.vet = lambda *a: ["good: right (passes) ''", "bad: right (fails) ''", "nothing: right (fails) ''"]; self.assertEqual(quiet(case.check, job.name, None)[0], 0); self.assertEqual((job_json()['checked'], job_json()['repos']), (True, good))

    @unittest.skipUnless(shutil.which('bwrap'), 'needs bubblewrap')
    def test_it_is_a_test_only_when_the_check_tells_good_from_bad(self):
        d = self.chat(); case = self.use('case'); quiet(case.main, ['says', 'three']); job = next(case.root().iterdir()); (d / 'page.html').write_text('<h1>two</h1>')
        write = lambda line: (job / 'check.py').write_text(f"import sys; sys.path.insert(0, '/tmp/check'); from see import *\nt = (HOME / 'code/shop-game/page.html').read_text()\n{line}\n")
        write("need('three' not in t, 'it says three')"); self.assertEqual(quiet(case.main, ['check', job.name])[0], 1)  # doing nothing passes too
        write("need('two' in t, 'it does not say two')"); self.assertEqual(quiet(case.main, ['check', job.name])[0], 0)

    def test_case_list_check_and_words_tolerate_corrupt_files(self):
        case = self.use('case'); words = self.use('words')
        # Corrupt job.json and non-str complaint never break `case list` for valid cases after them
        for name, raw in (('a-bad-int', b'42'), ('b-bad-complaint', b'{"ask": "hi", "complaint": 123}'), ('c-good', b'{"ask": "hi", "complaint": "broken", "checked": true}')):
            d = case.root() / name; d.mkdir(parents=True); (d / 'job.json').write_bytes(raw)
        code, said = quiet(case.main, ['list'])
        self.assertEqual(code, 0); self.assertIn('a-bad-int: unreadable', said); self.assertIn('c-good: test', said)
        # Minimal case without repos runs check cleanly without KeyError
        mini = case.root() / 'mini'; mini.mkdir(parents=True)
        (mini / 'job.json').write_text(json.dumps({'ask': 'hi', 'complaint': 'nope', 'kind': 'works'}))
        (mini / 'check.py').write_text('assert True\n')
        run = self.use('proof.run'); run.vet = lambda *a: ["good: right (passes) ''", "bad: right (fails) ''", "nothing: right (fails) ''"]
        self.assertEqual(quiet(case.main, ['check', 'mini'])[0], 0)
        # Failing check whose error message contains ': right' or ': LATER' never passes as checked=True/'later'
        run.vet = lambda *a: ["good: WRONG (fails) 'NOT OK: right edge is cut off'", "bad: right (fails) ''", "nothing: right (fails) ''"]
        self.assertEqual(quiet(case.main, ['check', 'mini'])[0], 1)
        self.assertIs(json.loads((mini / 'job.json').read_text())['checked'], False)
        run.vet = lambda *a: ["good: WRONG (fails) 'NOT OK: LATER retry'", "bad: right (fails) ''", "nothing: right (fails) ''"]
        self.assertEqual(quiet(case.main, ['check', 'mini'])[0], 1)
        self.assertIs(json.loads((mini / 'job.json').read_text())['checked'], False)
        # Non-UTF8 bytes and non-dict lines in one words/*.jsonl never break fleet case
        wdir = self.state / 'words'; wdir.mkdir(parents=True, exist_ok=True)
        (wdir / 'bad.jsonl').write_bytes(b'\xff\xfe\x80\n[]\n42\n{"of": [1, 2], "at": {"/a": "b"}}\n')
        words.keep('good-chat', 'build the dashboard page please', self.home, now=1000)
        words.keep('good-chat', 'it is still broken', self.home, got='done', now=2000)
        found = words.find('still broken')
        self.assertIsNotNone(found)


class Learn(Home):
    def test_a_line_is_filed_once_and_a_full_page_loses_nothing(self):
        learn = self.use('learn'); page = self.vault / 'rules/screens.md'; add = lambda line: quiet(learn.main, ['--topic', 'screens', line])[0]
        self.assertEqual(add('A chart without data says since when.'), 0); self.assertIn('since when', page.read_text())
        self.assertEqual(add('The chart without data says since when!'), 1)
        page.write_text(page.read_text() + ''.join(f'- line {n} {"x" * 200}\n' for n in range(learn.PAGE // 200))); before = page.read_text()
        self.assertEqual(add('Something else entirely worth knowing.'), 1); self.assertEqual(page.read_text(), before)
        self.assertEqual(quiet(learn.main, ['--topic', 'nowhere', 'x'])[0], 1)

    def test_where_a_rule_came_from_stands_beside_it_and_no_chat_is_given_it(self):
        learn = self.use('learn'); page = self.vault / 'rules/screens.md'; page.write_text(page.read_text() + '<!-- why: three complaints\nin one week -->\n- No empty cards. <!-- owner(2026-12-01) -->\n')
        self.assertIn('<!-- proposed(fleet learn, 20', learn.put('screens', 'A chart without data says since when.')[0]); self.assertIn(': case blank-chart -->', learn.put('screens', 'Never a dash for a number.', 'blank-chart')[0])
        said = self.use('context').note('the page is empty', self.home, vault=self.vault)[0]; self.assertIn('- No empty cards.\n'.strip(), said); self.assertNotIn('<!--', said); self.assertNotIn('three complaints', said)

    def test_half_of_the_rules_is_tried_with_the_other_half_in_place(self):
        (self.vault / 'rules/owner.md').write_text('# The user\n- Likes blue. <!-- owner(2026-12-01) -->\n'); rule = self.use('proof.rule'); seen = []; rule.better = lambda edit, *a: seen.append(edit) or True
        new = self.home / 'CORE.md'; new.write_text('# Work\n- Look twice.\n'); quiet(rule.main, ['--case', 'x', str(new)]); mine = self.home / 'owner.md'; mine.write_text('# The user\n- Likes red.\n'); quiet(rule.main, ['--case', 'x', str(mine)])
        self.assertIn('Look twice.\n\n# The user\n- Likes blue.\n', seen[0]['AGENTS.md']); self.assertIn('# How to work here', seen[1]['AGENTS.md']); self.assertIn('Likes red', seen[1]['AGENTS.md']); self.assertNotIn('<!-- owner', seen[0]['AGENTS.md'])


if __name__ == '__main__': unittest.main()