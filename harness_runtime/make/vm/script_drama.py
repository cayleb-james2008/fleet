"""Fish Audio Drama 3: every line of the prompt becomes a sound file, all in one voice.

The voice comes from a clip, or is invented from a description. Drama 3 now and then goes silent or loses words, so Whisper listens to
every take and a bad one is done again. A small card gets the model in a compressed form, with an engine of its own.
"""
from __future__ import annotations

import re
import subprocess
from difflib import SequenceMatcher
from math import gcd
from pathlib import Path

import numpy
import soundfile
import torch

HERE = Path(__file__).resolve().parent
SAMPLE = "Well, there you are at last. I have waited a very long time for this day, and nothing in the world is going to spoil it now!"
DESIGN = ['--with', 'qwen-tts==0.1.1', '--with', 'torch==2.9.0', '--with', 'torchaudio==2.9.0']
SMALL = 'drama3-small-IQ3_XXS.gguf'
FRAMES = 21.5  # sound frames a second
CLEAR = 0.6    # below this share of matching letters a take is reported as unclear
engine = ears = home = None


class Full:
    """Drama 3 as Fish Audio gives it out, for 60 GB and more."""

    def __init__(self):
        from tools.server.model_manager import ModelManager
        self.model = ModelManager(mode='tts', device='cuda:0', half=False, compile=False, llama_checkpoint_path=str(home / 'drama'),
                                  decoder_checkpoint_path=None, decoder_config_name='modded_dac_vq').tts_inference_engine

    def voice(self, clip, text, number):
        from fish_speech.utils.schema import ServeReferenceAudio
        return ServeReferenceAudio(audio=clip.read_bytes(), text=text, speaker=number)

    def say(self, text, voices, seed, room):
        from fish_speech.utils.schema import ServeTTSRequest
        request = ServeTTSRequest(text=text, references=voices, use_memory_cache='on', temperature=1.0, top_p=0.9, max_new_tokens=room, seed=seed)
        for part in self.model.inference(request):
            if part.code == 'error':
                raise part.error
            if part.code == 'final':
                rate, sound = part.audio
        return rate, sound

    def invent(self, about, seed, target):
        """Qwen3-TTS makes voices to order better than Drama 3 does. It needs other package versions, hence its own environment."""
        done = subprocess.run(['uv', 'run', '-q', '--isolated', '--no-project', '--python', '3.12', *DESIGN, 'python', str(HERE / 'invent_voice.py'),
                               str(home / 'design'), about, SAMPLE, str(seed), str(target)], capture_output=True, text=True)
        if done.returncode:
            raise RuntimeError(f'the voice could not be made: {done.stderr[-600:]}')


class Small:
    """The compressed Drama 3, for 14 GB and more. It speaks English and Japanese, and invents the voice itself: Qwen3-TTS has no room beside it."""

    def __init__(self):
        from drama3_torch.generate import Drama3TTS
        old = torch.cuda.get_device_capability()[0] < 8  # such a card says it can do bf16 but only imitates it, at half the speed
        self.model = Drama3TTS(home / SMALL, 'cuda:0', torch.float16 if old else torch.bfloat16)

    def voice(self, clip, text, number):
        from drama3_torch.text import Take
        sound, rate = soundfile.read(clip, dtype='float32', always_2d=True)
        return Take(f'<|speaker:{number}|> {text}', self.model.encode_reference(torch.from_numpy(sound.T.copy()), rate))

    def say(self, text, voices, seed, room):
        from drama3_torch.generate import Sampling
        done = self.model.generate(text, voices, sampling=Sampling(max_frames=room, seed=seed))
        return done.sample_rate, done.audio.numpy()

    def invent(self, about, seed, target):
        rate, sound = self.say(f'[{re.sub(r"[][<>]", " ", about)}] {SAMPLE}', [], seed, int(20 * FRAMES))
        soundfile.write(target, trimmed(sound, rate), rate)


def load(config):
    global engine, ears, home
    home = Path(config['home'])
    from transformers import pipeline
    engine = (Small if (home / SMALL).is_file() else Full)()
    ears = pipeline('automatic-speech-recognition', model=str(home / 'ears'), dtype=torch.float16, device='cuda:0')


