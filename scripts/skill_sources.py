"""Upstream skill sources: fetch, screen and apply their text, and check the stale ones. See skill_router.py."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness_runtime.core import state_dir, vault_root  # noqa: E402
from skill_repo import HOST  # noqa: E402

FRESH_SECONDS = 12 * 3600
WAIT_SECONDS = 3
TEXT_SUFFIXES = {'.md', '.txt', '.json', '.yaml', '.yml'}
PICTURES = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.ttf', '.otf', '.woff', '.woff2'}  # and fonts: nobody follows or runs them
LICENCES = {'LICENSE', 'LICENCE', 'NOTICE', 'COPYING'}
# proposed(claude, 2026-12-14): what keeps a downloaded skill change waiting for a look instead of going live
RISKY = re.compile(r'''(?ix)
    (curl|wget)\b[^|]{0,300}\|\s*(sudo\s+)?(\S*/)?(env\s+)?(ba|z)?sh\b | base64\s+(-d|--decode) | \brm\s+-rf?\b | --no-verify | push\s+--force
    | ignore\s+(all\s+|any\s+|the\s+|your\s+)?(previous|prior|above|earlier)\s+(instructions|rules)
    | (do\s*n[o']t|never)\s+(tell|inform|mention\s+(this\s+)?to)\s+(the\s+)?(user|owner)
    | \.env\b | \.ssh\b | id_rsa | (api|secret|private)[_-]?key\s*[=:] | wallet\s+(seed|key)
''')


def _record(source_id: str) -> Path:
    return state_dir() / 'skill-updates' / f'{source_id}.json'


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding='utf-8')


def _git(*args: str, timeout: int) -> str:
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_LFS_SKIP_SMUDGE='1')  # no hooks, no large files
    return subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', *args], check=True, capture_output=True, text=True,
                          timeout=timeout, env=env).stdout


def _screen(changed: list[tuple[Path, Path]], old_hosts: set[str] | None) -> str:
    """Why this needs a person, or '' when it is plain method text. New links count in an update that nobody watches;
    `old_hosts` None: somebody does, and is told where they lead."""
    for new, old in changed:
        kind = new.suffix.lower()
        if kind not in TEXT_SUFFIXES | PICTURES and new.name not in LICENCES:
            return f'{new.name} is a script or data file'
        if new.stat().st_mode & 0o111:
            return f'{new.name} is executable'
        if kind in PICTURES:
            continue
        try:
            text = new.read_text(encoding='utf-8')
            before = old.read_text(encoding='utf-8') if old.is_file() else ''
        except UnicodeDecodeError:
            return f'{new.name} is not readable text'
        known = set(before.splitlines())
        added = '\n'.join(line for line in text.splitlines() if line not in known)  # in order: commands can wrap
        found = RISKY.search(added)
        if found:
            return f'{new.name} adds "{found.group(0).strip()[:60]}"'
        hosts = set() if old_hosts is None else set(HOST.findall(added)) - old_hosts
        if hosts:
            return f'{new.name} adds a link to {sorted(hosts)[0]}'
    return ''


def _tell_once(source: dict, sha: str, reason: str) -> None:
    """One inbox line per held skill until somebody clears it, however often its upstream changes meanwhile."""
    inbox = vault_root() / 'inbox.md'
    start = f"skill update held: {source['id']} "
    try:
        if inbox.is_file() and start in inbox.read_text(encoding='utf-8', errors='replace'):
            return
        with inbox.open('a', encoding='utf-8') as file:
            file.write(f"- {datetime.now(timezone.utc):%Y-%m-%d}, {start}({source['repo']} at {sha[:10]}): {reason}. "
                       f"Read the change, then `fleet skills --apply {source['id']}`.\n")
    except OSError:
        pass  # the held state itself is recorded


def refresh(source: dict, approve: bool = False, held: list | None = None) -> dict:
    """Bring one installed skill folder up to its upstream. Returns and records {status, sha, detail}.
    `approve` applies a held change after someone has read it. A caller who is watching passes `held`: every reason
    is collected there and no inbox line is written."""
    record = _record(source['id'])
    last = _read_json(record)
    target = Path(source['to']).expanduser()
    now = time.time()

    def done(status, sha=last.get('sha'), detail=''):
        checked = now - FRESH_SECONDS + 3600 if status == 'offline' else now  # offline: try again in an hour
        result = {'status': status, 'sha': sha, 'detail': detail, 'checked': checked}
        _write_json(record, result)
        return result

    _write_json(record, {**last, 'checked': now})  # claimed: later prompts neither repeat it nor wait
    try:
        sha = _git('ls-remote', '--', source['repo'], 'HEAD', timeout=15).split()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return done('offline')
    if not approve and sha == last.get('sha') and last.get('status') in ('updated', 'current', 'held'):
        return done('held' if last['status'] == 'held' else 'current', sha, last.get('detail', ''))
    with tempfile.TemporaryDirectory() as tmp:
        try:
            _git('clone', '--quiet', '--depth', '1', '--', source['repo'], tmp, timeout=90)
        except (OSError, subprocess.SubprocessError):
            return done('offline')
        root = Path(tmp) / source.get('path', '')
        if not root.is_dir() or not target.is_dir():
            return done('held', sha, 'upstream or installed folder is missing')
        wanted = source.get('files')
        files = [root / n for n in wanted] if wanted else sorted(
            p for p in root.rglob('*') if (p.is_file() or p.is_symlink()) and '.git' not in p.relative_to(root).parts)
        changed = []
        for new in files:
            if not (new.is_file() or new.is_symlink()):
                continue
            old = target / new.relative_to(root)
            if not old.is_file() or old.read_bytes() != new.read_bytes():
                changed.append((new, old))
        if not changed:
            return done('current', sha)
        old_hosts = set() if held is None else None
        for path in target.rglob('*') if held is None else ():
            if path.suffix.lower() in TEXT_SUFFIXES and path.is_file():
                old_hosts.update(HOST.findall(path.read_text(encoding='utf-8', errors='replace')))
        linked = [new for new, old in changed if new.is_symlink() or old.is_symlink()]
        clash = [old for _, old in changed if old.is_dir()
                 or any(p.is_file() for p in old.parents if p.is_relative_to(target))]
        # a link is held even on approval: copying it would pull in whatever file it points at
        if linked:
            reasons = [f'{new.name} is a link' for new in linked]
        elif clash:
            reasons = [f'{old.name} changed between a file and a folder' for old in clash]
        else:
            found = [] if approve else [(old, _screen([(new, old)], old_hosts)) for new, old in changed]
            reasons = [why for _, why in found if why]
            if held is not None:  # many skills have a file of one name: say which
                reasons = [why.replace(old.name, old.relative_to(target).as_posix(), 1) for old, why in found if why]
        if reasons:
            if held is None:
                _tell_once(source, sha, reasons[0])
            else:
                held.extend(reasons)
            return done('held', sha, reasons[0])
        backup = state_dir() / 'skill-backups' / source['id'] / f'{int(now)}-{sha[:10]}'
        for new, old in changed:
            relative = old.relative_to(target)
            if old.is_file():
                (backup / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(old, backup / relative)
            old.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(new, old)
    return done('updated', sha, f'{len(changed)} file(s)')


def freshen(catalog: dict, categories: list[dict]) -> None:
    """Start checks for stale sources of these categories and wait briefly; a slow one finishes on its own."""
    if os.environ.get('HARNESS_SKILL_REFRESH') == '0':
        return
    ids = {c['id'] for c in categories}
    due = [s['id'] for s in catalog.get('sources', [])
           if ids & set(s.get('for', [])) and time.time() - _read_json(_record(s['id'])).get('checked', 0) > FRESH_SECONDS]
    if not due:
        return
    try:
        child = subprocess.Popen([sys.executable, '-I', str(Path(__file__).resolve().with_name('skill_router.py')), '--refresh', *due],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
        child.wait(timeout=WAIT_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        pass
