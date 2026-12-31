"""What is checked when a job is handed in. Past this point every mistake costs a machine start before anybody finds out."""
from __future__ import annotations

import csv
import io
import json
import math
import re
import secrets
import tempfile
from pathlib import Path

from . import entries

FILES = {'picture': 'picture', 'video': 'picture', '3d': 'picture', 'voice': 'sound', 'text': 'text'}  # what each type takes as input
NAMED = {'_IMAGE': 'picture', '_AUDIO': 'sound'}  # or, when a workflow has names of its own for its files, what the name says
STARTS = {
    'picture': (b'\x89PNG', b'\xff\xd8\xff', b'GIF8', b'BM', b'II*\0', b'MM\0*'),
    'sound': (b'ID3', b'\xff\xfb', b'\xff\xfa', b'\xff\xf3', b'\xff\xf2', b'fLaC', b'OggS'),
}
MADE = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.mp4', '.webm', '.mov', '.wav', '.mp3', '.flac', '.ogg', '.glb', '.gltf', '.jsonl', '.txt', '.json'}


def check(model, entry, prompt, files, out, given, name):
    """Everything about a job that can be known to be wrong now. Returns its options, folder and name, ready to use."""
    low, high = entries.takes(entry)
    if not low <= len(files) <= high:
        raise ValueError(f'{model} takes {low if low == high else f"{low} to {high}"} input files, got {len(files)}')
    if not prompt.strip() and (entry.get('needs_prompt', True) or not files):
        raise ValueError(f'{entry["type"]} needs a prompt')
    try:
        prompt.encode()
    except UnicodeEncodeError:
        raise ValueError('the prompt holds a broken character (half of an emoji)') from None
    for path, own in zip(files, entry.get('input_names') or [''] * high):
        look(path, NAMED.get(own[-6:], 'any') if own else entry.get('files') or FILES.get(entry['type']))
    for path in entries.workflows(entry):
        if path.is_absolute() and not path.is_file():
            raise ValueError(f'the workflow of {model} is not there any more: {path}')
    options = options_for(model, entry, given or {})
    letters = len(prompt) + sum(len(v) for v in options.values() if isinstance(v, str))
    if letters > entry.get('longest', letters):
        raise ValueError(f'{model} reads at most {entry["longest"]} characters of prompt and options together, this is {letters}')
    return options, folder_for(out), name_for(name)


def look(path, kind):
    """Is this file what the model takes? Only its first bytes are read, or all of it when it holds the questions of a batch."""
    if not path.is_file():
        raise ValueError(f'input file not found: {path}')
    if not path.stat().st_size:
        raise ValueError(f'{path} is empty')
    if kind in STARTS:
        with open(path, 'rb') as handle:
            head = handle.read(16)
        inside = head[8:12] if head[:4] == b'RIFF' else b''
        if not head.startswith(STARTS[kind]) and inside != {'picture': b'WEBP', 'sound': b'WAVE'}[kind]:
            raise ValueError(f'{path} is not a {kind} file this can read')
    if kind == 'text':
        try:
            text = path.read_bytes().decode('utf-8-sig')
        except UnicodeDecodeError:
            raise ValueError(f'{path} is not a text file in UTF-8') from None
        rows(path, text)


def rows(path, text):
    """A .jsonl or .csv is a list of questions. One broken line is said now, with its number."""
    if path.suffix.lower() == '.jsonl':
        for number, line in enumerate(text.split('\n'), 1):
            try:
                json.loads(line or '0')
            except ValueError as exc:
                raise ValueError(f'{path}, line {number} is not JSON: {exc}') from None
    if path.suffix.lower() == '.csv' and not any(True for _ in csv.DictReader(io.StringIO(text, newline=''))):
        raise ValueError(f'{path} needs a line with column names and at least one row')


def folder_for(out):
    folder = Path(out).expanduser().resolve()
    if folder.suffix.lower() in MADE and not folder.is_dir():
        raise ValueError(f'out is the folder for the results, not a file: {folder}. Use name for the name of the file')
    try:
        folder.mkdir(parents=True, exist_ok=True)
        tempfile.TemporaryFile(dir=folder).close()
    except OSError as exc:
        raise ValueError(f'nothing can be saved in {folder}: {exc.strerror}') from None
    return folder


def name_for(name):
    name = name or ''
    if Path(name).suffix.lower() in MADE:
        name = name[:-len(Path(name).suffix)]  # the ending comes from what is made
    if name and (not re.fullmatch(r'[\w][\w .-]{0,80}', name) or len(name.encode()) > 200):
        raise ValueError('name may only hold letters, numbers, spaces, dots, dashes and underscores')
    return name


def options_for(name, entry, given):
    """Lay the caller's options over the entry's defaults. An option the model does not know is an error that lists the real ones."""
    known = entry.get('options') or {}
    unknown = sorted(set(given) - set(known))
    if unknown:
        raise ValueError(f'{name} has no option {", ".join(unknown)}. Options: {", ".join(f"{k}={v}" for k, v in known.items()) or "none"}')
    given = {key: value for key, value in given.items() if value is not None}
    out = {**known, **{key: value_for(name, key, value, known[key], key in entry.get('json', ())) for key, value in given.items()}}
    for key, (low, high) in {**({'seed': (-1, 2 ** 32 - 1)} if 'seed' in known else {}), **(entry.get('limits') or {})}.items():
        if key in given and not low <= out[key] <= high:
            raise ValueError(f'{name}: {key} must be between {low} and {high}, not {out[key]}')
    for key, allowed in (entry.get('choices') or {}).items():
        if key in out and out[key] not in allowed:
            raise ValueError(f'{name}: {key} must be one of {", ".join(map(str, allowed))}, not {out[key]}')
    if out.get('seed') == -1:  # -1 asks for a new result each time; the number used goes into the receipt
        out['seed'] = secrets.randbelow(2 ** 31)
    return out


def value_for(name, key, value, base, is_json):
    """One option as the kind of value its default is."""
    try:
        if isinstance(base, bool):
            return value if isinstance(value, bool) else str(value).lower() in ('1', 'true', 'yes', 'on')
        if isinstance(base, int):
            if float(value) != int(value):
                raise ValueError
            return int(value)
        if isinstance(base, float):
            if not math.isfinite(float(value)):
                raise ValueError
            return float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f'{name}: option {key} must be a {"whole " if isinstance(base, int) else ""}number, like {base}') from None
    if is_json and value != '':
        try:
            doc = json.loads(value) if isinstance(value, str) else value
        except ValueError as exc:
            raise ValueError(f'{name}: option {key} is not valid JSON: {exc}') from None
        if not isinstance(doc, dict):
            raise ValueError(f'{name}: option {key} must be a JSON object')
        return json.dumps(doc, ensure_ascii=False)
    if isinstance(value, (dict, list)):
        raise ValueError(f'{name}: option {key} must be text')
    return str(value)
