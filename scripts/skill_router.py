#!/usr/bin/env python3
"""Name the skills a request needs, so nobody has to call them, and keep their text current.

owner(2026-12-14): "I dont want to worry about calling skills or tools when im prompting, id like the method to be kept
up to date with each new session breifly checking the skills and updating them in the categories its working in"

The catalog is `<vault>/skills.json`: categories (prompt words, folder markers, SKILL.md files to read) and upstream
sources. Every app's per-prompt hook runs this; it only adds a short note, never refuses anything, and stays silent on
any error. Skills are named by path, so they need not sit in the app's skill menu.

Updates: when a category is in play, its sources are checked at most every 12 hours, waiting 3 seconds and then
finishing in the background. Plain text changes are applied and the old files kept under <state>/skill-backups.
Anything else (new script, executable, link, risky instruction, new web host) is held and noted in the vault inbox.
Offline keeps what is installed.

Usage: skill_router.py --format claude|codex|antigravity|opencode (hook payload on stdin)
       skill_router.py --check | --route "a prompt" | --refresh SOURCE_ID... | --apply SOURCE_ID...
"""
from __future__ import annotations

import argparse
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
from harness_runtime.core import SKILL_CALL_RE as _SKILL_CALL_RE, state_dir, vault_root  # noqa: E402

FRESH_SECONDS = 12 * 3600
WAIT_SECONDS = 3
TEXT_SUFFIXES = {'.md', '.txt', '.json', '.yaml', '.yml'}
# proposed(claude, 2026-12-14): what keeps a downloaded skill change waiting for a look instead of going live
RISKY = re.compile(r'''(?ix)
    (curl|wget)\b[^|]{0,300}\|\s*(sudo\s+)?(\S*/)?(env\s+)?(ba|z)?sh\b | base64\s+(-d|--decode) | \brm\s+-rf?\b | --no-verify | push\s+--force
    | ignore\s+(all\s+|any\s+|the\s+|your\s+)?(previous|prior|above|earlier)\s+(instructions|rules)
    | (do\s*n[o']t|never)\s+(tell|inform|mention\s+(this\s+)?to)\s+(the\s+)?(user|owner)
    | \.env\b | \.ssh\b | id_rsa | (api|secret|private)[_-]?key\s*[=:] | wallet\s+(seed|key)
''')
HOST = re.compile(r'https?://([A-Za-z0-9.-]+)')


def load_catalog() -> dict:
    return json.loads((vault_root() / 'skills.json').read_text(encoding='utf-8'))


def skill_path(catalog: dict, ref: str) -> Path:
    root, _, rest = ref.partition(':')
    override = os.environ.get('FLEET_SKILLS_DIR')
    if root == 'fleet' and override:
        return Path(override).expanduser() / rest / 'SKILL.md'
    return Path(catalog['roots'][root]).expanduser() / rest / 'SKILL.md'


_EXPLICIT_SKILL_PATH = re.compile(
    r'''(?:^|[\s(\['"`])(?:~|/home/[^/\s]+)?/[^\s)\]'"]*/skills/([A-Za-z0-9._-]+)(?:/(?:SKILL\.md)?)?(?:[\s)\]'"]|$)'''
)
_URL_RE = re.compile(r'https?://\S+')
_FILE_PATH_RE = re.compile(r'(?:~|/home/[^/\s]+|/usr|/etc|/var|/tmp)/[^\s)\]\'"]+')
_CLAUSE_SPLIT_RE = re.compile(r'(?:[.!?\n]+|(?:\s+--\s+))')


def _installed_skill_slugs(catalog: dict) -> list[str]:
    """Return installed skill directory slugs under configured roots."""
    slugs: set[str] = set()
    for root_key, root_val in (catalog.get('roots') or {}).items():
        if root_key == 'fleet' and os.environ.get('FLEET_SKILLS_DIR'):
            root_dir = Path(os.environ['FLEET_SKILLS_DIR']).expanduser()
        else:
            root_dir = Path(root_val).expanduser()
        if not root_dir.is_dir():
            continue
        try:
            for entry in root_dir.iterdir():
                if entry.is_dir() and (entry / 'SKILL.md').is_file():
                    slugs.add(entry.name)
        except OSError:
            continue
    return sorted(slugs)


