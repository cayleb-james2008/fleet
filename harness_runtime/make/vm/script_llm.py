"""A batch of questions through a language model, all at once. Only this machine can reach the model, and it ends with the batch.

The prompt alone is one question. With files, every row of a .jsonl or .csv is a question and any other text file is one question;
the prompt goes in front of each. Answers come back in the same order.
"""
from __future__ import annotations

import csv
import io
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

settings, address, server, validate = {}, '', None, None


def load(config):
    global settings, address, server, validate
    from jsonschema import validate
    settings = config
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    address = f'http://127.0.0.1:{port}'
    command = config.get('server') or [str(Path(sys.executable).with_name('vllm')), 'serve', '{home}', '--served-model-name', 'model']
    server = subprocess.Popen([*(part.replace('{home}', config['home']) for part in command), '--host', '127.0.0.1', '--port', str(port), *config['serve']])
    while server.poll() is None:
        try:
            urllib.request.urlopen(f'{address}/health', timeout=5).read()
            return
        except OSError:
            time.sleep(1)
    raise RuntimeError('the server stopped while loading the model; its last lines are in the log')


def questions(prompt, files, called=None):
    """[(what identifies the question in the answer file, the text to ask)]. `called` holds the names the files came with."""
    asks = []
    for path, name in zip(files, called or [path.name for path in files]):
        text = path.read_bytes().decode('utf-8-sig')  # as written: read_text would turn the line breaks inside a cell into others
        if path.suffix == '.jsonl':
            rows = [json.loads(line) for line in text.split('\n') if line.strip()]  # splitlines() also cuts at characters JSON allows inside a text
        elif path.suffix == '.csv':
            rows = list(csv.DictReader(io.StringIO(text, newline='')))
        else:
            asks.append(({'file': name}, text))
            continue
        for row in rows:
            row = row if isinstance(row, dict) else {'prompt': row if isinstance(row, str) else json.dumps(row, ensure_ascii=False)}
            asks.append((row, str(row['prompt']) if 'prompt' in row else json.dumps(row, ensure_ascii=False)))
    if not files:
        return [({}, prompt)]
    return [(row, f'{prompt}\n\n{text}' if prompt else text) for row, text in asks]


def ask(text, options, seed):
    """One answer. With a schema the answer must be JSON that fits it, and gets three tries. One that ran out of room is not tried again."""
    schema = json.loads(options['schema']) if options.get('schema') else None
    body = {'model': 'model', 'messages': [{'role': 'user', 'content': text}], 'max_tokens': options['max_tokens'],
            'temperature': options['temperature'], 'reasoning_effort': options['effort'], **settings.get('ask', {})}
    if schema:
        body['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'answer', 'schema': schema, 'strict': True}}
    wrong = ''
    for attempt in range(3):
        request = urllib.request.Request(f'{address}/v1/chat/completions', data=json.dumps({**body, 'seed': seed + attempt}).encode(),
                                         headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=7200) as reply:
                choice = json.load(reply)['choices'][0]
        except urllib.error.HTTPError as exc:
            return {'answer': None, 'error': exc.read().decode(errors='replace')[:400]}
        except (OSError, ValueError) as exc:  # one cut connection must not cost the whole batch
            wrong = f'the model gave no answer ({type(exc).__name__}: {exc})'
            time.sleep(1 if server and server.poll() is None else 0)
            continue
        said, full = (choice['message'].get('content') or '').strip(), choice['finish_reason'] == 'length'
        if full and (schema or not said):
            return {'answer': None, 'error': f'no answer within {options["max_tokens"]} tokens; raise max_tokens or lower effort'}
        if not said:
            wrong = 'the model gave an empty answer'
        elif not schema:
            return {'answer': said, **({'cut_short': True} if full else {})}
        else:
            try:
                value = json.loads(said)
                validate(value, schema)
                return {'answer': value}
            except Exception as exc:
                wrong = f'the answer does not fit the schema: {str(exc).splitlines()[0][:200]}'
    return {'answer': None, 'error': wrong}


def make(job, files, out):
    options = job['options']
    asks = questions(job['prompt'], files, job.get('called'))
    said = [None] * len(asks)

    def go(numbers):
        with ThreadPoolExecutor(settings.get('at_once', 32)) as pool:
            for i, one in zip(numbers, pool.map(lambda i: ask(asks[i][1], options, options['seed'] + 3 * i), numbers)):
                said[i] = one
    go(range(len(asks)))
    if server and server.poll() is not None:  # the model fell over on the way; what it had not answered gets a second chance
        load(settings)
        go([i for i, one in enumerate(said) if one['answer'] is None])
    failed = [one['error'] for one in said if one['answer'] is None]
    if len(failed) == len(said):
        raise RuntimeError(f'no question was answered: {failed[0]}')
    if not files:
        whole = said[0]['answer']
        name, text = ('answer.txt', whole) if isinstance(whole, str) else ('answer.json', json.dumps(whole, ensure_ascii=False, indent=1))
        (out / name).write_text(text + '\n', encoding='utf-8')
    else:
        # A row that brought an "answer" of its own keeps it, as "answer_given".
        lines = [json.dumps({**{f'{k}_given' if k in one else k: v for k, v in row.items()}, **one}, ensure_ascii=False) for (row, _), one in zip(asks, said)]
        (out / 'answers.jsonl').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return {'questions': len(said), 'unanswered': len(failed)}
