"""Voice lines: every take is listened to, and each engine gets its text and its clips the way it needs them."""
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_case import VM, ScriptCase  # noqa: E402

sys.path.insert(0, str(VM))


def drama_sample():
    return re.search(r'^SAMPLE = "(.+)"$', (VM / 'script_drama.py').read_text(encoding='utf-8'), re.M)[1]


@unittest.skipIf(sys.platform == 'win32', 'fleet make needs Linux or macOS')
class VoiceTests(ScriptCase):
    def drama(self, heard):
        """The voice script with its model packages replaced: `heard` is what Whisper hears in one take after the other."""
        stubs = {name: mock.MagicMock() for name in ('numpy', 'soundfile', 'torch', 'fish_speech', 'fish_speech.utils', 'fish_speech.utils.schema')}
        with mock.patch.dict(sys.modules, stubs):
            sys.modules.pop('script_drama', None)
            import script_drama
        self.addCleanup(sys.modules.pop, 'script_drama', None)
        patch = mock.patch.dict(sys.modules, stubs)
        patch.start()
        self.addCleanup(patch.stop)
        takes = iter(heard)
        stubs['soundfile'].info.return_value.duration = 5
        script_drama.engine = types.SimpleNamespace(say=lambda *ask: self.asked.append(ask) or (44100, 'sound'), voice=lambda clip, text, number: (clip.name, text, number),
                                                    invent=lambda about, seed, target: self.asked.append((about, seed)))
        self.asked = []
        script_drama.heard = lambda path: next(takes)
        script_drama.trimmed = lambda sound, rate: sound
        return script_drama

    def test_a_silent_or_garbled_take_is_done_again(self):
        line = 'Stand back, [shouting] it is going to blow!'
        self.assertEqual(self.drama(['', 'Stand back, it is going to blow.']).speak(line, [], 1, 'x.wav'), {'match': 1.0, 'takes': 2})
        self.assertEqual(self.drama(['mm', 'stand it is going to blow', '', 'stand back']).speak(line, [], 1, 'x.wav'), {'match': 0.91, 'takes': 4}, 'the best take is kept')

    def test_a_line_that_stays_unclear_is_named_and_costs_no_other(self):
        job = {'prompt': 'Stand back!\nXyzzy plugh!\nAlways.', 'options': {'seed': 1, 'format': 'wav'}}
        clip = self.root / 'voice.wav'
        clip.write_bytes(b'sound')
        said = self.drama(['a clip', 'stand back', *['mm'] * 4, 'always']).make(job, [clip], self.root)
        self.assertEqual((said['lines'], said['takes'], said['listen_to_lines']), (3, 6, [2]))
        with self.assertRaisesRegex(RuntimeError, 'every line came out unclear'):
            self.drama(['a clip', *['mm'] * 12]).make(job, [clip], self.root)

    def test_a_described_voice_is_made_once_and_speaks_every_line(self):
        drama = self.drama(['mumble', drama_sample(), 'one', 'two'])
        said = drama.make({'prompt': 'One!\nTwo!', 'options': {'seed': 5, 'format': 'wav', 'voice': 'an old king'}}, [], self.root)
        self.assertEqual(self.asked[:2], [('an old king', 5), ('an old king', 6)], 'an unclear voice is made again')
        self.assertEqual([ask[:3] for ask in self.asked[2:]], [(text, [('voice.flac', drama.SAMPLE, 0)], 5) for text in ('One!', 'Two!')])
        self.assertEqual(said, {'lines': 2, 'takes': 2, 'worst_match': 1.0})

    def test_each_card_gets_the_engine_that_fits(self):
        drama = self.drama([])
        (self.root / drama.SMALL).write_bytes(b'')
        parts = {name: mock.MagicMock() for name in ('transformers', 'tools', 'tools.server', 'tools.server.model_manager', 'drama3_torch', 'drama3_torch.generate')}
        with mock.patch.dict(sys.modules, parts):
            for generation, kind in ((7, 'float16'), (8, 'bfloat16')):
                drama.torch.cuda.get_device_capability.return_value = (generation, 5)
                drama.load({'home': str(self.root)})
                self.assertIsInstance(drama.engine, drama.Small)
                self.assertIs(parts['drama3_torch.generate'].Drama3TTS.call_args[0][2], getattr(drama.torch, kind))
            (self.root / drama.SMALL).unlink()
            drama.load({'home': str(self.root)})
            self.assertIsInstance(drama.engine, drama.Full)

    def small(self, generate):
        """The engine for small cards, with the package it runs on replaced."""
        drama = self.drama([])
        parts = {name: mock.MagicMock() for name in ('drama3_torch', 'drama3_torch.generate', 'drama3_torch.text')}
        patch = mock.patch.dict(sys.modules, parts)
        patch.start()
        self.addCleanup(patch.stop)
        small = drama.Small.__new__(drama.Small)
        small.model = types.SimpleNamespace(generate=generate, encode_reference=lambda sound, rate: rate)
        return drama, small

    def test_the_small_engine_gets_every_clip_at_the_only_rate_it_takes(self):
        drama, small = self.small(None)
        asked = []
        drama.at = lambda rate, path: asked.append((rate, path))
        small.voice('clip at 48 kHz.wav', 'hello', 0)
        self.assertEqual(asked, [(44100, 'clip at 48 kHz.wav')])

    def test_the_small_engine_takes_silence_for_a_bad_take_and_nothing_else(self):
        def generate(text, voices, sampling):
            raise RuntimeError(text)
        drama, small = self.small(generate)
        self.assertEqual(small.say('drama3-small ended before producing audio; try another seed', [], 1, 9)[0], 44100)
        with self.assertRaisesRegex(RuntimeError, 'out of memory'):
            small.say('out of memory', [], 1, 9)

    def test_the_small_engine_is_told_who_speaks_in_every_sentence_of_a_long_line(self):
        said = []
        drama, small = self.small(lambda text, voices, sampling: said.append(text) or mock.MagicMock())
        short, long = '<|speaker:0|> Hm? <|speaker:1|> Yes. No.', '<|speaker:0|> Did you hear that? <|speaker:1|> It came from below. ' + 'Nobody goes there. ' * 9
        for line in (short, long.strip(), 'No names here. ' * 20):
            small.say(line, [], 1, 9)
        self.assertEqual((said[0], said[2]), (short, 'No names here. ' * 20))
        self.assertTrue(said[1].startswith('<|speaker:0|> Did you hear that? <|speaker:1|> It came from below. <|speaker:1|> Nobody goes there.'), said[1])
        self.assertEqual((said[1].count('<|speaker:1|>'), re.sub(r'<\|speaker:1\|> ', '', said[1])), (10, re.sub(r'<\|speaker:1\|> ', '', long.strip())))
        small.invent('an old [gruff] innkeeper ' * 20, 1, 'x.wav')
        self.assertLess(len(said[3].split(']')[0]), 165, 'the first passage of 200 has room for words')

    def test_only_spoken_words_are_compared(self):
        match = self.drama([]).match
        self.assertEqual(match('<|speaker:0|> Ready? [laughs] <|speaker:1|> <whisper>Always!</whisper>', 'ready always'), 1.0)
        self.assertLess(match('Ready? Always!', 'something else entirely'), 0.4)
        self.assertGreater(match('Kaelith, no!', 'Kaylith, no.'), 0.8, 'Whisper spells an invented name its own way')
        self.assertLess(match('Stand back, it is going to blow!', 'Stand, it is going to blow.'), 0.93, 'a missing word')
        self.assertEqual(match('你好，世界！', '你好世界'), 1.0, 'no spaces between words')
        self.assertEqual(re.sub(r'\d', '', str(match('[sighs]', 'hm'))), '.', 'a line of nothing but a sigh has no words to check')

    def test_a_thousand_lines_sort_in_the_order_they_were_written(self):
        saved = []
        with mock.patch.dict(sys.modules, {'ptts': mock.MagicMock()}):
            import script_phonon
        self.addCleanup(sys.modules.pop, 'script_phonon', None)
        with mock.patch.object(script_phonon, 'speaker', types.SimpleNamespace(save=lambda path, line, voice: saved.append(Path(path).name))):
            script_phonon.make({'prompt': '\n'.join(['Go!'] * 1001), 'options': {'speaker': 'x'}}, [], self.root)
        self.assertEqual((saved[0], saved[-1], saved == sorted(saved)), ('0001.wav', '1001.wav', True))

    def test_a_voice_that_cannot_act_does_not_read_the_cues_out_loud(self):
        said = []
        with mock.patch.dict(sys.modules, {'ptts': mock.MagicMock()}):
            import script_phonon
        self.addCleanup(sys.modules.pop, 'script_phonon', None)
        with mock.patch.object(script_phonon, 'speaker', types.SimpleNamespace(save=lambda path, line, voice: said.append(line))):
            made = script_phonon.make({'prompt': '[shouting] Stand back, <whisper>it is</whisper> [laughs] alive!\n[sighs]', 'options': {'speaker': 'x'}}, [], self.root)
        self.assertEqual((said, made), (['Stand back, it is alive!'], {'lines': 1, 'lines_without_words': [2]}))


if __name__ == '__main__':
    unittest.main()
