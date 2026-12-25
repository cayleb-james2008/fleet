#!/usr/bin/env python3
"""`fleet skills --add REPO`: put a skill or pack the owner sent on the shelf, once, screened, with its price.

The repo is cloned shallow into a temporary folder and nothing from it is run. Its skills become one update source
and one category each in `<vault>/skills.json`; the files arrive through the same fetch and screen as `--refresh`.
The shelf is in no app's skill list, so a pack costs nothing until a request matches it.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves this folder off the path
from skill_catalog import load_catalog  # noqa: E402
from skill_repo import Stop, inspect, plain, slug, why_no_clone  # noqa: E402
from skill_sources import _git, _record, refresh  # noqa: E402
from harness_runtime.core import vault_root  # noqa: E402

SHELF = '~/.skill-library/packs'
CHARS_PER_TOKEN = 3.6
COMMON_NAMES = ('skills', 'agent-skills', 'claude-skills')  # what half of all skill repos are called


def _same_repo(a: str, b: str) -> bool:
    return a.rstrip('/').removesuffix('.git') == b.rstrip('/').removesuffix('.git')


def _patterns(whens: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for item in whens:
        name, equals, pattern = item.partition('=')
        if not equals or not pattern:
            raise Stop(f'--when wants SKILL=REGEX, not {item}')
        try:
            re.compile(pattern)
        except re.error as exc:
            raise Stop(f'bad pattern {pattern!r}: {exc}') from exc
        out.setdefault(slug(name), []).append(pattern)
    return out


def _mine(category: dict, pack: str) -> bool:
    refs = category.get('read') or []
    return bool(refs) and all(r == f'library:{pack}' or r.startswith(f'library:{pack}/') for r in refs)


def _inside(folder: str, other: str) -> bool:
    """Is this folder of a repo the other one, or below it? '' is the whole repo."""
    return not other or folder == other or folder.startswith(other + '/')


def _pack_name(repo: str, folder: str) -> str:
    """The repo's name, with its owner's when that says nothing, and the folder's when only a part is taken."""
    parts = [p.removesuffix('.git') for p in re.split(r'[/:]', repo) if p]
    name = '-'.join(parts[-2:]) if parts[-1].lower() in COMMON_NAMES and len(parts) > 2 else parts[-1]
    part = Path(folder).name
    return slug(f'{name}-{part}' if part and part not in COMMON_NAMES else name)


def _already_there(others: list[dict], where: str, folders: dict[str, str]) -> list[str]:
    """What the shelf holds of this repo folder in other packs, and what it does not; empty when it holds nothing."""
    there = [s for s in others if _inside(where, s.get('path') or '') or _inside(s.get('path') or '', where)]
    if not there:
        return []
    missing = {name: folder for name, folder in folders.items()
               if not any(_inside(folder, s.get('path') or '') for s in there)}
    lines = ['already on the shelf from this repo: ' + ', '.join(f'{s["id"]} ({s.get("path") or "all of it"})' for s in there)]
    if missing:
        lines.append(f'not there yet: {", ".join(missing)}. Add one with its folder: --path {next(iter(missing.values()))}')
    return [*lines, 'nothing was changed']


def _clashes(ids: set[str]) -> list[str]:
    """Words that now call one of these categories and an older one too: a request reads only a few, so one loses."""
    from env_audit import _audit_catalog  # only here: a large module
    found, _ = _audit_catalog(vault_root() / 'skills.json', Path(__file__).resolve().parents[1] / 'skills')
    words: dict[str, set[str]] = {}
    for clash in found:
        if clash['type'] in ('duplicate_pattern', 'overlapping_pattern') and ids & set(clash['categories']):
            words.setdefault(clash.get('token') or clash['pattern'], set()).update(set(clash['categories']) - ids)
    lines = [f'clash: "{word}" also calls {", ".join(sorted(others))}' for word, others in sorted(words.items()) if others]
    if lines:
        lines = [*lines[:6], *([f'clash: and {len(lines) - 6} more'] if len(lines) > 6 else []),
                 'A request reads only a few skills, so one of the two loses its place: narrow your words with --when.']
    return lines


def _claim(pack: str, repo: str, where: str, to: str, sources: list[dict]) -> dict | None:
    """The pack's old source, if it is this very folder of this repo. Stops when the name or its folder is taken."""
    if not re.fullmatch(r'[a-z0-9][a-z0-9._-]*', pack):
        raise Stop(f'{pack!r} is no pack name; pass --id with small letters, digits and dashes')
    target = Path(to).expanduser()
    old = next((s for s in sources if s.get('id') == pack), None)
    if old and not (_same_repo(old.get('repo', ''), repo) and Path(old.get('to', '')).expanduser() == target):
        raise Stop(f'the source {pack} is already something else; pick another name with --id')
    if old and (old.get('path') or '') != where:
        raise Stop(f'the pack {pack} holds {old.get("path") or "the whole repo"}, not {where or "the whole repo"}; '
                   'pick another name with --id')
    if not old and target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise Stop(f'{to} already holds something that did not come from here; pick another name with --id')
    return old


def _save(catalog: dict) -> None:
    path = (vault_root() / 'skills.json').resolve()
    partial = path.with_name(path.name + '.partial')
    partial.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(partial, path)


