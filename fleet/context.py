"""What a chat needs for the request the user just typed, and nothing else: the project with its note and open run page, and their
rules for that kind of work. Nothing is said twice in one chat."""
import re
from pathlib import Path
from .projects import find_projects, folders
from .store import HOME, read, short, vault_root

SMALL_TALK = re.compile(r"\W*(?:(?:ok(?:ay)?|yes|yep|yeah|no|nope|sure|thanks?|thank you|ty|continue|go(?: on| ahead)?|keep going|proceed|do it|perfect|nice|great|cool|good|lmk|please|pls|bro|man)\W*){1,5}", re.I)


def topics(vault, text, place):
    """(name, rules) of each `<vault>/rules/*.md` whose first line `when: <words> | <folders>` fits the request or the place."""
    for f in sorted((vault / 'rules').glob('*.md')):
        page = read(f); m = re.match(r'when: (.*?)(?: \| (.*))?\n', page)
        if not m: continue
        try: fits = re.search(rf'\b(?:{m[1]})\b', text, re.I) or (m[2] and re.search(m[2], place))
        except re.error: continue
        if fits: yield f.stem, page[m.end():].strip()


def open_run(vault, slug):
    """The newest run page of this project that is still open."""
    for p in sorted((vault / 'runs').glob(f'*{slug}*.md'), key=lambda p: -p.stat().st_mtime)[:6]:
        if re.search(r'(?m)^State: open', read(p)[:4000]): return p


def note(text, cwd, skip=(), vault=None):
    """(what to tell the chat, the keys of what it covers, folders of the projects meant)"""
    vault = Path(vault or vault_root()); cwd = Path(cwd)
    if not vault.is_dir() or SMALL_TALK.fullmatch(text): return '', [], []
    projects = find_projects(vault, text, None if cwd in (HOME, HOME / 'Desktop') else cwd); parts, keys = [], []
    for n, p in enumerate(projects):
        run = open_run(vault, p.stem); key = f'project:{p.stem}:{run.stem if run else ""}'
        if key in skip: continue
        said = f'Project: {p.stem}. Read its note first' if not n else f'They also name {p.stem}, its note'
        parts.append(f'{said}: {short(p)}' + (f'. A run is open; its page outranks the note: {short(run)}' if run else '')); keys.append(key)
    for name, rules in topics(vault, text, f"{cwd} {' '.join(p.stem for p in projects[:1])}"):
        if f'topic:{name}' not in skip: parts.append(rules); keys.append(f'topic:{name}')
    return '\n\n'.join(parts), keys, [f for p in projects for f in folders(p)[:1]]


def main(argv):
    print(note(' '.join(argv), HOME)[0] or '(nothing to add)')
