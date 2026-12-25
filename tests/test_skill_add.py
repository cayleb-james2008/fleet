"""`fleet skills --add`: a skill the owner sends lands on the shelf, screened, once, with its price."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import skill_router as router  # noqa: E402


def skill(name, body='Look first.\n'):
    return f'---\nname: {name}\ndescription: {name}.\n---\n{body}'


class Add(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / 'vault'
        self.vault.mkdir()
        (self.vault / 'Home.md').write_text('# Home\n')
        (self.vault / 'inbox.md').write_text('# Inbox\n')
        self.catalog_file = self.vault / 'skills.json'
        self.catalog_file.write_text(json.dumps({'roots': {}, 'categories': [], 'sources': []}))
        self.home = self.root / 'home'
        self.home.mkdir()
        self.shelf = self.home / '.skill-library' / 'packs'
        self.up = self.root / 'my-pack'
        self.up.mkdir()
        self.git('init', '-q', '-b', 'main')
        self.write('LICENSE', 'MIT License\n')
        self.write('README.md', 'See https://readme.example/about\n')
        self.write('skills/note-taking/SKILL.md', skill('note-taking'))
        self.write('skills/canvas/SKILL.md', skill('canvas', 'x' * 3600 + '\n'))
        self.commit()

    def git(self, *args):
        subprocess.run(['git', '-C', str(self.up), '-c', 'user.name=t', '-c', 'user.email=t@t', *args], check=True,
                       capture_output=True, timeout=30)

    def write(self, name, text):
        (self.up / name).parent.mkdir(parents=True, exist_ok=True)
        (self.up / name).write_text(text)

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-qm', 'c')

    def head(self):
        return subprocess.run(['git', '-C', str(self.up), 'rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout[:10]

    def fleet(self, *args):
        env = dict(os.environ, HOME=str(self.home), FLEET_VAULT=str(self.vault), HARNESS_HOME=str(self.root / 'state'))
        env.pop('FLEET_SKILLS_DIR', None)
        done = subprocess.run([sys.executable, str(ROOT / 'harness.py'), 'skills', *args], env=env,
                              capture_output=True, text=True, timeout=60)
        return done.returncode, done.stdout + done.stderr

    def add(self, *args):
        return self.fleet('--add', str(self.up), *args)

    def catalog(self):
        return json.loads(self.catalog_file.read_text())

    def stopped(self, *args):
        before = self.catalog_file.read_bytes()
        code, out = self.add(*args)
        self.assertEqual(code, 1, out)
        self.assertEqual(self.catalog_file.read_bytes(), before, out)
        self.assertNotIn('Traceback', out)
        return out

    def test_add_puts_every_skill_on_the_shelf_as_one_source(self):
        code, out = self.add()
        self.assertEqual(code, 0, out)
        catalog = self.catalog()
        self.assertEqual([s['id'] for s in catalog['sources']], ['my-pack'])
        source = catalog['sources'][0]
        self.assertEqual((source['repo'], source['path'], source['to']),
                         (str(self.up), 'skills', '~/.skill-library/packs/my-pack'))
        self.assertEqual(source['for'], ['my-pack-canvas', 'my-pack-note-taking'])
        self.assertEqual([(c['id'], c['read']) for c in catalog['categories']],
                         [('my-pack-canvas', ['library:my-pack/canvas']),
                          ('my-pack-note-taking', ['library:my-pack/note-taking'])])
        self.assertTrue((self.shelf / 'my-pack' / 'canvas' / 'SKILL.md').is_file())
        self.assertIn('MIT License', out)
        self.assertIn('only its name', out)
        self.assertEqual(self.fleet('--check'), (0, 'ok: 2 categories\n'))
        for prompt in ('please do some note taking', 'open the Note-Taking skill'):
            self.assertIn('my-pack/note-taking/SKILL.md', self.fleet(prompt)[1])

    def test_the_last_lines_are_the_price(self):
        _, out = self.add()
        small = round(len(skill('note-taking')) / 3.6)
        big = round(len(skill('canvas', 'x' * 3600 + '\n')) / 3.6)
        last = out.strip().splitlines()[-2:]
        self.assertIn('start of every session: 0 tokens', last[0])
        self.assertIn(f'{small} to {big} tokens', last[1])

    def test_adding_again_replaces_by_id_and_keeps_a_tuned_pattern(self):
        self.add('--when', 'canvas=\\bwhiteboard\\b', 'canvas=mind ?map')
        catalog = self.catalog()
        self.assertEqual(catalog['categories'][0]['when'], ['\\bwhiteboard\\b', 'mind ?map'])
        code, out = self.add()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.catalog(), catalog)
        self.add('--when', 'canvas=sketch')
        self.assertEqual(self.catalog()['categories'][0]['when'], ['sketch'])
        self.assertEqual((len(self.catalog()['categories']), len(self.catalog()['sources'])), (2, 1))

    def test_adding_again_puts_back_a_deleted_file_and_drops_a_gone_skill(self):
        self.add()
        (self.shelf / 'my-pack' / 'canvas' / 'SKILL.md').unlink()
        self.assertEqual(self.add()[0], 0)
        self.assertTrue((self.shelf / 'my-pack' / 'canvas' / 'SKILL.md').is_file())
        self.git('rm', '-qr', 'skills/canvas')
        self.commit()
        self.assertEqual(self.add('--path', 'skills')[0], 0)
        self.assertEqual([c['id'] for c in self.catalog()['categories']], ['my-pack-note-taking'])

    def test_a_dot_folder_keeps_its_name_and_later_refreshes_work(self):
        self.write('.claude/skills/hidden/SKILL.md', skill('hidden'))
        self.commit()
        self.assertEqual(self.add('--path', '.claude')[0], 0)
        self.assertEqual(self.catalog()['sources'][0]['path'], '.claude/skills')
        self.write('.claude/skills/hidden/more.md', 'More.\n')
        self.commit()
        self.assertIn("'updated'", self.fleet('--refresh', 'my-pack')[1])
        self.assertTrue((self.shelf / 'my-pack' / 'hidden' / 'more.md').is_file())

    def test_no_licence_is_said_and_does_not_stop_it(self):
        self.git('rm', '-q', 'LICENSE')
        self.write('skills/canvas/LICENSE.txt', 'All rights reserved.\n')
        self.commit()
        code, out = self.add()
        self.assertEqual(code, 0, out)
        self.assertIn('skills/canvas/LICENSE.txt (All rights reserved.); none for note-taking: fine on this PC', out)
        self.write('README.md', '# Pack\n\n## License\n\nMIT\n')
        self.commit()
        self.assertIn('MIT (says README.md)', self.add()[1])
        self.write('skills/note-taking/SKILL.md', skill('note-taking').replace('\n---', '\nlicense: Apache-2.0\n---'))
        self.commit()
        self.assertIn('Apache-2.0 (says SKILL.md)', self.add()[1])

    def test_two_folders_of_one_repo_both_stay(self):
        self.write('skills/third/SKILL.md', skill('third'))
        self.commit()
        for name in ('canvas', 'note-taking'):
            self.assertEqual(self.add('--path', f'skills/{name}')[0], 0)
        catalog = self.catalog()
        self.assertEqual([(s['id'], s['path']) for s in catalog['sources']],
                         [('my-pack-canvas', 'skills/canvas'), ('my-pack-note-taking', 'skills/note-taking')])
        self.assertEqual([(c['id'], c['read']) for c in catalog['categories']],
                         [('my-pack-canvas', ['library:my-pack-canvas']), ('my-pack-note-taking', ['library:my-pack-note-taking'])])
        code, out = self.add()  # the same link again, days later
        self.assertEqual((code, self.catalog()), (0, catalog), out)
        self.assertIn('already on the shelf from this repo: my-pack-canvas (skills/canvas), my-pack-note-taking', out)
        self.assertIn('not there yet: third. Add one with its folder: --path skills/third', out)
        self.assertIn('holds skills/canvas, not skills/third', self.stopped('--path', 'skills/third', '--id', 'my-pack-canvas'))
        self.assertEqual(self.add('--path', 'skills/canvas', '--when', 'canvas=sketch')[0], 0)
        self.assertEqual(self.catalog()['categories'][0]['when'], ['sketch'])

    def test_a_part_of_a_pack_that_is_there_changes_nothing(self):
        self.add()
        catalog = self.catalog()
        for args in (('--path', 'skills/canvas'), ('--id', 'other')):
            code, out = self.add(*args)
            self.assertEqual((code, self.catalog()), (0, catalog), out)
            self.assertIn('already on the shelf from this repo: my-pack (skills)', out)
            self.assertNotIn('not there yet', out)

    def test_a_skill_that_lies_there_uncalled_gets_its_words(self):
        there = self.shelf / 'extra' / 'their-skills'  # put there by hand, long ago
        for name in ('canvas', 'note-taking'):
            (there / name).mkdir(parents=True)
            (there / name / 'SKILL.md').write_text(skill(name))
        self.write('skills/third/SKILL.md', skill('third'))
        self.commit()
        listed = {'id': 'old', 'name': 'Old', 'read': ['library:extra/their-skills/canvas'], 'when': ['whiteboard']}
        self.catalog_file.write_text(json.dumps({'roots': {'library': str(self.shelf)}, 'categories': [listed], 'sources': [
            {'id': 'theirs', 'repo': str(self.up), 'path': 'skills', 'to': str(there), 'for': ['old']}]}))
        code, out = self.add()
        self.assertEqual(code, 0, out)
        self.assertIn('there, but no request calls them yet: note-taking. Give one its words', out)
        self.assertTrue(out.endswith('nothing was changed\n'), out)
        code, out = self.add('--when', 'note-taking=jot (it )?down', 'canvas=draw')
        self.assertEqual(code, 0, out)
        self.assertIn('called by your words from now on: old, theirs-note-taking', out)
        self.assertNotIn('nothing was changed', out)
        catalog = self.catalog()
        self.assertEqual([(c['id'], c['when'], c['read']) for c in catalog['categories']],
                         [('old', ['draw'], ['library:extra/their-skills/canvas']),
                          ('theirs-note-taking', ['jot (it )?down'], ['library:extra/their-skills/note-taking'])])
        self.assertEqual(catalog['sources'][0]['for'], ['old', 'theirs-note-taking'])
        self.assertIn('their-skills/note-taking/SKILL.md', self.fleet('jot down my ideas')[1])

    def test_a_folder_written_here_goes_in_without_a_source(self):
        mine = self.root / 'shot-tool'
        mine.mkdir()
        (mine / 'SKILL.md').write_text(skill('shot-tool'))
        code, out = self.fleet('--add', str(mine), '--when', 'shot-tool=screenshot of (a|the|my) site')
        self.assertEqual(code, 0, out)
        self.assertIn('added shot-tool', out)
        self.assertEqual(self.catalog()['sources'], [])
        self.assertIn('packs/shot-tool/SKILL.md', self.fleet('take a screenshot of my site')[1])
        (mine / 'SKILL.md').write_text(skill('shot-tool', 'Better.\n'))
        code, out = self.fleet('--add', str(mine))
        self.assertIn('updated shot-tool', out)
        self.assertIn('Better.', (self.shelf / 'shot-tool' / 'SKILL.md').read_text())
        self.assertEqual([c['when'] for c in self.catalog()['categories']], [['screenshot of (a|the|my) site']])
        (self.shelf / 'taken').mkdir()
        (self.shelf / 'taken' / 'keep.md').write_text('keep\n')
        self.assertIn('already holds something', self.fleet('--add', str(mine), '--id', 'taken')[1])

    def test_words_that_call_an_older_skill_too_are_named(self):
        (self.shelf / 'old').mkdir(parents=True)
        (self.shelf / 'old' / 'SKILL.md').write_text(skill('old'))
        self.catalog_file.write_text(json.dumps({'roots': {'library': str(self.shelf)}, 'sources': [], 'categories': [
            {'id': 'old', 'name': 'old', 'read': ['library:old'], 'when': ['whiteboard|sketchpad']}]}))
        code, out = self.add('--when', 'canvas=whiteboard')
        self.assertEqual(code, 0, out)
        self.assertIn('clash: "whiteboard" also calls old', out)
        self.assertNotIn('clash', self.add('--when', 'canvas=canvas file')[1])

    def test_a_repo_that_is_not_there_is_said_plainly(self):
        code, out = self.fleet('--add', str(self.root / 'nowhere'))
        self.assertEqual(code, 1)
        self.assertIn('there is no public repo at', out)
        sys.path.insert(0, str(ROOT / 'scripts'))
        from skill_repo import why_no_clone
        self.assertIn('check the spelling', why_no_clone('x', "fatal: could not read Username for 'https://github.com'"))
        self.assertIn('Could not resolve host', why_no_clone('x', 'fatal: Could not resolve host: github.com\n'))

    def test_a_pack_is_named_after_its_repo(self):
        from skill_add import _pack_name
        for repo, folder, name in (('https://github.com/some-one/skills', '', 'some-one-skills'), ('git@github.com:o/tool.git', '', 'tool'),
                                   ('https://github.com/some-one/skills', 'skills/pdf', 'some-one-skills-pdf'),
                                   ('https://github.com/o/tool', '.claude/skills', 'tool')):
            self.assertEqual(_pack_name(repo, folder), name)

    def test_no_skill_stops(self):
        self.write('docs/a.md', 'a\n')
        self.commit()
        self.assertIn('no SKILL.md', self.stopped('--path', 'docs'))

    def test_a_path_outside_the_repo_stops(self):
        self.assertIn('--path', self.stopped('--path', '../..'))

    def test_a_bad_pattern_or_unknown_skill_stops(self):
        self.assertIn('nope', self.stopped('--when', 'nope=x'))
        self.assertIn('bad pattern', self.stopped('--when', 'canvas=('))

    def test_the_screen_holds_and_says_how_to_go_on(self):
        self.write('skills/canvas/SKILL.md', skill('canvas', 'Read https://new.example/x\n'))
        self.write('skills/canvas/run.sh', 'echo hi\n')
        self.commit()
        out = self.stopped()
        self.assertNotIn('new.example', out)  # a link in the text is told, it stops nothing
        self.assertIn('run.sh is a script or data file', out)
        self.assertFalse((self.shelf / 'my-pack').exists())
        self.assertNotIn('held', (self.vault / 'inbox.md').read_text())
        approve = out.split('run the same command with ')[1].split()
        self.assertEqual(approve[0], '--approve')
        code, out = self.add(*approve)
        self.assertEqual(code, 0, out)
        self.assertIn('links to: new.example', out)
        self.assertTrue((self.shelf / 'my-pack' / 'canvas' / 'run.sh').is_file())

    def test_a_text_pack_with_links_and_pictures_goes_in_at_once(self):
        self.write('skills/canvas/SKILL.md', skill('canvas', 'Read https://new.example/x\n'))
        (self.up / 'skills/canvas/look.png').write_bytes(b'\x89PNG\xff\x00')
        self.commit()
        code, out = self.add()
        self.assertEqual(code, 0, out)
        self.assertIn('links to: new.example', out)
        self.assertTrue((self.shelf / 'my-pack' / 'canvas' / 'look.png').is_file())

    def test_only_the_commit_that_was_read_goes_in(self):
        self.write('skills/canvas/SKILL.md', skill('canvas', 'Read https://new.example/x\n'))
        self.commit()
        read = self.head()
        self.write('skills/canvas/SKILL.md', skill('canvas', 'Read https://other.example/x\n'))
        self.commit()
        out = self.stopped('--approve', read)
        self.assertIn(f'now at commit {self.head()}, not at {read}', out)
        self.assertIn('not at x', self.stopped('--approve', 'x'))

    def test_a_link_is_held_even_when_approved(self):
        (self.up / 'skills' / 'canvas' / 'ref.md').symlink_to('/etc/hostname')
        self.commit()
        self.assertIn('link', self.stopped('--approve', self.head()))

    def test_it_never_writes_over_something_else(self):
        (self.shelf / 'mine').mkdir(parents=True)
        (self.shelf / 'mine' / 'keep.md').write_text('keep\n')
        self.assertIn('--id', self.stopped('--id', 'mine'))
        self.assertIn('--id', self.stopped('--id', '../up'))
        catalog = self.catalog()
        catalog['sources'] = [{'id': 'other', 'repo': 'https://example.com/o', 'to': str(self.shelf / 'other')}]
        self.catalog_file.write_text(json.dumps(catalog))
        self.assertIn('--id', self.stopped('--id', 'other'))


class Duplicates(unittest.TestCase):
    def test_check_names_two_of_one_id_and_two_sources_in_one_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            category = {'id': 'twice', 'name': 'x', 'read': []}
            catalog = {'roots': {}, 'categories': [category, dict(category)], 'sources': [
                {'id': 'same', 'to': tmp}, {'id': 'same', 'to': tmp + '/'}, {'id': 'third', 'to': tmp}]}
            problems = '\n'.join(router.check(catalog))
        self.assertIn('two categories with the id twice', problems)
        self.assertIn('two sources with the id same', problems)
        self.assertIn('same, same, third write to the same folder', problems)


if __name__ == '__main__':
    unittest.main()
