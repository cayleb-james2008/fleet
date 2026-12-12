"""fleet ratchet scout: watched repos per methods note, a Watch table, new releases into the inbox."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT))


def release(repo, tag, day):
    return json.dumps({'tag_name': tag, 'name': tag, 'published_at': f'2026-12-{day:02d}T00:00:00Z',
                       'html_url': f'https://github.com/{repo}/releases/tag/{tag}', 'body': 'notes'}).encode()


class ScoutTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.vault = base / 'vault'
        (self.vault / 'methods').mkdir(parents=True)
        (self.vault / 'Home.md').write_text('# Vault\n', encoding='utf-8')
        (self.vault / 'inbox.md').write_text('# Inbox\n', encoding='utf-8')
        self.note = self.vault / 'methods' / 'sync.md'
        self.note.write_text('---\ntype: method\nchecked: 2026-12-01\nwatch:\n  - acme/tool\n  - acme/gone\n---\n# Sync\n\n'
                             'Pick.\n\n**Sources**\n- https://example.com\n', encoding='utf-8')
        self.saved = {k: os.environ.get(k) for k in ('HARNESS_HOME', 'FLEET_VAULT')}
        os.environ['HARNESS_HOME'] = str(base / 'state')
        os.environ['FLEET_VAULT'] = str(self.vault)
        self.tag = 'v1.0.0'

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def fetch(self, url, timeout, max_bytes):
        if '/acme/gone/' in url:
            raise OSError('404')
        return release('acme/tool', self.tag, 10), {}

    def test_baseline_then_a_new_release_reaches_the_inbox(self):
        import ratchet
        from datetime import datetime, timezone
        first = ratchet.scout(self.vault, fetcher=self.fetch, now=datetime(2026, 12, 12, tzinfo=timezone.utc))
        self.assertEqual(first['checked'], 2)
        self.assertEqual(first['changed'], [])
        text = self.note.read_text(encoding='utf-8')
        self.assertIn('checked: 2026-12-12', text)
        self.assertIn('| acme/tool | [v1.0.0](https://github.com/acme/tool/releases/tag/v1.0.0) | 2026-12-10 | baseline |', text)
        self.assertIn('| acme/gone | no stable release found |', text)
        self.assertLess(text.index('## Watch'), text.index('**Sources**'))
        self.assertNotIn('acme/tool', (self.vault / 'inbox.md').read_text(encoding='utf-8'))
        self.tag = 'v1.1.0'
        second = ratchet.scout(self.vault, fetcher=self.fetch, now=datetime(2026, 12, 15, tzinfo=timezone.utc))
        self.assertEqual(second['changed'], ['acme/tool'])
        text = self.note.read_text(encoding='utf-8')
        self.assertEqual(text.count('## Watch'), 1)
        self.assertIn('v1.1.0', text)
        self.assertIn('checked: 2026-12-15', text)
        self.assertIn('acme/tool released v1.1.0', (self.vault / 'inbox.md').read_text(encoding='utf-8'))
        third = ratchet.scout(self.vault, fetcher=self.fetch, now=datetime(2026, 12, 18, tzinfo=timezone.utc))
        self.assertEqual(third['changed'], [])


if __name__ == '__main__':
    unittest.main()
