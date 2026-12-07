import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class LessonsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder = Path(self.tmp.name)
        self.file, self.proposals = folder / 'top-lessons.md', folder / 'proposals.md'
        self.env = dict(os.environ, HARNESS_LESSONS=str(self.file), HARNESS_PROPOSALS=str(self.proposals),
                        HARNESS_DECISIONS=str(folder / 'decisions.md'))

    def run_lessons(self, *args):
        return subprocess.run([sys.executable, str(ROOT / 'harness.py'), 'lessons', *args],
                              env=self.env, capture_output=True, text=True)

    def kept(self):
        return [line for line in self.file.read_text(encoding='utf-8').splitlines() if line.startswith('- ')]

    def test_repeats_rank_first_and_the_list_is_capped(self):
        for n in range(12):
            self.run_lessons('add', f'When step {n} fails, read file{n}.log first.')
        # The same line again, however it is spaced or capitalised, is a repeat and not a second line.
        self.run_lessons('add', 'when step 7 fails,  read file7.log first.')
        self.assertEqual(len(self.kept()), 12)
        self.assertRegex(self.kept()[0], r'^- \[2x, \d{4}-\d\d-\d\d\] When step 7 fails')
        # A thirteenth lesson always gets in; the lowest-ranked one leaves and the repeated one stays.
        self.run_lessons('add', 'Cap batch writes at 100 rows.')
        text = '\n'.join(self.kept())
        self.assertEqual(len(self.kept()), 12)
        self.assertIn('Cap batch writes at 100 rows.', text)
        self.assertIn('step 7 fails', text)

    def test_again_and_promote_and_drop(self):
        self.run_lessons('add', 'Run the tests after the last edit.')
        self.assertNotIn('promote', self.run_lessons('again', '1').stdout)
        third = self.run_lessons('again', '1').stdout
        self.assertIn('fleet lessons promote 1', third)
        done = self.run_lessons('promote', '1', 'hooks/guard.py: refuse a commit when tests are older than the edit')
        self.assertEqual(done.returncode, 0, done.stderr)
        proposal = self.proposals.read_text(encoding='utf-8')
        self.assertIn('hooks/guard.py', proposal)
        self.assertIn('Run the tests after the last edit.', proposal)
        # The line stays until code enforces it, then it is dropped.
        self.assertEqual(len(self.kept()), 1)
        self.run_lessons('drop', '1')
        self.assertEqual(self.kept(), [])

    def test_bad_input_changes_nothing(self):
        self.run_lessons('add', 'Keep this one.')
        before = self.file.read_text(encoding='utf-8')
        for args in (['add', '   '], ['add', 'x' * 241], ['again', '2'], ['drop', '0'], ['again', 'one']):
            self.assertNotEqual(self.run_lessons(*args).returncode, 0, args)
        self.assertEqual(self.file.read_text(encoding='utf-8'), before)

    def test_session_start_hands_over_the_lessons(self):
        hook = [sys.executable, str(ROOT / 'scripts' / 'decisions_hook.py')]
        self.assertEqual(subprocess.run(hook, env=self.env, capture_output=True, text=True).stdout, '')
        self.run_lessons('add', 'Name the file before editing it.\nNever two lines.')
        out = subprocess.run(hook, env=self.env, capture_output=True, text=True).stdout
        context = json.loads(out)['hookSpecificOutput']['additionalContext']
        self.assertIn('Name the file before editing it. Never two lines.', context)


if __name__ == '__main__':
    unittest.main()
