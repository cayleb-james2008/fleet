"""The model list. One model is one small entry in models.json; the owner's private entries live in <state>/make/models.json."""
from __future__ import annotations

import json
import secrets
from pathlib import Path

HERE = Path(__file__).resolve().parent
KINDS = {
    'picture': 'Make a new picture, or edit and restyle up to a few input pictures.',
    'video': 'Turn a prompt, optionally with a first (and last) frame, into a short video clip.',
    'music': 'Make a song or instrumental from a style description, with optional lyrics.',
    'sound': 'Make a sound effect from a description.',
    'voice': 'Speak lines, in a voice you describe or the voice of a sample clip; each line of the prompt becomes its own file.',
    '3d': 'Turn one picture of an object into a textured 3D model (GLB).',
    'text': 'Answer one prompt or a file of them with an open LLM (batch only).',
}
# Memory in GB that a model can really use on each Colab card. A100 is 40 or 80 at random, so plan for 40.
GPUS = {'G4': 94, 'H100': 79, 'A100': 39, 'L4': 22, 'T4': 15}
ORDER = ('G4', 'A100', 'L4', 'T4', 'H100')  # H100 last: it costs twice as much an hour as a G4
REQUIRED = {'type': str, 'title': str, 'license': str, 'engine': str, 'vram_gb': (int, float)}


def _read(path):
    try:
        doc = json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    except ValueError as exc:
        raise ValueError(f'{path} is not valid JSON: {exc}') from None
    if not isinstance(doc, dict):
        raise ValueError(f'{path} must hold one JSON object')
    return doc


def load(root):
    """Return {'defaults': {type: model}, 'models': {name: entry}, 'settings': {...}} with the private file laid over the shipped one."""
    shipped, private = _read(HERE / 'models.json'), _read(Path(root) / 'make' / 'models.json')
    models = {**shipped.get('models', {})}
    for name, entry in private.get('models', {}).items():
        models[name] = {**models.get(name, {}), **entry}
    for name, entry in models.items():
        check(name, entry)
    defaults = {**shipped.get('defaults', {}), **private.get('defaults', {})}
    for kind, names in defaults.items():
        defaults[kind] = names = [names] if isinstance(names, str) else list(names)
        for name in names:
            if kind not in KINDS or name not in models or models[name]['type'] != kind:
                raise ValueError(f'the default for {kind!r} must name a {kind} model in models.json, not {name!r}')
    return {'defaults': defaults, 'models': models, 'settings': {**shipped.get('settings', {}), **private.get('settings', {})}}


def check(name, entry):
    if not isinstance(entry, dict):
        raise ValueError(f'model {name!r} must be an object')
    for key, kind in REQUIRED.items():
        if not isinstance(entry.get(key), kind) or isinstance(entry.get(key), bool):
            raise ValueError(f'model {name!r} needs {key!r}')
    if entry['type'] not in KINDS:
        raise ValueError(f'model {name!r}: type must be one of {", ".join(KINDS)}')
    unknown = set(entry.get('gpus') or ()) - set(GPUS)
    if unknown:
        raise ValueError(f'model {name!r}: unknown GPU {", ".join(sorted(unknown))}')


def takes(entry):
    """How many input files a model takes, as [fewest, most]."""
    return entry.get('inputs', [0, 0])


def pick(book, kind=None, model=None, files=None, given=()):
    """The entry for a job: the named model, or the first default of its type that takes this many files and knows these options."""
    if model:
        if model not in book['models']:
            raise ValueError(f'no model called {model!r}. Models: {", ".join(sorted(book["models"]))}')
        entry = book['models'][model]
        if kind and entry['type'] != kind:
            raise ValueError(f'{model} makes {entry["type"]}, not {kind}')
        return model, entry
    if kind not in KINDS:
        raise ValueError(f'type must be one of {", ".join(KINDS)}')
    names = book['defaults'].get(kind)
    if not names:
        raise ValueError(f'no model is set up for {kind} yet')
    fits = [n for n in names if files is None or takes(book['models'][n])[0] <= files <= takes(book['models'][n])[1]] or names
    name = next((n for n in fits if set(given) <= set(book['models'][n].get('options') or {})), fits[0])
    return name, book['models'][name]


def fitted(entry, memory_gb):
    """The entry as it runs on a card with this much memory: as written, else with its lighter files. None when neither fits."""
    if memory_gb >= entry['vram_gb']:
        return entry
    light = entry.get('lighter')
    if not light or memory_gb < light['vram_gb']:
        return None
    return {**entry, **light, 'fill': {**entry.get('fill', {}), **light.get('fill', {})}}


def gpus_for(entry):
    """Colab cards to ask for, best first: the big one, then smaller ones the model fits on."""
    return [gpu for gpu in entry.get('gpus', ORDER) if fitted(entry, GPUS[gpu])]


def options_for(name, entry, given):
    """Lay the caller's options over the entry's defaults. An option the model does not know is an error that lists the real ones."""
    known = entry.get('options') or {}
    unknown = sorted(set(given) - set(known))
    if unknown:
        raise ValueError(f'{name} has no option {", ".join(unknown)}. Options: {", ".join(f"{k}={v}" for k, v in known.items()) or "none"}')
    out = dict(known)
    for key, value in given.items():
        base = known[key]
        try:
            if isinstance(base, bool):
                out[key] = value if isinstance(value, bool) else str(value).lower() in ('1', 'true', 'yes', 'on')
            elif isinstance(base, int):
                out[key] = int(value)
                if float(value) != out[key]:
                    raise ValueError
            elif isinstance(base, float):
                out[key] = float(value)
            else:
                out[key] = str(value)
        except (TypeError, ValueError):
            raise ValueError(f'{name}: option {key} must be a {"whole " if isinstance(base, int) else ""}number, like {base}') from None
    for key, (low, high) in (entry.get('limits') or {}).items():
        if key in given and not low <= out[key] <= high:
            raise ValueError(f'{name}: {key} must be between {low} and {high}, not {out[key]}')
    for key, allowed in (entry.get('choices') or {}).items():
        if out[key] not in allowed:
            raise ValueError(f'{name}: {key} must be one of {", ".join(map(str, allowed))}, not {out[key]}')
    if out.get('seed') == -1:  # -1 asks for a new result each time; the number used goes into the receipt
        out['seed'] = secrets.randbelow(2 ** 31)
    return out
