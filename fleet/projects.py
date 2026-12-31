"""Which project the user means, from the words they use for it.

Notes are `<vault>/projects/*.md`. In a note's head, `aka:` holds what the user calls it, `kind: tool` marks what they make other
things with (a game made with a tool is about the game), and `  - ~/path` lines name its folders."""
import math, re
from pathlib import Path
from .store import read

GENERIC = {'game', 'app', 'site', 'next game', 'main', 'web', 'desktop', 'project', 'handoff', 'vault', 'shared workflows', 'opencode plugin'}
ASLEEP = ('archived', 'scrapped', 'parked', 'done')


# what an app writes in front of the user's words when they type a /command, and tools named as tools
WRAPPER = re.compile(r'''^\s*(?:load|read|use) .{0,400}?(?:arguments|this prompt):|(?<!\S)/[a-z][\w-]*|[`'"]?[\w-]+[`'"]? (?:skill|plugin|command|sub ?agent)s?\b''', re.S)


def flat(text): return re.sub(r'[^a-z0-9]+', ' ', text.lower()).strip()
def head(path): return read(path)[:2500].split('\n---', 1)[0]
def folders(path): return [Path(x).expanduser() for x in re.findall(r'(?m)^\s+- (~?/\S+)$', head(path))]


def names(path):
    """(what this project is called, how much a mention weighs)"""
    top = head(path); get = lambda key: (re.findall(rf'(?m)^{key}:\s*(.+)$', top) or [''])[0]
    out = {path.stem, get('name')} | set(re.split(r'[,\[\]]', get('aka'))) | {f.name for f in folders(path)}
    parts = path.stem.split('-')
    if len(parts) > 3: out.add(''.join(w[:1] for w in parts))
    weight = (.35 if get('kind') == 'tool' else 1) * (.7 if get('status') in ASLEEP else 1)
    said = (re.sub(r'^(?:the|my|our|a|an) (?=\S+ )', '', k) for k in map(flat, out))  # "the egg game" is also "my egg game"
    return {k for k in said if len(k) > 2 and k not in GENERIC}, weight


def find_projects(vault, text, cwd=None, most=2):
    """The projects named in the text, the main one first; else the one whose folder this is."""
    said = ' ' + flat(WRAPPER.sub(' ', text.lower())) + ' '; found = []
    notes = {p: names(p) for p in sorted((vault / 'projects').glob('*.md'))}; own = {flat(p.stem): p for p in notes}
    for p, (keys, weight) in notes.items():
        best = 0
        for k in keys:
            n = said.count(f' {k} ') + said.count(f' {k}s ')
            if n and own.get(k, p) == p:  # an overview that lists other projects does not own their names
                early = 1.3 if said.index(f' {k}') < 160 else 1
                best = max(best, weight * early * (1 + .5 * math.log(n)) * (1 + .1 * k.count(' ')))
        if best: found.append((best, p.stat().st_mtime, p))
    close = [p for s, _, p in sorted(found, reverse=True) if s > .3 * max(found)[0]]
    if found: return close[:most] if len(close) < 5 else []  # a list of everything is about none of them
    return [p for p, (keys, _) in notes.items() if cwd and any(flat(x) in keys and own.get(flat(x), p) == p for x in Path(cwd).parts[3:])][:1]