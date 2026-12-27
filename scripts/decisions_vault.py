"""Vault context assembly, strategic-spine pointers, and Jaccard deduplication for SessionStart hooks."""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys

REPEAT_RE = re.compile(r'^- \[(\d+)x,\s*\d{4}-\d\d-\d\d\]\s+(.+)$')
LESSON_TAG_RE = re.compile(r'^\[([a-z0-9-]+)\]\s+')
_WORD_RE = re.compile(r'[a-z0-9]{3,}')

# proposed(mahoraga, 2026-12-12), for the owner's "every session in the future just be as simple as possible":
# bytes for the header, global decisions, project notes, lessons and any app note (the OpenCode pane line).
# The notes stay whole on disk and a cut says where to read on.
INJECT_BUDGET = 6000
GLOBAL_SHARE = 2000
LESSONS_SHARE = 1200
PANE_NOTE = (
    'FLEET WATCH PANE (owner, 2026-12-09): before substantive work, open '
    'http://127.0.0.1:18430/?conversationId=<root-id> beside the chat (root id: $OPENCODE_SESSION_ID; '
    'run `fleet ui` if /api/health is down) and check it shows this session. If the browser is unavailable, say so once.'
)


def _git_common_dir(path: Path) -> Path | None:
    """Resolve Git's local worktree metadata without invoking Git or reading its database."""
    try:
        for parent in (path, *path.parents):
            dotgit = parent / '.git'
            if dotgit.is_dir():
                return dotgit.resolve()
            if dotgit.is_file():
                pointer = dotgit.read_text(encoding='utf-8').strip()
                if not pointer.startswith('gitdir: '):
                    return None
                gitdir = (parent / pointer[8:]).resolve()
                common = gitdir / 'commondir'
                return (gitdir / common.read_text(encoding='utf-8').strip()).resolve() if common.is_file() else gitdir
    except (OSError, UnicodeError, ValueError):
        return None
    return None


def _vault_root() -> Path | None:
    try:
        plugin_root = Path(__file__).resolve().parent.parent
        if str(plugin_root) not in sys.path:
            sys.path.insert(0, str(plugin_root))
        from harness_runtime.core import vault_root  # noqa: E402
        root = vault_root()
    except Exception:
        return None
    return root if (root / 'Home.md').is_file() else None


def _frontmatter(text: str) -> tuple[dict, str]:
    """Tiny YAML subset: `key: value` and `key:` followed by `  - item` lines."""
    if not text.startswith('---\n'):
        return {}, text
    end = text.find('\n---\n', 4)
    if end == -1:
        return {}, text
    meta: dict = {}
    key = None
    for line in text[4:end].splitlines():
        if line.startswith('  - ') and key:
            meta.setdefault(key, [])
            if isinstance(meta[key], list):
                meta[key].append(line[4:].strip())
        elif ':' in line and not line.startswith(' '):
            key, _, value = line.partition(':')
            key, value = key.strip(), value.strip()
            meta[key] = value if value else []
    return meta, text[end + 5:]


def _above_log(body: str) -> str:
    cut = re.search(r'(?m)^## Log\s*$', body)
    return (body[: cut.start()] if cut else body).strip()


def _now_section(body: str) -> str:
    match = re.search(r'(?ms)^## Now\s*\n(.*?)(?=^## |\Z)', body)
    return match.group(1).strip() if match else ''


def _matching_notes(vault: Path, cwd: Path | None) -> list[tuple[str, Path, dict, str]]:
    if cwd is None:
        return []
    cwd_common = _git_common_dir(cwd)
    found = []
    for note in sorted((vault / 'projects').glob('*.md')):
        try:
            meta, body = _frontmatter(note.read_text(encoding='utf-8'))
        except OSError:
            continue
        paths = meta.get('paths') if isinstance(meta.get('paths'), list) else []
        best = -1
        for raw in paths:
            try:
                root = Path(raw).expanduser().resolve()
            except OSError:
                continue
            if cwd == root or cwd.is_relative_to(root):
                best = max(best, len(str(root)))
            elif cwd_common is not None and (root / '.git').exists() and cwd_common == _git_common_dir(root):
                best = max(best, len(str(root)))
        if best >= 0:
            found.append((best, -len(paths), meta.get('name') or note.stem, note, meta, body))
    found.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [(name, note, meta, body) for _, _, name, note, meta, body in found]


def _vault_lessons(text: str, names: set[str], limit: int = 8) -> str:
    keep = []
    for line in text.splitlines():
        match = REPEAT_RE.fullmatch(line.strip())
        if not match:
            continue
        tag = LESSON_TAG_RE.match(match.group(2))
        if tag and tag.group(1) not in names:
            continue
        keep.append(line.strip())
        if len(keep) >= limit:
            break
    return '\n'.join(keep)


def _fit(text: str, budget: int, marker: str) -> str:
    """Keep whole lines while they fit; end with the marker when something was cut."""
    if len(text.encode()) <= budget:
        return text
    room = budget - len(marker.encode()) - 1
    kept, used = [], 0
    for line in text.splitlines():
        size = len(line.encode()) + 1
        if used + size > room:
            break
        kept.append(line)
        used += size
    while kept and not kept[-1].strip():
        kept.pop()
    return '\n'.join(kept + [marker]) if len(kept) > 1 else ''


def _short(path: Path) -> str:
    home = str(Path.home())
    text = str(path)
    return '~' + text[len(home):] if text.startswith(home) else text


def _find_repo_root(cwd: Path | None) -> Path | None:
    """Return the nearest ancestor holding .git (or cwd itself if it is a folder)."""
    if cwd is None or not cwd.is_dir():
        return None
    home = Path.home().resolve()
    for parent in (cwd, *cwd.parents):
        if parent == Path('/'):
            break
        if (parent / '.git').exists():
            return parent
        if parent == home:
            break
    return cwd


