"""Phonon 31M: quick, clean speech on an ordinary processor, in one of 42 ready voices. It cannot act, so it leaves cues like [laughs] out."""
import re

import ptts

speaker = None


def load(config):
    global speaker
    ptts.set_num_threads(4)
    speaker = ptts.TTS(config['model'], lang='en', quant='q8', voice_catalog=config['voices'])


def make(job, files, out):
    lines = [line for line in job['prompt'].splitlines() if line.strip()]
    digits, empty = max(3, len(str(len(lines)))), []  # the order of the names is the order of the lines
    for i, line in enumerate(lines, 1):
        words = ' '.join(re.sub(r'\[[^\]]*\]|<\|[^|]*\|>|</?\w+>', ' ', line).split())
        if words:
            speaker.save(str(out / f'{i:0{digits}d}.wav'), words, voice=job['options']['speaker'])
        else:
            empty.append(i)
    return {'lines': len(lines) - len(empty), **({'lines_without_words': empty} if empty else {})}
