"""Runs one model script inside its own Python: load once, then one job per line on stdin and one answer per line on stdout."""
import importlib
import json
import os
import sys
import traceback
from pathlib import Path


def main(name, settings):
    talk = os.fdopen(os.dup(1), 'w', buffering=1, encoding='utf-8')
    os.dup2(2, 1)  # whatever the model prints goes to the log; answers have a line of their own
    try:
        script = importlib.import_module(name)
        script.load(json.loads(Path(settings).read_text(encoding='utf-8')))
        talk.write('{}\n')
    except BaseException as exc:
        traceback.print_exc()
        talk.write(json.dumps({'error': f'{type(exc).__name__}: {exc}'[-1500:]}) + '\n')
        return
    for line in sys.stdin:
        ask = json.loads(line)
        try:
            answer = script.make(ask['job'], sorted(Path(ask['inputs']).iterdir()), Path(ask['out'])) or {}
        except Exception as exc:
            traceback.print_exc()
            answer = {'error': f'{type(exc).__name__}: {exc}'[-1500:]}
        talk.write(json.dumps(answer) + '\n')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
