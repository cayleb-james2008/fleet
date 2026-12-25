"""Which skills a request needs, and the short note that names them. See skill_router.py."""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from harness_runtime.core import SKILL_CALL_RE as _SKILL_CALL_RE  # noqa: E402
from skill_catalog import skill_path  # noqa: E402


_EXPLICIT_SKILL_PATH = re.compile(
    r'''(?:^|[\s(\['"`])(?:~|/home/[^/\s]+)?/[^\s)\]'"]*/skills/([A-Za-z0-9._-]+)(?:/(?:SKILL\.md)?)?(?:[\s)\]'"]|$)'''
)
_URL_RE = re.compile(r'https?://\S+')
_FILE_PATH_RE = re.compile(r'(?:~|/home/[^/\s]+|/usr|/etc|/var|/tmp)/[^\s)\]\'"]+')
_CLAUSE_SPLIT_RE = re.compile(r'[.!?]+(?=\s|$)|\n+|\s+--\s+')  # a sentence ends before a space: next.js and a.canvas stay whole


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


def _clauses(prompt: str) -> list[str]:
    cleaned = _sanitize_prompt(prompt)
    return [c.strip() for c in _CLAUSE_SPLIT_RE.split(cleaned) if c.strip()] or [cleaned]


def ranked(catalog: dict, prompt: str, cwd: Path) -> list[dict]:
    """Every category that fits one request, strongest first. A folder marker counts as one hit; `files` only break ties."""
    raw_prompt = prompt or ''
    if _has_explicit_skill(catalog, raw_prompt):
        return []
    clauses = _clauses(raw_prompt)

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
    return [item[-1] for item in sorted(scored, key=lambda item: item[:3])]


def match(catalog: dict, prompt: str, cwd: Path, fits: list[dict] | None = None) -> list[dict]:
    """The few categories to read for one request, out of all that fit (`fits`, when the caller has them already)."""
    if _has_explicit_skill(catalog, prompt or ''):
        return []
    max_cats = catalog.get('max_categories', 3)
    matched = (ranked(catalog, prompt, cwd) if fits is None else fits)[:max_cats]
    clauses = _clauses(prompt or '')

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


ALSO_NAMED = 5


def _also(catalog: dict, rest: list[dict], seen: set[str]) -> str:
    """The categories that fit too but lost their place: named with one path, so no skill vanishes as the shelf grows."""
    named = []
    for category in rest:
        path = next((p for p in (skill_path(catalog, ref) for ref in category['read']) if str(p) not in seen and p.is_file()), None)
        if path:
            named.append(f"{category['name']} ({str(path).replace(str(Path.home()), '~', 1)})")
    if not named:
        return ''
    more = f'; and {len(named) - ALSO_NAMED} more' if len(named) > ALSO_NAMED else ''
    return '- fits too, open it if those do not cover the job: ' + '; '.join(named[:ALSO_NAMED]) + more


def note(catalog: dict, categories: list[dict], seen: set[str], fits: list[dict] | tuple = ()) -> str:
    """One line per category with readable SKILL.md paths (expanding user-invoked/delegated skills), and one line for
    whatever else `fits`."""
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
    others = _also(catalog, [c for c in fits if c not in categories], seen)
    if others:
        lines.append(others)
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