def _has_explicit_skill(catalog: dict, prompt: str) -> bool:
    """True when the prompt already names a skill path or slash-skill command."""
    if _EXPLICIT_SKILL_PATH.search(prompt):
        return True
    stripped = prompt.lstrip()
    if stripped.startswith('/'):
        first = stripped[1:].split(None, 1)[0].rstrip(',.:;)')
        if first and first in set(_installed_skill_slugs(catalog)):
            return True
    return False


def _sanitize_prompt(prompt: str) -> str:
    """Strip URLs and filesystem paths so path segments cannot trigger keyword regexes."""
    cleaned = _URL_RE.sub(' ', prompt)
    return _FILE_PATH_RE.sub(' ', cleaned)


def _in_scope(category: dict, raw_prompt: str, cwd: Path) -> bool:
    """Check optional workspace/mention scope constraints on a category."""
    markers = category.get('scope_markers') or []
    paths = category.get('scope_paths') or []
    when = category.get('scope_when') or []
    if not markers and not paths and not when:
        return True
    if any((cwd / name).is_file() for name in markers):
        return True
    cwd_str = str(cwd).lower()
    if any(seg.lower() in cwd_str for seg in paths):
        return True
    if any(re.search(p, raw_prompt, re.I) for p in when):
        return True
    return False


def _in_folder(category: dict, cwd: Path) -> bool:
    if any((cwd / name).is_file() for name in category.get('markers', [])):
        return True
    return False


def match(catalog: dict, prompt: str, cwd: Path) -> list[dict]:
    """Categories for one request, strongest first, capped. A folder marker counts as one hit; `files` only break ties."""
    raw_prompt = prompt or ''
    if _has_explicit_skill(catalog, raw_prompt):
        return []
    cleaned = _sanitize_prompt(raw_prompt)
    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(cleaned) if c.strip()]
    if not clauses:
        clauses = [cleaned]

    scored = []
    for order, category in enumerate(catalog['categories']):
        if any(re.search(p, raw_prompt, re.I) for p in category.get('not', [])):
            continue
        if not _in_scope(category, raw_prompt, cwd):
            continue
        hits = sum(any(re.search(p, clause, re.I) for clause in clauses) for p in category.get('when', []))
        if _in_folder(category, cwd):
            hits += 1
        if hits:
            here = any(next(cwd.glob(p), None) is not None for p in category.get('files', []))
            scored.append((-hits, not here, order, category))
    max_cats = catalog.get('max_categories', 3)
    matched = [item[-1] for item in sorted(scored, key=lambda item: item[:3])][:max_cats]

    # Lightweight fallback discovery for installed shared skills whose exact slug appears in prose
    shared_root_raw = (catalog.get('roots') or {}).get('shared')
    if len(matched) < max_cats and shared_root_raw:
        shared_root = Path(shared_root_raw).expanduser()
        if shared_root.is_dir():
            already_read = {ref for cat in matched for ref in cat.get('read', [])}
            try:
                entries = sorted(shared_root.iterdir(), key=lambda p: p.name)
            except OSError:
                entries = []
            for entry in entries:
                if len(matched) >= max_cats:
                    break
                if not entry.is_dir() or not (entry / 'SKILL.md').is_file():
                    continue
                slug = entry.name
                ref = f'shared:{slug}'
                if ref in already_read:
                    continue
                slug_rx = r'\b' + re.escape(slug).replace(r'\-', r'[- ]') + r'\b'
                if any(re.search(slug_rx, clause, re.I) for clause in clauses):
                    matched.append({'id': f'auto:{slug}', 'name': slug, 'read': [ref]})
                    already_read.add(ref)
    return matched


_FRONTMATTER_RE = re.compile(r'\A---\n(.*?)\n---', re.S)
_DISABLE_MODEL_RE = re.compile(r'(?im)^disable-model-invocation:\s*true\s*$')
_SKILL_QUOTED_ARG_RE = re.compile(r'["`\']([a-z0-9][a-z0-9-]{1,60})["`\']', re.I)
_SKILL_BARE_ARG_RE = re.compile(r'\b(?:with|for)\s+([a-z0-9][a-z0-9-]{1,60})\b', re.I)


