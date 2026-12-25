"""YouTube intake: first sight records a channel quietly, new uploads reach the inbox once and the scout's talks."""
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import ratchet  # noqa: E402
import evolve_evidence  # noqa: E402

AI = 'UCLKPca3kwwd-B59HNr-_lvA'
TAP = 'UCNb_ad3Qpo1uKZp2ZwfPIrw'


def feed(entries):
    body = ''.join(
        f'<entry><yt:videoId>{vid}</yt:videoId><title>{title}</title><published>{day}T10:00:00+00:00</published>'
        f'<media:group><media:description>About {title}</media:description></media:group></entry>'
        for vid, title, day in entries)
    return ('<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015" '
            f'xmlns:media="http://search.yahoo.com/mrss/"><title>x</title>{body}</feed>')


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.vault, self.state = root / 'vault', root / 'state'
        (self.vault / 'methods').mkdir(parents=True)
        (self.vault / 'Home.md').write_text('# Home\n', encoding='utf-8')
        (self.vault / 'inbox.md').write_text('# Inbox\n', encoding='utf-8')
        (self.vault / 'methods' / 'intake.md').write_text(
            f'---\ntype: method\nyoutube:\n  - {AI} # AI Engineer (harness)\n  - {TAP} # Tap (roblox)\n  - not-a-channel\n---\n# Intake\n',
            encoding='utf-8')
        self.feeds = {AI: [('aaaaaaaaaaa', 'Old talk', '2026-11-01'), ('bbbbbbbbbbb', 'Fresh talk', '2026-12-11')],
                      TAP: [('ccccccccccc', 'Old interview', '2026-10-01')]}

    def tearDown(self):
        self.tmp.cleanup()

    def run_intake(self, day):
        fetch = lambda url: feed(self.feeds[url.rsplit('=', 1)[1]])
        with mock.patch.object(ratchet, 'state_dir', lambda: self.state):
            return ratchet.intake(self.vault, fetch, datetime(*day, tzinfo=timezone.utc), transcripts=False)

    def test_channels_come_from_the_vault_in_order_with_their_area(self):
        channels = ratchet._channels(self.vault)
        self.assertEqual([(c['name'], c['area']) for c in channels], [('AI Engineer', 'harness'), ('Tap', 'roblox')])

    def test_first_sight_is_quiet_except_the_last_three_days_then_only_new_uploads_count(self):
        first = self.run_intake((2026, 12, 12))
        self.assertEqual(first['new'], 1)  # the 11 Dec talk; older uploads are only recorded
        inbox = (self.vault / 'inbox.md').read_text(encoding='utf-8')
        self.assertIn('Fresh talk', inbox)
        self.assertNotIn('Old talk', inbox)
        self.assertEqual(self.run_intake((2026, 12, 12))['new'], 0)
        self.feeds[TAP].insert(0, ('ddddddddddd', 'How a top dev made 20M Robux', '2026-12-13'))
        third = self.run_intake((2026, 12, 13))
        self.assertEqual(third['new'], 1)
        inbox = (self.vault / 'inbox.md').read_text(encoding='utf-8')
        self.assertEqual(inbox.count('intake:'), 2)
        self.assertIn('Tap: "How a top dev made 20M Robux" (https://www.youtube.com/watch?v=ddddddddddd)', inbox)
        rows = [json.loads(l) for l in (self.state / 'intake' / 'videos.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual([r['area'] for r in rows], ['harness', 'roblox'])

    def test_a_broken_feed_is_recorded_and_the_rest_still_run(self):
        def fetch(url):
            if TAP in url:
                raise OSError('offline')
            return feed(self.feeds[AI])
        with mock.patch.object(ratchet, 'state_dir', lambda: self.state):
            result = ratchet.intake(self.vault, fetch, datetime(2026, 12, 12, tzinfo=timezone.utc), transcripts=False)
        self.assertEqual(result['errors'], ['Tap: OSError'])
        self.assertEqual(result['new'], 1)

    def test_harness_talks_reach_the_scout_and_roblox_ones_do_not(self):
        self.run_intake((2026, 12, 12))
        self.feeds[TAP].insert(0, ('ddddddddddd', 'Roblox interview', '2026-12-13'))
        self.run_intake((2026, 12, 13))
        talks_file = self.state / 'intake' / 'videos.jsonl'
        rows = [json.loads(l) for l in talks_file.read_text(encoding='utf-8').splitlines()]
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        talks_file.write_text('\n'.join(json.dumps({**r, 'seen': today}) for r in rows) + '\n', encoding='utf-8')
        with mock.patch.object(evolve_evidence, 'state_dir', lambda: self.state), \
                mock.patch.object(evolve_evidence, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 1, '', '')), \
                mock.patch.object(evolve_evidence.shutil, 'which', lambda name: None):
            signals = evolve_evidence.collect({})
        self.assertEqual([t['title'] for t in signals['talks']], ['Fresh talk'])
        self.assertTrue(signals['talks'][0]['url'].startswith('https://www.youtube.com/watch?v='))

    def test_a_scout_test_with_a_fake_release_fetcher_stays_offline(self):
        with mock.patch.object(ratchet, 'state_dir', lambda: self.state):
            self.assertEqual(ratchet._run_intake(self.vault, lambda url: '{}', None, None), {'skipped': 'offline test'})


    def test_a_feed_with_a_document_type_definition_is_skipped(self):
        evil = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><feed xmlns="http://www.w3.org/2005/Atom">&a;</feed>'
        def fetch(url):
            return evil if TAP in url else feed(self.feeds[AI])
        with mock.patch.object(ratchet, 'state_dir', lambda: self.state):
            result = ratchet.intake(self.vault, fetch, datetime(2026, 12, 12, tzinfo=timezone.utc), transcripts=False)
        self.assertEqual(result['errors'], ['Tap: ValueError'])

    def test_captions_become_plain_text_without_timestamps_tags_or_repeats(self):
        vtt = ('WEBVTT\nKind: captions\nLanguage: en\n\n00:00:00.000 --> 00:00:02.000\nhello <c>there</c>\n\n'
               '00:00:02.000 --> 00:00:04.000\nhello there\nnew words\n\n00:00:04.000 --> 00:00:06.000\nnew words\nend\n')
        folder = self.state / 'transcripts'

        def fake_run(command, **kwargs):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / 'abcdefghijk.en.vtt').write_text(vtt, encoding='utf-8')
            return mock.Mock(returncode=0)
        with mock.patch.object(ratchet.shutil, 'which', lambda name: '/usr/bin/yt-dlp'), \
                mock.patch.object(ratchet.subprocess, 'run', fake_run):
            text = ratchet._transcript('abcdefghijk', folder)
        self.assertEqual(text, 'hello there new words end')
        self.assertEqual((folder / 'abcdefghijk.txt').read_text(encoding='utf-8'), text)
        self.assertEqual(list(folder.glob('*.vtt')), [])

if __name__ == '__main__':
    unittest.main()