def _repo_spine_note(cwd: Path | None) -> str | None:
    """Emit a compact (~<=120B) pointer when repo Strategic Spine files exist."""
    root = _find_repo_root(cwd)
    if root is None:
        return None
    found: list[str] = []
    for fname in ('GLOSSARY.md', 'CODING_STANDARDS.md', 'SCOPE.md'):
        if (root / fname).is_file():
            found.append(fname)
    if (root / 'docs' / 'adr').is_dir():
        found.append('docs/adr/')
    if not found:
        return None
    line = f"REPO SPINE: {', '.join(found)} — read before design/review."
    return line if len(line.encode('utf-8')) <= 140 else f"REPO SPINE: {', '.join(found[:3])} — read first."


def dedup_bullets(candidates: list[str], existing_text: str = '', threshold: float = 0.55) -> list[str]:
    """Filter recalled facts whose token set overlaps existing context or earlier bullets."""
    base_lines = [set(_WORD_RE.findall(ln.lower())) for ln in existing_text.splitlines() if ln.strip()]
    base_lines = [s for s in base_lines if len(s) >= 3]
    kept: list[str] = []
    kept_sets: list[set[str]] = []
    for text in candidates:
        tokens = set(_WORD_RE.findall(text.lower()))
        if not tokens:
            continue
        is_dup = False
        for ref in base_lines + kept_sets:
            overlap = len(tokens & ref) / max(1, len(tokens | ref))
            if overlap >= threshold or (len(tokens) >= 4 and len(tokens & ref) / len(tokens) >= 0.8):
                is_dup = True
                break
        if not is_dup:
            kept.append(text)
            kept_sets.append(tokens)
    return kept


def build_vault_context(vault: Path, payload: dict, reserve: int = 0, *,
                        extract_cwd=None, promote_notice=None, recall_fn=None) -> str:
    cwd = extract_cwd(payload) if extract_cwd else None
    notes = _matching_notes(vault, cwd)
    names = {name for name, *_ in notes}
    head = f'VAULT (memory for every app): {_short(vault)}, start at Home.md.'
    if notes:
        head += ' Project notes for this folder: ' + ', '.join(_short(n) for _, n, _, _ in notes) + '.'
    else:
        head += " No project note matches this folder; before project work, read that project's note under projects/ (listed in Home.md)."
    head += " Compound step: update the note's Status and Next, add new decisions in the user's words with the date, and put harness friction in inbox.md."
    parts = [head]
    spine = _repo_spine_note(cwd)
    if spine:
        parts.append(spine)
    try:
        _, body = _frontmatter((vault / 'decisions.md').read_text(encoding='utf-8'))
        now = _now_section(body)
        if now:
            # proposed(mahoraga, 2026-12-12), from the vault decisions.md wording: settled choices are acted on, not re-asked
            block = _fit('GLOBAL DECISIONS (settled; act on them, never re-ask):\n' + now, GLOBAL_SHARE,
                         f"[more in {_short(vault / 'decisions.md')}]")
            if block:
                parts.append(block)
    except OSError:
        pass
    lessons_path = vault / 'lessons.md'
    try:
        lessons_text = lessons_path.read_text(encoding='utf-8')
    except OSError:
        lessons_text = ''
    picked = _vault_lessons(lessons_text, names)
    lessons_block = ''
    if picked:
        lessons_block = _fit('LESSONS (ranked; apply the ones that fit, and put them in worker briefs):\n' + picked,
                             LESSONS_SHARE, f'[more in {_short(lessons_path)}]')
    budget = INJECT_BUDGET - reserve - sum(len(p.encode()) + 2 for p in parts) - (len(lessons_block.encode()) + 2 if lessons_block else 0)

    def pointer(name, note):
        return f'PROJECT NOTE {name}: read {_short(note)} (no room left to inline it).'

    for i, (name, note, _, body) in enumerate(notes):
        later = sum(len(pointer(n, path).encode()) + 2 for n, path, _, _ in notes[i + 1:])
        block = _fit(f'PROJECT NOTE {name} ({_short(note)}):\n{_above_log(body)}', budget - later,
                     f'[cut to fit: read the rest of {_short(note)}]') or pointer(name, note)
        parts.append(block)
        budget -= len(block.encode()) + 2
    tail = [lessons_block] if lessons_block else []
    promo = promote_notice(lessons_text) if (promote_notice and lessons_text) else None
    if promo and budget - len(promo.encode()) > 0:
        tail.append(promo)
    limit = INJECT_BUDGET - reserve - sum(len(t.encode()) + 2 for t in tail)
    capped = '\n\n'.join(parts)
    if len(capped.encode()) > limit:
        capped = _fit(capped, limit, f"[cut to fit: read {_short(vault / 'Home.md')}]")
    parts = ([capped] if capped else []) + tail
    for _, _, meta, _ in notes:
        preset = meta.get('preset')
        if isinstance(preset, str) and preset:
            path = Path(preset).expanduser()
            try:
                text = path.read_text(encoding='utf-8').strip()
                parts.append(f'GAME PRODUCTION PRESET ({_short(path)}; overrides conflicting default and historical recalled art and game guidance):\n\n{text}')
            except OSError:
                # proposed(mahoraga, 2026-12-10), kept from the pre-vault hook: a missing preset is said out loud
                parts.append(f'GAME PRESET MISSING: {_short(path)}. Do not generate or add game content until the preset is restored.')
            break
    if os.environ.get('HARNESS_SESSION_RECALL') == '1' and recall_fn:
        recalled = recall_fn(cwd, existing_text='\n\n'.join(parts))
        if recalled:
            parts.append(recalled)
    return '\n\n'.join(parts)