def _resolve_skill_slug(catalog: dict, slug: str) -> Path | None:
    """Resolve a skill slug across configured catalog roots, preferring shared then fleet."""
    roots = catalog.get('roots') or {}
    order = ['shared', 'fleet'] + [k for k in roots if k not in ('shared', 'fleet')]
    for root_key in order:
        if root_key not in roots:
            continue
        cand = skill_path(catalog, f'{root_key}:{slug}')
        if cand.is_file():
            return cand
    return None


def _skill_meta_and_delegates(catalog: dict, path: Path) -> tuple[bool, list[Path]]:
    """Return (disable_model_invocation, resolved_delegate_paths) for one SKILL.md."""
    try:
        head = path.read_text(encoding='utf-8', errors='replace')[:8192]
    except OSError:
        return False, []
    fm_match = _FRONTMATTER_RE.match(head)
    fm = fm_match.group(1) if fm_match else ''
    explicit_only = bool(_DISABLE_MODEL_RE.search(fm))

    delegates: list[Path] = []
    seen_slugs: set[str] = set()
    for call in _SKILL_CALL_RE.findall(head):
        slugs = _SKILL_QUOTED_ARG_RE.findall(call)
        if not slugs:
            slugs = [m for m in _SKILL_BARE_ARG_RE.findall(call) if m.lower() not in ('twice', 'it', 'this', 'that')]
        for slug in slugs:
            norm = slug.lower()
            if norm in seen_slugs:
                continue
            seen_slugs.add(norm)
            resolved = _resolve_skill_slug(catalog, norm)
            if resolved is not None and resolved != path:
                delegates.append(resolved)
    return explicit_only, delegates


def _expand_skill_paths(catalog: dict, refs: list[str], seen: set[str]) -> list[tuple[Path, bool]]:
    """Resolve refs and up to 2 hops of delegated skills, skipping anything already in seen."""
    queue = [skill_path(catalog, ref) for ref in refs]
    emitted: list[tuple[Path, bool]] = []
    visited: set[str] = set()
    depth_map: dict[str, int] = {str(p): 0 for p in queue}

    while queue:
        p = queue.pop(0)
        key = str(p)
        if key in visited or key in seen or not p.is_file():
            continue
        visited.add(key)
        explicit_only, delegates = _skill_meta_and_delegates(catalog, p)
        seen.add(key)
        emitted.append((p, explicit_only))
        cur_depth = depth_map.get(key, 0)
        if cur_depth < 2:
            for d in delegates:
                d_key = str(d)
                if d_key not in visited and d_key not in seen:
                    depth_map.setdefault(d_key, cur_depth + 1)
                    queue.append(d)
    return emitted


def note(catalog: dict, categories: list[dict], seen: set[str]) -> str:
    """One line per category with readable SKILL.md paths (expanding user-invoked/delegated skills)."""
    lines, home = [], str(Path.home())
    for category in categories:
        resolved = _expand_skill_paths(catalog, category['read'], seen)
        if resolved:
            parts = []
            for p, explicit_only in resolved:
                disp = str(p).replace(home, '~', 1)
                parts.append(f'{disp} (read directly)' if explicit_only else disp)
            lines.append(f"- {category['name']}: " + ', '.join(parts))
    if not lines:
        return ''
    return ('SKILLS FOR THIS REQUEST (auto-matched candidates — read only what clearly fits; ignore false hits; '
            'owner rules always win):\n'
            + '\n'.join(lines))


_TOOL_STOPWORDS = frozenset({
    'the', 'and', 'for', 'with', 'that', 'this', 'from', 'into', 'your', 'have',
    'are', 'was', 'were', 'been', 'will', 'can', 'use', 'run', 'get', 'set',
    'make', 'add', 'all', 'any', 'not', 'but', 'you', 'our', 'out', 'one',
    'two', 'new', 'how', 'why', 'what', 'when', 'where', 'which', 'who',
})


