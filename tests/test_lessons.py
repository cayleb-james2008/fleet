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

    def test_promote_supports_pyramid_level_and_rejects_invalid_level(self):
        self.run_lessons('add', 'Separate renderer and main imports.')
        res = self.run_lessons(
            'promote', '1', 'eslint.config.js: forbid renderer->main imports with fix message',
            '--level', 'architecture',
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        proposal = self.proposals.read_text(encoding='utf-8')
        self.assertIn('pyramid level: architecture', proposal)
        self.assertIn('planted-violation proof:', proposal)
        self.assertIn('weed old examples:', proposal)

        before = self.proposals.read_text(encoding='utf-8')
        for bad_args in (
            ('promote', '1', 'check', '--level', 'vibes'),
            ('promote', '1', 'check', '--level', 'vibes', '--level', 'static'),
            ('promote', '1', '--unknown-flag'),
            ('promote', '1', '   ', '--level', 'static'),
        ):
            bad = self.run_lessons(*bad_args)
            self.assertNotEqual(bad.returncode, 0, bad_args)
            self.assertEqual(self.proposals.read_text(encoding='utf-8'), before)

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

    def test_repeating_lesson_creates_evolve_note_and_mcp_tools_work(self):
        self.run_lessons('add', 'Check return codes before reporting pass.')
        lessons_dir = self.file.parent / 'lessons'
        self.assertFalse(lessons_dir.exists() and list(lessons_dir.glob('auto-repeated-*.md')))
        self.run_lessons('again', '1')
        notes = list(lessons_dir.glob('auto-repeated-*.md'))
        self.assertEqual(len(notes), 1)
        self.assertIn('Check return codes before reporting pass.', notes[0].read_text(encoding='utf-8'))

        # MCP tools: harness_context, lessons_list, lessons_record
        (self.file.parent / 'decisions.md').write_text('# Decisions\n- Keep single checkout.\n', encoding='utf-8')
        reqs = [
            {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '1'}}},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'harness_context', 'arguments': {'project': 'demo'}}},
            {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'lessons_record', 'arguments': {'text': 'Verify real output after edits.'}}},
            {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'lessons_list', 'arguments': {}}},
        ]
        mcp_env = {**os.environ, 'HARNESS_RESEARCH_DISABLED': '1', 'HARNESS_NO_HINDSIGHT': '1'}
        proc = subprocess.run(
            [sys.executable, str(ROOT / 'harness.py'), '--state', str(self.file.parent), 'mcp'],
            input=''.join(json.dumps(r) + '\n' for r in reqs),
            env=mcp_env, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        replies = {r['id']: r for r in map(json.loads, proc.stdout.splitlines())}
        ctx = json.loads(replies[2]['result']['content'][0]['text'])
        self.assertIn('Keep single checkout.', ctx['decisions'])
        self.assertIn('Check return codes', ctx['top_lessons'])
        rec = json.loads(replies[3]['result']['content'][0]['text'])
        self.assertEqual(rec['count'], 1)
        lst = json.loads(replies[4]['result']['content'][0]['text'])
        self.assertTrue(any('Verify real output after edits.' in row['text'] for row in lst['lessons']))


if __name__ == '__main__':
    unittest.main()