def heard(path):
    from scipy.signal import resample_poly
    sound, rate = soundfile.read(path, dtype='float32', always_2d=True)
    common = gcd(16000, rate)  # Whisper listens at 16 kHz
    return ears({'raw': resample_poly(sound.mean(1), 16000 // common, rate // common), 'sampling_rate': 16000}, return_timestamps=True)['text'].strip()


def match(wanted, said):
    """How much of the wanted text was said, from 0 to 1. Delivery cues, speaker tags, spaces and punctuation do not count.

    Letters are compared, not words: some languages write no spaces, and Whisper spells an invented name its own way."""
    plain = [re.sub(r'\W', '', re.sub(r'\[[^\]]*\]|<\|[^|]*\|>|</?\w+>', ' ', text.lower())) for text in (wanted, said)]
    return SequenceMatcher(None, *plain, autojunk=False).ratio() if plain[0] else 1.0


def invent(about, seed, target):
    """A new voice from a description, so nobody real is copied."""
    for attempt in range(3):
        engine.invent(about, seed + attempt, target)
        if match(SAMPLE, heard(target)) > 0.9:
            return SAMPLE
    raise RuntimeError('three tries gave no clear voice; describe it differently')


def half_minute(clip):
    """The first 30 seconds of a longer clip: more does not make the voice any closer, and only costs memory."""
    if soundfile.info(clip).duration <= 30:
        return clip
    rate = soundfile.info(clip).samplerate
    short = HERE / f'{clip.stem}-short.wav'
    soundfile.write(short, soundfile.read(clip, frames=30 * rate)[0], rate)
    return short


def trimmed(sound, rate):
    """Without the silence before and after, but with a breath of room."""
    loud = numpy.flatnonzero(numpy.abs(sound) > 0.004)
    return sound[max(loud[0] - rate // 20, 0):loud[-1] + rate // 5] if len(loud) else sound


def speak(text, voices, seed, target):
    """The best of up to four takes, with how much of the text it really says."""
    room = int((min(len(text.encode()), 300) / 11 + 4) * FRAMES)  # enough for a slow reading of one 300-byte passage, so silence cannot run on
    best = (-1.0, None)
    for attempt in range(4):
        rate, sound = engine.say(text, voices, seed + attempt, room)
        sound = trimmed(numpy.asarray(sound, dtype='float32'), rate)
        soundfile.write(target, sound, rate)
        score = match(text, heard(target))
        best = max(best, (score, sound), key=lambda one: one[0])
        if score > 0.93:
            break
    soundfile.write(target, best[1], rate)
    return {'match': round(best[0], 2), 'takes': attempt + 1}


def make(job, files, out):
    want = job['options']
    clips, says = [half_minute(clip) for clip in files], []
    if not clips:
        clips = [out / 'voice.flac']
        says = [invent(want['voice'], want['seed'], clips[0])]
    for clip in clips[len(says):]:
        says.append(heard(clip))
    voices = [engine.voice(clip, text, i) for i, (clip, text) in enumerate(zip(clips, says))]
    lines = [line.strip() for line in job['prompt'].splitlines() if line.strip()]
    digits = max(3, len(str(len(lines))))  # the order of the names is the order of the lines
    takes = [speak(line, voices, want['seed'], out / f'{i:0{digits}d}.{want["format"]}') for i, line in enumerate(lines, 1)]
    unclear = [i for i, take in enumerate(takes, 1) if take['match'] < CLEAR]
    if len(unclear) == len(lines):
        raise RuntimeError('every line came out unclear, in four takes each; try another voice or simpler lines')
    # A line that may be bad is still handed over, and named: one hard word must not cost the caller all the others.
    return {'lines': len(lines), 'takes': sum(t['takes'] for t in takes), 'worst_match': min(t['match'] for t in takes), **({'listen_to_lines': unclear} if unclear else {}),
            **({'compressed_for_this_card': True} if isinstance(engine, Small) else {})}