def forged_tools_note(prompt: str, seen_tools: set[str], limit: int = 3) -> str:
    """Return a concise note naming promoted forged tools relevant to prompt, or ''."""
    tokens = [t for t in re.findall(r'[a-z0-9_-]{3,}', (prompt or '').lower()) if t not in _TOOL_STOPWORDS]
    if not tokens:
        return ''
    try:
        from harness_runtime import forge
        matches = forge.search_tools(prompt, limit=limit, include_drafts=False)
    except Exception:
        return ''
    if not isinstance(matches, list):
        return ''
    lines = []
    for tool in matches:
        if not isinstance(tool, dict):
            continue
        name = str(tool.get('name') or '').strip()
        if not name or name in seen_tools:
            continue
        score = tool.get('score')
        if score is not None:
            if not isinstance(score, (int, float)) or score <= 0:
                continue
        else:
            triggers = ' '.join(str(x) for x in (tool.get('triggers') or []))
            haystack = ' '.join((name, triggers, str(tool.get('domain') or ''), str(tool.get('description') or ''))).lower()
            if not any(tok in haystack for tok in tokens):
                continue
        seen_tools.add(name)
        kind = tool.get('kind') or 'tool'
        tier = tool.get('action_tier') or 'read'
        desc = str(tool.get('description') or '').strip()
        lines.append(f'- {name} ({kind}, {tier}): {desc} -> `fleet forge run {name} -- --json`')
        if len(lines) >= limit:
            break
    if not lines:
        return ''
    return 'FORGED TOOLS FOR THIS REQUEST (promoted local tools; prefer reusing over one-off scripts):\n' + '\n'.join(lines)


def check(catalog: dict) -> list[str]:
    """Catalog problems: a named skill file or source target that is not there, or a bad pattern."""
    problems = []
    for category in catalog['categories']:
        for ref in category['read']:
            if ref.partition(':')[0] not in catalog['roots']:
                problems.append(f"{category['id']}: unknown root in {ref}")
                continue
            path = skill_path(catalog, ref)
            if not path.is_file():
                problems.append(f"{category['id']}: no {path}")
        for pattern in category.get('when', []) + category.get('not', []) + category.get('scope_when', []):
            try:
                re.compile(pattern)
            except re.error as exc:
                problems.append(f"{category['id']}: bad pattern {pattern!r}: {exc}")
    for source in catalog.get('sources') or []:
        if not isinstance(source, dict):
            continue
        sid = str(source.get('id') or '?')
        raw_to = str(source.get('to') or '').strip()
        if not raw_to:
            problems.append(f"source {sid}: missing 'to' path")
            continue
        target = Path(raw_to).expanduser()
        if not target.is_dir():
            problems.append(f"source {sid}: no {target}")
    return problems


# ---------------------------------------------------------------- updates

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
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    return subprocess.run(['git', *args], check=True, capture_output=True, text=True, timeout=timeout, env=env).stdout


def _screen(changed: list[tuple[Path, Path]], old_hosts: set[str]) -> str:
    """Why this update needs a person, or '' when it is plain method text."""
    for new, old in changed:
        if new.suffix.lower() not in TEXT_SUFFIXES and new.name != 'LICENSE':
            return f'{new.name} is not a text file'
        if new.stat().st_mode & 0o111:
            return f'{new.name} is executable'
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
        hosts = set(HOST.findall(added)) - old_hosts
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


def refresh(source: dict, approve: bool = False) -> dict:
    """Bring one installed skill folder up to its upstream. Returns and records {status, sha, detail}.
    `approve` applies a held change after someone has read it."""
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
        sha = _git('ls-remote', source['repo'], 'HEAD', timeout=15).split()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return done('offline')
    if not approve and sha == last.get('sha') and last.get('status') in ('updated', 'current', 'held'):
        return done('held' if last['status'] == 'held' else 'current', sha, last.get('detail', ''))
    with tempfile.TemporaryDirectory() as tmp:
        try:
            _git('clone', '--quiet', '--depth', '1', source['repo'], tmp, timeout=90)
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
        old_hosts = set()
        for path in target.rglob('*'):
            if path.suffix.lower() in TEXT_SUFFIXES and path.is_file():
                old_hosts.update(HOST.findall(path.read_text(encoding='utf-8', errors='replace')))
        linked = [new for new, old in changed if new.is_symlink() or old.is_symlink()]
        clash = [old for _, old in changed if old.is_dir()
                 or any(p.is_file() for p in old.parents if p.is_relative_to(target))]
        # a link is held even on approval: copying it would pull in whatever file it points at
        if linked:
            reason = f'{linked[0].name} is a link'
        elif clash:
            reason = f'{clash[0].name} changed between a file and a folder'
        else:
            reason = '' if approve else _screen(changed, old_hosts)
        if reason:
            _tell_once(source, sha, reason)
            return done('held', sha, reason)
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
        child = subprocess.Popen([sys.executable, '-I', str(Path(__file__).resolve()), '--refresh', *due],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
        child.wait(timeout=WAIT_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        pass


# ---------------------------------------------------------------- hooks

def _antigravity_prompt(payload: dict) -> str:
    if payload.get('lastUserInput'):
        return str(payload['lastUserInput'])
    try:
        with open(payload['transcriptPath'], 'rb') as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - 400_000))
            lines = handle.read().decode('utf-8', 'replace').splitlines()
    except (KeyError, OSError, TypeError):
        return ''
    for line in reversed(lines):
        try:
            step = json.loads(line)
        except ValueError:
            continue
        if step.get('type') == 'USER_INPUT':
            text = str(step.get('content', ''))
            found = re.search(r'<USER_REQUEST>(.*?)</USER_REQUEST>', text, re.S)
            return (found.group(1) if found else text).strip()
    return ''


