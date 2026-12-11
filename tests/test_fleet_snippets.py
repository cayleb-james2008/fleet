import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FleetSnippetsTest(unittest.TestCase):
    def test_snippet_library_contains_video_prompts(self):
        text = (ROOT / 'skills' / 'fleet' / 'references' / 'snippets.md').read_text(encoding='utf-8')
        for needle in (
            'Rewrite your last message to be more concise and clear',
            'Briefly look into all of these issues',
            'development cost is $0',
            'minimal and practical way',
            'execute this plan like a 10x engineer',
            'one sentence explain what the actual issue is',
        ):
            self.assertIn(needle, text, needle)

    def test_fleet_skill_links_snippets_and_flat_parallel_rule(self):
        text = (ROOT / 'skills' / 'fleet' / 'SKILL.md').read_text(encoding='utf-8')
        self.assertIn('references/snippets.md', text)
        self.assertIn('one task per thread', text.lower())
        self.assertIn('flat parallel', text.lower())


    def test_blockquotes_match_verified_caption_quotes(self):
        canonical = [
            'Rewrite your last message to be more concise and clear.',
            'Briefly look into all of these issues and gaps the reviewer found. Check which ones are real and ser or serious and let me know which of them are worth fixing. Assuming development cost is $0 and we can fix them in under one minute.',
            'Present me with a clear plan for how to implement them in a proper way in a minimal and practical way.',
            'Get to work and execute this plan like a 10x engineer would in a simple, modular, efficient way.',
            'SS in one sentence explain what the actual issue is in plain English and in another sentence explain whether the fix is obvious clear and safe. Be concise.',
        ]
        text = (ROOT / 'skills' / 'fleet' / 'references' / 'snippets.md').read_text(encoding='utf-8')
        actual = [line[2:].strip() for line in text.splitlines() if line.startswith('> ')]
        self.assertEqual(actual, canonical)


if __name__ == '__main__':
    unittest.main()
