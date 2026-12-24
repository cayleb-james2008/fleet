"""Fish Audio Drama 3: every line of the prompt becomes a sound file, all in one voice.

The voice comes from a clip, or is invented from a description. Drama 3 now and then goes silent or loses words, so Whisper listens to
every take and a bad one is done again.
"""
from __future__ import annotations

import re
import subprocess
from difflib import SequenceMatcher
from pathlib import Path

import numpy
import soundfile
import torch

HERE = Path(__file__).resolve().parent
SAMPLE = "Well, there you are at last. I have waited a very long time for this day, and nothing in the world is going to spoil it now!"
DESIGN = ['--with', 'qwen-tts==0.1.1', '--with', 'torch==2.9.0', '--with', 'torchaudio==2.9.0']
FRAMES = 21.5  # sound frames a second
CLEAR = 0.6    # below this share of matching letters a take is reported as unclear
engine = ears = home = None


def load(config):
    global engine, ears, home
    home = Path(config['home'])
    from tools.server.model_manager import ModelManager
    from transformers import pipeline
    engine = ModelManager(mode='tts', device='cuda:0', half=False, compile=False, llama_checkpoint_path=str(home / 'drama'),
                          decoder_checkpoint_path=None, decoder_config_name='modded_dac_vq').tts_inference_engine
    ears = pipeline('automatic-speech-recognition', model=str(home / 'ears'), dtype=torch.float16, device='cuda:0')


def heard(path):
    sound, rate = soundfile.read(path, dtype='float32', always_2d=True)
    return ears({'raw': sound.mean(1), 'sampling_rate': rate}, return_timestamps=True)['text'].strip()


def match(wanted, said):
    """How much of the wanted text was said, from 0 to 1. Delivery cues, speaker tags, spaces and punctuation do not count.

    Letters are compared, not words: some languages write no spaces, and Whisper spells an invented name its own way."""
    plain = [re.sub(r'\W', '', re.sub(r'\[[^\]]*\]|<\|[^|]*\|>', ' ', text.lower())) for text in (wanted, said)]
    return SequenceMatcher(None, *plain, autojunk=False).ratio() if plain[0] else 1.0


def invent(about, seed, target):
    """A new voice from a description, so nobody real is copied. Qwen3-TTS needs other package versions, hence its own environment."""
    for attempt in range(3):
        done = subprocess.run(['uv', 'run', '-q', '--isolated', '--no-project', '--python', '3.12', *DESIGN, 'python', str(HERE / 'invent_voice.py'),
                               str(home / 'design'), about, SAMPLE, str(seed + attempt), str(target)], capture_output=True, text=True)
        if done.returncode:
            raise RuntimeError(f'the voice could not be made: {done.stderr[-600:]}')
        if match(SAMPLE, heard(target)) > 0.9:
            return SAMPLE
    raise RuntimeError('three tries gave no clear voice; describe it differently')


def trimmed(sound, rate):
    """Without the silence before and after, but with a breath of room."""
    loud = numpy.flatnonzero(numpy.abs(sound) > 0.004)
    return sound[max(loud[0] - rate // 20, 0):loud[-1] + rate // 5] if len(loud) else sound


def speak(text, voices, seed, target):
    """The best of up to four takes, with how much of the text it really says."""
    from fish_speech.utils.schema import ServeTTSRequest
    room = int((min(len(text.encode()), 300) / 11 + 4) * FRAMES)  # enough for a slow reading of one 300-byte passage, so silence cannot run on
    best = (-1.0, None)
    for attempt in range(4):
        request = ServeTTSRequest(text=text, references=voices, use_memory_cache='on', temperature=1.0, top_p=0.9, max_new_tokens=room, seed=seed + attempt)
        for part in engine.inference(request):
            if part.code == 'error':
                raise part.error
            if part.code == 'final':
                rate, sound = part.audio
        sound = trimmed(numpy.asarray(sound, dtype='float32'), rate)
        soundfile.write(target, sound, rate)
        score = match(text, heard(target))
        best = max(best, (score, sound), key=lambda one: one[0])
        if score > 0.93:
            break
    soundfile.write(target, best[1], rate)
    return {'match': round(best[0], 2), 'takes': attempt + 1}


def make(job, files, out):
    from fish_speech.utils.schema import ServeReferenceAudio
    want = job['options']
    clips, says = list(files), []
    if not clips:
        clips = [out / 'voice.flac']
        says = [invent(want['voice'], want['seed'], clips[0])]
    for clip in clips[len(says):]:
        says.append(heard(clip))
    voices = [ServeReferenceAudio(audio=clip.read_bytes(), text=text, speaker=i) for i, (clip, text) in enumerate(zip(clips, says))]
    lines = [line.strip() for line in job['prompt'].splitlines() if line.strip()]
    digits = max(3, len(str(len(lines))))  # the order of the names is the order of the lines
    takes = [speak(line, voices, want['seed'], out / f'{i:0{digits}d}.{want["format"]}') for i, line in enumerate(lines, 1)]
    unclear = [i for i, take in enumerate(takes, 1) if take['match'] < CLEAR]
    if len(unclear) == len(lines):
        raise RuntimeError('every line came out unclear, in four takes each; try another voice or simpler lines')
    # A line that may be bad is still handed over, and named: one hard word must not cost the caller all the others.
    return {'lines': len(lines), 'takes': sum(t['takes'] for t in takes), 'worst_match': min(t['match'] for t in takes), **({'listen_to_lines': unclear} if unclear else {})}