def run(fmt: str, payload: dict) -> dict:
    catalog = load_catalog()
    cwd = payload.get('cwd') or (payload.get('workspacePaths') or [None])[0] or os.getcwd()
    cwd = Path(cwd)
    session = re.sub(r'[^A-Za-z0-9_-]', '', str(payload.get('session_id') or payload.get('conversationId') or ''))[:80]
    memory = state_dir() / 'skill-router' / f'{session}.json' if session else None
    if payload.get('hook_event_name') == 'SessionStart':  # compacted or cleared: the files are gone from context
        if memory:
            memory.unlink(missing_ok=True)
        return {}
    if fmt == 'opencode':
        # The OpenCode hook rebuilds its system text on every request: the same prompts must give the same text.
        seen, seen_tools, categories = set(), set(), []
        prompts = [str(p) for p in (payload.get('prompts') or [str(payload.get('prompt') or '')])]
        for prompt in prompts:
            categories += [c for c in match(catalog, prompt, cwd) if c not in categories]
        text = note(catalog, categories, seen)
        if text:
            freshen(catalog, categories)
        tools_text = forged_tools_note(' '.join(prompts)[:8000], seen_tools)
        combined = '\n\n'.join(part for part in (text, tools_text) if part)
        return {'context': combined} if combined else {}
    prompt = _antigravity_prompt(payload) if fmt == 'antigravity' else str(payload.get('prompt') or '')
    state_data = _read_json(memory) if memory else {}
    seen = set(state_data.get('seen', []))
    seen_tools = set(state_data.get('seen_tools', []))
    categories = match(catalog, prompt[:8000], cwd)
    text = note(catalog, categories, seen)
    tools_text = forged_tools_note(prompt[:8000], seen_tools)
    if categories:
        freshen(catalog, categories)
    combined = '\n\n'.join(part for part in (text, tools_text) if part)
    if not combined:
        return {}
    if memory:
        _write_json(memory, {'seen': sorted(seen), 'seen_tools': sorted(seen_tools)})
    if fmt == 'antigravity':
        return {'injectSteps': [{'systemMessage': {'systemMessage': combined}}]}
    return {'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': combined}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--format', choices=('claude', 'codex', 'antigravity', 'opencode'))
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--route')
    parser.add_argument('--refresh', nargs='+')
    parser.add_argument('--apply', nargs='+')
    args = parser.parse_args(argv)
    if args.format:
        try:
            raw = sys.stdin.read(1_000_000)
            out = run(args.format, json.loads(raw) if raw.strip() else {})
        except Exception:  # a hook must never break or delay a session
            out = {}
        if out or args.format in ('antigravity', 'opencode'):
            print(json.dumps(out))
        return 0
    catalog = load_catalog()
    if args.check:
        problems = check(catalog)
        print('\n'.join(problems) or f"ok: {len(catalog['categories'])} categories")
        return 1 if problems else 0
    if args.route is not None:
        skills_out = note(catalog, match(catalog, args.route, Path.cwd()), set())
        tools_out = forged_tools_note(args.route, set())
        print('\n\n'.join(part for part in (skills_out, tools_out) if part) or 'no category')
        return 0
    asked = (args.refresh or []) + (args.apply or [])
    unknown = set(asked) - {s['id'] for s in catalog.get('sources', [])}
    if unknown:
        print('no such source: ' + ', '.join(sorted(unknown)))
        return 1
    for source in catalog.get('sources', []):
        if source['id'] in asked:
            print(source['id'], refresh(source, approve=source['id'] in (args.apply or [])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
