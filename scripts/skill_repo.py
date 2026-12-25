"""What a downloaded skill repo holds: its skills and the licences that cover them. Only reads. See skill_add.py."""
from __future__ import annotations

import os
from pathlib import Path
import re

LICENCE = re.compile(r'(?i)(licen[cs]e|copying|unlicense)([.-].*)?')


class Stop(Exception):
    """Why nothing was added."""


def slug(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def plain(text: str) -> str:
    """Text from a downloaded file, safe to print on a terminal."""
    return ''.join(c for c in text if c.isprintable())[:200]


def _licence(folder: Path, clone: Path) -> Path | None:
    """The licence file that covers a skill: in its own folder or one above it."""
    for here in (folder, *folder.parents):
        found = sorted(p for p in here.iterdir() if LICENCE.fullmatch(p.name) and p.is_file() and not p.is_symlink())
        if found:
            return found[0]
        if here == clone:
            return None
    return None


def why_no_clone(repo: str, error: str) -> str:
    """Git's last words in plain ones: for a repo that is not there it asks for a password."""
    if re.search(r'could not read Username|not found|does not exist|Authentication failed', error):
        return f'there is no public repo at {repo} (or it is private); check the spelling'
    lines = error.strip().splitlines()
    return f'could not fetch {repo}: {plain(lines[-1]) if lines else "git failed"}'


def inspect(clone: Path, path: str, pack: str) -> tuple[Path, dict[str, Path], list[str]]:
    """The folder to install from, the skills in it by name, and what is known about their licences."""
    top = (clone / path).resolve()
    if not top.is_relative_to(clone) or not top.is_dir():
        raise Stop(f'--path {path} is not a folder in the repo')
    folders = [p.parent for p in sorted(top.rglob('SKILL.md'))
               if not p.is_symlink() and '.git' not in p.relative_to(clone).parts]
    if not folders:
        raise Stop(f'no SKILL.md under {path or "the repo"}')
    skills: dict[str, Path] = {}
    licences: list[str] = []
    unlicensed: list[str] = []
    for folder in folders:
        name = folder.name
        if folder == clone:  # the folder's own name is the temporary one
            head = re.search(r'(?m)^name:\s*(.+)$', (folder / 'SKILL.md').read_text(encoding='utf-8', errors='replace'))
            name = head.group(1) if head else pack
        name = slug(name) or pack
        if name in skills:
            raise Stop(f'two skills are called {name} ({skills[name].relative_to(clone)} and '
                       f'{folder.relative_to(clone)}); pick one folder with --path')
        skills[name] = folder
        found = _licence(folder, clone)
        if not found:
            unlicensed.append(name)
            continue
        lines = found.read_text(encoding='utf-8', errors='replace').strip().splitlines()
        named = f'{found.relative_to(clone)} ({plain(lines[0].strip()) if lines else "empty"})'
        if named not in licences:
            licences.append(named)
    if unlicensed:
        licences.append(f'none for {", ".join(unlicensed)}: fine on this PC, but not to publish or put in a product')
    # the folder that holds the skills, never above --path: the rest of the repo is not copied
    base = Path(os.path.commonpath([f if f == top else f.parent for f in folders]))
    return base, skills, licences
