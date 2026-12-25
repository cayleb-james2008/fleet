"""What a run learns from: signals, lessons and the areas whose turn it is."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import evolve_evidence  # noqa: E402


class EvidenceTests(unittest.TestCase):
    def test_areas_rotate_to_the_least_recent(self):
        first = evolve_evidence.pick_areas({})
        later = evolve_evidence.pick_areas({area: '2026-01-01' for area in first})
        self.assertFalse(set(first) & set(later))

    def test_lessons_include_top_lessons_and_proposals(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / 'lessons').mkdir()
            (state / 'lessons' / 'note.md').write_text('Custom note.', encoding='utf-8')
            (state / 'top-lessons.md').write_text('# Top lessons\n- [2x, 2026-12-09] Check tests.\n', encoding='utf-8')
            (state / 'proposals.md').write_text('## Proposal\nEnforce test check.\n', encoding='utf-8')
            with mock.patch.object(evolve_evidence, 'state_dir', return_value=state):
                files, notes = evolve_evidence.lessons()
            self.assertEqual([f.name for f in files], ['note.md'])
            joined = '\n'.join(notes)
            self.assertIn('Custom note.', joined)
            self.assertIn('Check tests.', joined)
            self.assertIn('Enforce test check.', joined)

    def test_collect_does_not_truncate_talk_transcript_at_1800(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            intake = state / 'intake'
            intake.mkdir(parents=True)
            vtt_path = state / 'talk.en.vtt'
            lines = ['WEBVTT', 'Kind: captions', '']
            for i in range(60):
                lines.append(f'00:01:{i:02d}.000 --> 00:01:{i:02d}.500')
                lines.append(f'Segment {i} ' + ('strategic-keyword ' * 5))
                lines.append('')
            lines.append('01:59:59.000 --> 02:00:00.000')
            lines.append('FINAL_TAIL_MARKER')
            vtt_path.write_text('\n'.join(lines), encoding='utf-8')
            today = __import__('datetime').datetime.now(__import__('datetime').timezone.utc).strftime('%Y-%m-%d')
            (intake / 'videos.jsonl').write_text(json.dumps({
                'id': 'v1', 'area': 'harness', 'seen': today, 'channel': 'Test',
                'title': 'Long Talk', 'url': 'https://example.com', 'transcript': str(vtt_path),
            }) + '\n', encoding='utf-8')
            with mock.patch.object(evolve_evidence, 'state_dir', lambda: state), \
                    mock.patch.object(evolve_evidence, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 1, '', '')), \
                    mock.patch.object(evolve_evidence.shutil, 'which', lambda n: None):
                sig = evolve_evidence.collect({})
            excerpt = sig['talks'][0]['transcript_excerpt']
            self.assertGreater(len(excerpt), 2500)
            self.assertIn('FINAL_TAIL_MARKER', excerpt)


if __name__ == '__main__':
    unittest.main()