def add(repo: str, path: str = '', pack: str = '', whens: tuple | list = (), approve: str = '') -> list[str]:
    """Add or replace one pack. Returns the lines to show; raises Stop with skills.json untouched."""
    catalog = load_catalog()
    sources = catalog.setdefault('sources', [])
    categories = catalog.setdefault('categories', [])
    shelf = catalog.setdefault('roots', {}).setdefault('library', SHELF)
    patterns = _patterns(list(whens))
    repo = str(Path(repo).resolve()) if Path(repo).is_dir() else repo.rstrip('/')
    same_repo = [s for s in sources if _same_repo(s.get('repo', ''), repo)]
    with tempfile.TemporaryDirectory() as tmp:
        clone = Path(tmp).resolve()
        try:
            _git('clone', '--quiet', '--depth', '1', '--no-recurse-submodules', '--', repo, str(clone), timeout=90)
        except (OSError, subprocess.SubprocessError) as exc:
            raise Stop(why_no_clone(repo, getattr(exc, 'stderr', '') or str(exc))) from exc
        now = _git('-C', str(clone), 'rev-parse', 'HEAD', timeout=20).strip()
        if approve and not (len(approve) >= 7 and now.startswith(approve)):  # what was read is what goes in
            raise Stop(f'{repo} is now at commit {now[:10]}, not at {plain(approve)}; read it again, then --approve {now[:10]}')
        base, skills, licences = inspect(clone, path, pack or slug(Path(repo).name))
        where = '' if base == clone else base.relative_to(clone).as_posix()
        same = next((s['id'] for s in same_repo if (s.get('path') or '') == where
                     and Path(s['to']).expanduser() == Path(shelf).expanduser() / s['id']), '')
        pack = pack or same or _pack_name(repo, where if path else '')
        there = _already_there([s for s in same_repo if s['id'] != pack], where,
                               {name: folder.relative_to(clone).as_posix() for name, folder in skills.items()})
        if there:
            return there
        to = f'{shelf}/{pack}'
        old = _claim(pack, repo, where, to, sources)
        target = Path(to).expanduser()
        unknown = sorted(set(patterns) - set(skills))
        if unknown:
            raise Stop(f'--when names no skill here: {", ".join(unknown)} (skills: {", ".join(skills)})')
        ids = {name: pack if folder == base else f'{pack}-{name}' for name, folder in skills.items()}
        taken = [c['id'] for c in categories if c['id'] in ids.values() and not _mine(c, pack)]
        if taken:
            raise Stop(f'the category {taken[0]} is already something else; pick another name with --id')
        source = {'id': pack, 'repo': repo, 'path': where, 'to': to, 'for': list(ids.values())}
        made = not target.exists()
        target.mkdir(parents=True, exist_ok=True)
        _record(pack).unlink(missing_ok=True)  # compare the files again, even at a commit seen before
        held: list[str] = []
        # from this clone, so what gets installed is what was just looked at
        result = refresh(dict(source, repo=str(clone)), approve=bool(approve), held=held)
        if result['status'] not in ('updated', 'current'):
            _record(pack).unlink(missing_ok=True)
            if made:
                target.rmdir()
            linked = any(reason.endswith('is a link') for reason in held)
            next_step = ('A link is never installed: point --path at a folder without one.' if linked else
                         f'Read those files at {repo} (commit {now[:10]}), then run the same command '
                         f'with --approve {now[:10]}')
            raise Stop('\n'.join(['held for a person to read, skills.json is unchanged:',
                                  *('  ' + plain(r) for r in held or [result['detail']]), next_step]))
        sizes = [len((target / f.relative_to(base) / 'SKILL.md').read_text(encoding='utf-8', errors='replace'))
                 for f in skills.values()]

    by_name_only = []
    stale = set((old or {}).get('for', [])) - set(ids.values())
    categories[:] = [c for c in categories if not (c['id'] in stale and _mine(c, pack))]
    for name, folder in skills.items():
        at = next((i for i, c in enumerate(categories) if c['id'] == ids[name]), None)
        category = dict(categories[at]) if at is not None else {'id': ids[name], 'name': name}
        relative = folder.relative_to(base).as_posix()
        category['read'] = [f'library:{pack}' if relative == '.' else f'library:{pack}/{relative}']
        own_name = r'\b' + r'[\s_-]+'.join(name.split('-')) + r'\b'
        category['when'] = patterns.get(name) or category.get('when') or [own_name]
        if category['when'] == [own_name]:
            by_name_only.append(name)
        if at is None:
            categories.append(category)
        else:
            categories[at] = category
    if old:
        sources[sources.index(old)] = source
    else:
        sources.append(source)
    _save(catalog)

    lines = [f'{"updated" if old else "added"} {pack}: {len(skills)} skill(s) on the shelf, {to}: {", ".join(skills)}',
             'licence: ' + '; '.join(licences)]
    if stale:
        lines.append(f'no longer in the repo, so taken off the list: {", ".join(sorted(stale))}')
    if by_name_only:
        lines.append(f'matches only its name: {", ".join(by_name_only)}. Give it the words a request uses with '
                     '--when SKILL=REGEX.')
    lines += _clashes(set(ids.values()))
    small, big = (round(n / CHARS_PER_TOKEN) for n in (min(sizes), max(sizes)))
    lines += ['price: added to the start of every session: 0 tokens (no app lists shelf skills).',
              f'price: a matching request reads a skill\'s SKILL.md, {f"{small} to " if small < big else ""}{big} tokens each, up to '
              f'{catalog.get("max_categories", 3)} skills at once; files it points to come on top.']
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--add', required=True, metavar='REPO')
    parser.add_argument('--path', default='')
    parser.add_argument('--id', default='')
    parser.add_argument('--when', nargs='+', action='extend', default=[], metavar='SKILL=REGEX')
    parser.add_argument('--approve', default='', metavar='COMMIT')
    args = parser.parse_args(argv)
    try:
        print('\n'.join(add(args.add, args.path, args.id, args.when, args.approve)))
    except (Stop, OSError, ValueError) as exc:
        print(f'not added: {exc}')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
