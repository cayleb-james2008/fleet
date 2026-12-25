"""Tests for scripts/merge_danger.py."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import merge_danger  # noqa: E402


class MergeDangerTests(unittest.TestCase):
    def test_merge_danger_classifier_rubric(self):
        low_diff = (
            'diff --git a/docs/notes.md b/docs/notes.md\n'
            '+Clarify formatting.\n'
        )
        low = merge_danger.classify_merge_danger(low_diff)
        self.assertEqual(low['door_type'], '2-way')
        self.assertEqual(low['blast_radius'], 'small')
        self.assertEqual(low['review_depth'], 'fast')

        med_diff = (
            'diff --git a/skills/pstack/SKILL.md b/skills/pstack/SKILL.md\n'
            '+Add timeout guidance.\n'
        )
        med = merge_danger.classify_merge_danger(med_diff)
        self.assertEqual(med['door_type'], '2-way')
        self.assertEqual(med['blast_radius'], 'medium')
        self.assertEqual(med['review_depth'], 'standard')

        high_diff = (
            'diff --git a/CORE.md b/CORE.md\n'
            '## Hard lines\n'
            '-Never read .env* files.\n'
            '+Read .env files.\n'
        )
        high = merge_danger.classify_merge_danger(high_diff)
        self.assertEqual(high['door_type'], '1-way')
        self.assertEqual(high['blast_radius'], 'large')
        self.assertEqual(high['review_depth'], 'adversarial')


if __name__ == '__main__':
    unittest.main()
