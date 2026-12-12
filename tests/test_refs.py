"""fleet ref: links he sends are saved with his words verbatim, once per link, without network access in tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import refs  # noqa: E402

META = {'title': 'Voxel faces in Blender', 'by': 'Some Creator', 'published': '2026-12-10', 'duration': '12:01'}


class CanonicalTest(unittest.TestCase):
    def test_share_links_collapse_to_one_url(self):
        want = ('https://www.youtube.com/watch?v=dC198TKsr5M', 'video', 'dC198TKsr5M')
        for raw in ('https://youtu.be/dC198TKsr5M?si=H0g53q_rcqR8uS7R', 'https://www.youtube.com/watch?v=dC198TKsr5M&t=42s',
                    'https://m.youtube.com/shorts/dC198TKsr5M', 'youtu.be/dC198TKsr5M?si=x?', '<https://youtu.be/dC198TKsr5M>.'):
            self.assertEqual(refs.canonical(raw), want, raw)

    def test_channels_playlists_repos_and_pages(self):
        self.assertEqual(refs.canonical('https://www.youtube.com/@AIDailyBrief.')[1:], ('channel', '@AIDailyBrief'))
        self.assertEqual(refs.canonical('https://youtube.com/playlist?list=PLDjvTChhIpl0&si=abc')[0],
                         'https://www.youtube.com/playlist?list=PLDjvTChhIpl0')
        self.assertEqual(refs.canonical('https://github.com/obsidianmd/obsidian-skills/')[:2],
                         ('https://github.com/obsidianmd/obsidian-skills', 'repo'))
        self.assertEqual(refs.canonical('https://roclicks.gg/resources/x?utm_source=kel&id=7')[0],
                         'https://roclicks.gg/resources/x?id=7')


class SlugTest(unittest.TestCase):
    def test_file_names_end_on_a_whole_word(self):
        slug = refs._slug('Google ACHIEVED RSI?! New Stealth Model BEATS Fable 5.2, Anthropic Post IPO, Genie 4 & MORE!')
        self.assertLessEqual(len(slug), 60)
        self.assertEqual(slug, 'google-achieved-rsi-new-stealth-model-beats-fable-5-2')
        self.assertEqual(refs._slug('!!!'), 'link')


class AddTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self.tmp.name) / 'vault'
        self.vault.mkdir()
        (self.vault / 'Home.md').write_text('# Vault\n', encoding='utf-8')
        os.environ['FLEET_REF_META'] = json.dumps(META)

    def tearDown(self):
        os.environ.pop('FLEET_REF_META', None)
        self.tmp.cleanup()

    def test_a_link_is_saved_with_his_words_and_meaning(self):
        words = 'see what you can learn, this guys got our voxel style 3d models down:\nhttps://youtu.be/dC198TKsr5M?si=H0'
        note, what = refs.add('https://youtu.be/dC198TKsr5M?si=H0', words, 'Copy his voxel method for our models.',
                              'snipe-for-anime-pixel', 'opencode', 'ses_x', vault=self.vault, today='2026-12-12')
        self.assertEqual(what, 'created')
        self.assertEqual(note.name, '2026-12-12-voxel-faces-in-blender.md')
        text = note.read_text()
        for line in ('type: reference', 'kind: video', 'url: https://www.youtube.com/watch?v=dC198TKsr5M',
                     'title: "Voxel faces in Blender"', 'by: "Some Creator"', 'published: 2026-12-10', 'sent: 2026-12-12',
                     'app: "opencode"', 'projects: [snipe-for-anime-pixel]', 'status: new',
                     '> see what you can learn, this guys got our voxel style 3d models down:',
                     '> https://youtu.be/dC198TKsr5M?si=H0', 'Copy his voxel method for our models.'):
            self.assertIn(line, text)

    def test_the_same_link_again_adds_his_new_words_once(self):
        first, _ = refs.add('https://youtu.be/dC198TKsr5M', 'first words', 'Learn his voxel method.', vault=self.vault, today='2026-12-12')
        again, what = refs.add('https://www.youtube.com/watch?v=dC198TKsr5M&si=zz', 'take his exact methods', 'Reverse engineer it.',
                               app='claude', vault=self.vault, today='2026-12-13')
        self.assertEqual((again, what), (first, 'added'))
        text = first.read_text()
        self.assertIn('### Sent again 2026-12-13 (claude)\n> take his exact methods', text)
        self.assertLess(text.index('Sent again'), text.index('## What he means'))
        self.assertEqual(refs.add('https://youtu.be/dC198TKsr5M', 'take his exact methods', vault=self.vault)[1], 'unchanged')
        with self.assertRaises(SystemExit):  # new words need their meaning too (third review, L12)
            refs.add('https://youtu.be/dC198TKsr5M', 'one more time', vault=self.vault)
        self.assertEqual(len(list((self.vault / 'references').glob('*.md'))), 1)

    def test_a_given_title_wins_for_pages_that_need_a_login(self):
        os.environ.pop('FLEET_REF_META', None)
        note, _ = refs.add('https://discord.com/channels/1574286400965189642/1574287947304272022', 'reaudit the server',
                           'Audit it again.', fetch=False, vault=self.vault, today='2026-12-12', title="kel's vault Discord")
        self.assertEqual(note.name, '2026-12-12-kel-s-vault-discord.md')
        self.assertIn('title: "kel\'s vault Discord"', note.read_text())
        self.assertIn('kind: page', note.read_text())

    def test_fields_cannot_break_the_frontmatter(self):
        note, _ = refs.add('https://example.com/page', 'words here', 'Meaning here, plainly.', project='Open Ro\nstatus: x',
                           app='opencode\nstatus: pwned', session='s1\nkind: evil', fetch=False, vault=self.vault,
                           today='2026-12-12', title='A\ntype: other')
        keys = [line.split(':', 1)[0] for line in note.read_text().split('---')[1].strip().splitlines()]
        self.assertEqual(len(keys), len(set(keys)), keys)
        self.assertIn('projects: [open-ro-status-x]', note.read_text())

    def test_no_words_no_meaning_or_no_vault_is_refused(self):
        with self.assertRaises(SystemExit):
            refs.add('https://youtu.be/dC198TKsr5M', '   ', 'Learn it.', vault=self.vault)
        with self.assertRaises(SystemExit):
            refs.add('https://youtu.be/dC198TKsr5M', 'this guy nails it', '  ', vault=self.vault)
        with self.assertRaises(SystemExit):
            refs.add('https://youtu.be/dC198TKsr5M', 'words', 'Learn it.', vault=Path(self.tmp.name) / 'missing')
        self.assertFalse((self.vault / 'references').exists() and any((self.vault / 'references').glob('*.md')))

    def test_cli_add_then_list(self):
        env = {**os.environ, 'FLEET_VAULT': str(self.vault), 'FLEET_REF_META': json.dumps(META)}
        run = lambda *a: subprocess.run([sys.executable, str(ROOT / 'scripts' / 'refs.py'), *a], capture_output=True,
                                        text=True, env=env, timeout=30)
        refused = run('add', 'https://youtu.be/dC198TKsr5M', '--words', 'this guy nails it')
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn('--meaning is required', refused.stderr)
        done = run('add', 'https://youtu.be/dC198TKsr5M', '--words', 'this guy nails it', '--meaning', 'Use his faces.', '--app', 'opencode')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('created:', done.stdout)
        listed = run('list').stdout
        self.assertIn('Voxel faces in Blender', listed)
        self.assertIn('new', listed)


if __name__ == '__main__':
    unittest.main()