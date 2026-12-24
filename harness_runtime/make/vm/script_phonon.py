"""Phonon 31M: quick, clean speech on an ordinary processor, in one of 42 ready voices. It cannot act."""
import ptts

speaker = None


def load(config):
    global speaker
    ptts.set_num_threads(4)
    speaker = ptts.TTS(config['model'], lang='en', quant='q8', voice_catalog=config['voices'])


def make(job, files, out):
    lines = [line.strip() for line in job['prompt'].splitlines() if line.strip()]
    for i, line in enumerate(lines, 1):
        speaker.save(str(out / f'{i:03d}.wav'), line, voice=job['options']['voice'])
    return {'lines': len(lines)}
