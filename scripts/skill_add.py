#!/usr/bin/env python3
"""`fleet skills --add REPO`: put a skill or pack the owner sent on the shelf, once, screened, with its price.

The repo is cloned shallow into a temporary folder and nothing from it is run. Its skills become one update source
and one category each in `<vault>/skills.json`; the files arrive through the same fetch and screen as `--refresh`.
A plain folder with a SKILL.md, written here, goes in the same way, without a source to follow.
The shelf is in no app's skill list, so a pack costs nothing until a request matches it.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves this folder off the path
from skill_catalog import load_catalog  # noqa: E402
from skill_repo import Stop, hosts, inspect, plain, slug, why_no_clone  # noqa: E402
from skill_shelf import PACKS, already_there, claim, clashes, enter, of_pack, same_repo, save  # noqa: E402
from skill_sources import _git, _record, refresh  # noqa: E402

CHARS_PER_TOKEN = 3.6
COMMON_NAMES = ('skills', 'agent-skills', 'claude-skills')  # what half of all skill repos are called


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


def _pack_name(repo: str, folder: str) -> str:
    """The repo's name, with its owner's when that says nothing, and the folder's when only a part is taken."""
    parts = [p.removesuffix('.git') for p in re.split(r'[/:]', repo) if p]
    name = '-'.join(parts[-2:]) if parts[-1].lower() in COMMON_NAMES and len(parts) > 2 else parts[-1]
    part = Path(folder).name
    return slug(f'{name}-{part}' if part and part not in COMMON_NAMES else name)


def _fetch(repo: str, clone: Path, approve: str) -> str:
    """Clone it and return its commit; what was read is what goes in, so an approval names the commit."""
    try:
        _git('clone', '--quiet', '--depth', '1', '--no-recurse-submodules', '--', repo, str(clone), timeout=90)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Stop(why_no_clone(repo, getattr(exc, 'stderr', '') or str(exc))) from exc
    now = _git('-C', str(clone), 'rev-parse', 'HEAD', timeout=20).strip()
    if approve and not (len(approve) >= 7 and now.startswith(approve)):
        raise Stop(f'{repo} is now at commit {now[:10]}, not at {plain(approve)}; read it again, then --approve {now[:10]}')
    return now


def _install(source: dict, clone: Path, now: str, approve: str) -> None:
    """Through the same screen as updates, from this clone: what gets installed is what was just looked at."""
    target = Path(source['to']).expanduser()
    made = not target.exists()
    target.mkdir(parents=True, exist_ok=True)
    _record(source['id']).unlink(missing_ok=True)  # compare the files again, even at a commit seen before
    held: list[str] = []
    result = refresh(dict(source, repo=str(clone)), approve=bool(approve), held=held)
    if result['status'] in ('updated', 'current'):
        return
    _record(source['id']).unlink(missing_ok=True)
    if made:
        target.rmdir()
    linked = any(reason.endswith('is a link') for reason in held)
    next_step = ('A link is never installed: point --path at a folder without one.' if linked else
                 f'Read those files at {source["repo"]} (commit {now[:10]}), then run the same command with --approve {now[:10]}')
    raise Stop('\n'.join(['held for a person to read, skills.json is unchanged:',
                          *('  ' + plain(r) for r in held or [result['detail']]), next_step]))


def add(repo: str, path: str = '', pack: str = '', whens: tuple | list = (), approve: str = '') -> list[str]:
    """Add or update one pack. Returns the lines to show; raises Stop with skills.json untouched."""
    catalog = load_catalog()
    sources, categories = catalog.setdefault('sources', []), catalog.setdefault('categories', [])
    shelf = catalog.setdefault('roots', {}).setdefault('library', PACKS)
    patterns = _patterns(list(whens))
    local = Path(repo).expanduser()
    own = local.is_dir() and not (local / '.git').exists() and not (local / 'HEAD').is_file()  # a folder, no git repo
    repo = str(local.resolve()) if local.is_dir() else repo.rstrip('/')
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(repo) if own else Path(tmp).resolve()
        now = '' if own else _fetch(repo, tree, approve)
        base, skills, licences = inspect(tree, path, pack or slug(Path(repo).name))
        unknown = sorted(set(patterns) - set(skills))
        if unknown:
            raise Stop(f'--when names no skill here: {", ".join(unknown)} (skills: {", ".join(skills)})')
        where = '' if base == tree else base.relative_to(tree).as_posix()
        known = [] if own else [s for s in sources if same_repo(s.get('repo', ''), repo)]
        same = next((s['id'] for s in known if (s.get('path') or '') == where
                     and Path(s['to']).expanduser() == Path(shelf).expanduser() / s['id']), '')
        pack = pack or same or _pack_name(repo, where if path else '')
        there = already_there(catalog, [s for s in known if s['id'] != pack], where,
                              {name: folder.relative_to(tree).as_posix() for name, folder in skills.items()}, patterns)
        if there:
            return there
        to = f'{shelf}/{pack}'
        old = claim(pack, repo, where, to, catalog, own)
        ids = {name: pack if folder == base else f'{pack}-{name}' for name, folder in skills.items()}
        before = {c['id'] for c in categories if of_pack(c, pack)}
        taken = [c['id'] for c in categories if c['id'] in ids.values() and c['id'] not in before]
        if taken:
            raise Stop(f'the category {taken[0]} is already something else; pick another name with --id')
        source = {'id': pack, 'repo': repo, 'path': where, 'to': to, 'for': list(ids.values())}
        target = Path(to).expanduser()
        if own:
            shutil.copytree(base, target, symlinks=True, dirs_exist_ok=True, ignore=shutil.ignore_patterns('.git', '__pycache__', 'node_modules'))
        else:
            _install(source, tree, now, approve)
        sizes = [len((target / f.relative_to(base) / 'SKILL.md').read_text(encoding='utf-8', errors='replace'))
                 for f in skills.values()]
        links = hosts(base)

    gone = before - set(ids.values())
    categories[:] = [c for c in categories if c['id'] not in gone]
    by_name_only = [name for name, folder in skills.items()
                    if enter(catalog, ids[name], name, f'library:{pack}/{folder.relative_to(base).as_posix()}'.removesuffix('/.'),
                             patterns.get(name))]
    if old:
        sources[sources.index(old)] = source
    elif not own:
        sources.append(source)
    save(catalog)

    lines = [f'{"updated" if before else "added"} {pack}: {len(skills)} skill(s) on the shelf, {to}: {", ".join(skills)}',
             'your own: after a change, run the same command again' if own else 'licence: ' + '; '.join(licences)]
    if links and not own:
        lines.append('links to: ' + ', '.join(links[:8]) + (f' and {len(links) - 8} more' if len(links) > 8 else ''))
    if gone:
        lines.append(f'no longer in the repo, so taken off the list: {", ".join(sorted(gone))}')
    if by_name_only:
        lines.append(f'matches only its name: {", ".join(by_name_only)}. Give it the words a request uses with '
                     '--when SKILL=REGEX.')
    lines += clashes(set(ids.values()))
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
