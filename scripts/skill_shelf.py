"""What the skill shelf holds and how a skill gets its place there: `<vault>/skills.json` and ~/.skill-library/packs.
See skill_add.py."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves this folder off the path
from skill_catalog import skill_path  # noqa: E402
from skill_repo import Stop  # noqa: E402
from harness_runtime.core import vault_root  # noqa: E402

PACKS = '~/.skill-library/packs'


def save(catalog: dict) -> None:
    path = (vault_root() / 'skills.json').resolve()
    partial = path.with_name(path.name + '.partial')
    partial.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(partial, path)


def same_repo(a: str, b: str) -> bool:
    return a.rstrip('/').removesuffix('.git') == b.rstrip('/').removesuffix('.git')


def inside(folder: str, other: str) -> bool:
    """Is this folder of a repo the other one, or below it? '' is the whole repo."""
    return not other or folder == other or folder.startswith(other + '/')


def of_pack(category: dict, pack: str) -> bool:
    refs = category.get('read') or []
    return bool(refs) and all(r == f'library:{pack}' or r.startswith(f'library:{pack}/') for r in refs)


def enter(catalog: dict, cid: str, name: str, ref: str, words: list[str] | None) -> bool:
    """List one skill, or update it. Its words: those given, else those it has, else its own name (then True)."""
    categories = catalog['categories']
    category = next((c for c in categories if c['id'] == cid), None)
    if category is None:
        category = {'id': cid, 'name': name}
        categories.append(category)
    own_name = r'\b' + r'[\s_-]+'.join(name.split('-')) + r'\b'
    category['read'] = [ref]
    category['when'] = words or category.get('when') or [own_name]
    return category['when'] == [own_name]


def claim(pack: str, repo: str, where: str, to: str, catalog: dict, own: bool = False) -> dict | None:
    """The pack's old source, if it is this very folder of this repo. Stops when the name or its folder is taken."""
    if not re.fullmatch(r'[a-z0-9][a-z0-9._-]*', pack):
        raise Stop(f'{pack!r} is no pack name; pass --id with small letters, digits and dashes')
    target = Path(to).expanduser()
    old = next((s for s in catalog['sources'] if s.get('id') == pack), None)
    if old and (own or not (same_repo(old.get('repo', ''), repo) and Path(old.get('to', '')).expanduser() == target)):
        raise Stop(f'the source {pack} is already something else; pick another name with --id')
    if old and (old.get('path') or '') != where:
        raise Stop(f'the pack {pack} holds {old.get("path") or "the whole repo"}, not {where or "the whole repo"}; '
                   'pick another name with --id')
    known = old or (own and any(of_pack(c, pack) for c in catalog['categories']))
    if not known and target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise Stop(f'{to} already holds something that did not come from here; pick another name with --id')
    return old


def _ref(catalog: dict, folder: Path) -> str:
    """How the list names a skill folder, `library:my-pack/canvas`; '' when it is under no root or has no skill."""
    best = ('', 0)
    for root, where in catalog['roots'].items():
        base = Path(where).expanduser()
        if folder.is_relative_to(base) and len(base.parts) > best[1]:
            best = (f'{root}:{folder.relative_to(base).as_posix()}', len(base.parts))
    return best[0] if best[0] and skill_path(catalog, best[0]).is_file() else ''


def already_there(catalog: dict, others: list[dict], where: str, folders: dict[str, str], patterns: dict[str, list[str]]) -> list[str]:
    """What other packs hold of this repo folder; empty when they hold nothing. Skills there get the words given."""
    there = [s for s in others if inside(where, s.get('path') or '') or inside(s.get('path') or '', where)]
    if not there:
        return []
    called = {ref for c in catalog['categories'] for ref in c.get('read') or []}
    missing: dict[str, str] = {}
    entered, silent = [], []
    for name, folder in folders.items():
        holder = next((s for s in there if inside(folder, s.get('path') or '')), None)
        if not holder:
            missing[name] = folder
            continue
        ref = _ref(catalog, Path(holder['to']).expanduser() / folder[len(holder.get('path') or ''):].strip('/'))
        if ref and name in patterns:
            cid = next((c['id'] for c in catalog['categories'] if c.get('read') == [ref]), f'{holder["id"]}-{name}')
            enter(catalog, cid, name, ref, patterns[name])
            holder['for'] = [*(i for i in holder.get('for') or [] if i != cid), cid]
            entered.append(cid)
        elif ref and ref not in called:
            silent.append(name)
    lines = ['already on the shelf from this repo: ' + ', '.join(f'{s["id"]} ({s.get("path") or "all of it"})' for s in there)]
    if entered:
        save(catalog)
        lines += [f'called by your words from now on: {", ".join(entered)}', *clashes(set(entered))]
    if silent:
        lines.append(f'there, but no request calls them yet: {", ".join(silent)}. Give one its words: --when SKILL=REGEX')
    if missing:
        lines.append(f'not there yet: {", ".join(missing)}. Add one with its folder: --path {next(iter(missing.values()))}')
    return lines if entered else [*lines, 'nothing was changed']


def clashes(ids: set[str]) -> list[str]:
    """Words that call one of these categories and an older one too."""
    from env_audit import _audit_catalog  # only here: a large module
    found, _ = _audit_catalog(vault_root() / 'skills.json', Path(__file__).resolve().parents[1] / 'skills')
    words: dict[str, set[str]] = {}
    for clash in found:
        if clash['type'] in ('duplicate_pattern', 'overlapping_pattern') and ids & set(clash['categories']):
            words.setdefault(clash.get('token') or clash['pattern'], set()).update(set(clash['categories']) - ids)
    lines = [f'clash: "{word}" also calls {", ".join(sorted(others))}' for word, others in sorted(words.items()) if others]
    if lines:
        lines = [*lines[:6], *([f'clash: and {len(lines) - 6} more'] if len(lines) > 6 else []),
                 'Only the strongest are read, the others are named in one line: narrow your words with --when.']
    return lines
