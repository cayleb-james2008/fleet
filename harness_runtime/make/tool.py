"""The one agent tool, `make`. It never blocks for long: a job that needs minutes comes back with its id to ask about again."""
from __future__ import annotations

from pathlib import Path

from .entries import KINDS

WAIT_S = 45  # agent apps give up on a tool call after about a minute
TEXT = {'type': 'string', 'minLength': 1, 'maxLength': 32768}
SHORT = {'type': 'string', 'minLength': 1, 'maxLength': 4096}
SCHEMA = {
    'type': {'type': 'string', 'enum': list(KINDS), 'description': 'What to make. ' + ' '.join(f'{k}: {v}' for k, v in KINDS.items())},
    'prompt': {**TEXT, 'description': 'What it should be. For voice: the words to say. For 3d and text it may be left out.'},
    'inputs': {'type': 'array', 'items': SHORT, 'description': 'Full paths of input files: pictures to edit or copy the style of, the first frame of a '
                                                               'video, a voice sample, the picture for a 3D model, or the prompts file for text.'},
    'out': {**SHORT, 'description': 'Full path of the folder to save results in. Made if missing; nothing in it is overwritten.'},
    'name': {**SHORT, 'description': 'File name for the result, without the ending.'},
    'options': {'type': 'object', 'description': 'Only what should differ from the defaults, like {"width": 768, "seconds": 6, "seed": 7}. '
                                                 'Call make with no arguments to see every option.'},
    'model': {**SHORT, 'description': 'Only to insist on one model. The job then waits for it; without this, the next best model steps in when no GPU is free for the first.'},
    'job': {**SHORT, 'description': 'The id of a job handed in earlier, given alone, to wait for it and get its files.'},
}
ABOUT = ('Make a picture (or edit and restyle one), a video, music, a sound effect, a voice line, a 3D model, or answers to a file of LLM prompts, '
         'with open models on Google Colab GPUs, and get the files back. Needs type, prompt and out. Returns the file paths, or a job id when it needs '
         'longer than a minute: then call again with only job. Hand in several jobs of one type together: they share one machine.')


def run(root, args):
    from . import api  # needs file locks that Windows lacks; the other tools must still load there
    if args.get('job'):
        extra = sorted(set(args) - {'job'})
        if extra:
            raise ValueError(f'give job alone, without {", ".join(extra)}')
        return api.report(api.wait(root, args['job'], WAIT_S))
    if not args:
        return api.overview(root)
    if not args.get('type') and not args.get('model'):
        raise ValueError(f'type is needed: one of {", ".join(KINDS)}')
    if not args.get('out'):
        raise ValueError('out is needed: the full path of the folder to save results in')
    for path in [args['out'], *args.get('inputs', [])]:
        if not Path(path).expanduser().is_absolute():
            raise ValueError(f'use full paths, not {path}')
    job = api.submit(root, args.get('type'), args.get('prompt', ''), args.get('inputs', []), args['out'], args.get('options'), args.get('model'), args.get('name'))
    return api.report(api.wait(root, job['id'], WAIT_S))
