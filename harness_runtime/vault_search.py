"""Zero-dependency SQLite FTS5 search over vault notes, lessons, and symlink-resolved skills."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time

from .core import state_dir, vault_root
from .voice import load_voice_aliases, normalize_voice_text

_DEFAULT_SKILL_ROOTS = (
    '.agents/skills',
    '.config/opencode/skills',
    '.claude/skills',
    '.codex/skills',
    '.gemini/config/skills',
)
_STOP_FTS = frozenset({
    'the', 'and', 'for', 'with', 'that', 'this', 'from', 'into', 'what', 'when', 'where', 'why',
    'how', 'check', 'look', 'take', 'make', 'tell', 'give', 'show', 'read', 'reply', 'plain',
    'just', 'only', 'not', 'does', 'did', 'can', 'could', 'would', 'should', 'all', 'any', 'its',
})
_TOKEN_RE = re.compile(r'[A-Za-z0-9_]+')
_TITLE_RE = re.compile(r'(?m)^#\s+(.+)$')
_DESC_RE = re.compile(r'(?m)^description:\s*(.+)$')
_LESSON_RE = re.compile(r'^- \[\d+x,\s*\d{4}-\d\d-\d\d\]\s+(.+)$')


def _safe_read(path: Path, max_chars: int = 12_000) -> str:
    try:
        return path.read_text(encoding='utf-8', errors='replace')[:max_chars]
    except OSError:
        return ''


def _is_within(root_real: str, cand_real: str) -> bool:
    try:
        return os.path.commonpath([root_real, cand_real]) == root_real
    except ValueError:
        return False


def _collect_skills(roots: list[Path], max_depth: int = 2) -> list[tuple[str, Path]]:
    seen: dict[str, Path] = {}
    visited_dirs: set[str] = set()

    def walk(cur: Path, depth: int) -> None:
        if depth > max_depth or not cur.is_dir():
            return
        real_cur = os.path.realpath(cur)
        if real_cur in visited_dirs:
            return
        visited_dirs.add(real_cur)
        try:
            entries = sorted(cur.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for entry in entries:
            if entry.name.startswith('.'):
                continue
            try:
                real = entry.resolve(strict=True)
            except OSError:
                continue
            if not real.is_dir():
                continue
            skill_md = real / 'SKILL.md'
            if skill_md.is_file():
                if entry.name not in seen:
                    seen[entry.name] = skill_md
                continue
            if depth < max_depth:
                walk(real, depth + 1)

    for root in roots:
        walk(root, 0)
    return sorted(seen.items())


def _catalog_skill_roots(vault: Path | None, extra_skill_roots: list[Path] | None) -> list[Path]:
    roots: list[Path] = []
    if vault is not None:
        try:
            cat = json.loads((vault / 'skills.json').read_text(encoding='utf-8'))
            for raw in (cat.get('roots') or {}).values():
                if isinstance(raw, str) and raw.strip():
                    roots.append(Path(raw).expanduser())
        except (OSError, ValueError, AttributeError):
            pass
    if extra_skill_roots is None:
        home = Path.home()
        roots.extend(home / rel for rel in _DEFAULT_SKILL_ROOTS)
    else:
        roots.extend(Path(p).expanduser() for p in extra_skill_roots)
    return list(dict.fromkeys(roots))


def _walk_vault_md(vault: Path, max_depth: int = 3) -> list[Path]:
    """Walk vault markdown strictly confined inside vault, excluding archive/ and symlink loops."""
    found: list[Path] = []
    if not vault.is_dir():
        return found
    vault_real = os.path.realpath(vault)
    archive_real = os.path.join(vault_real, 'archive')
    root_lessons = os.path.join(vault_real, 'lessons.md')
    visited_dirs: set[str] = set()
    visited_files: set[str] = set()

    def walk(cur: Path, depth: int) -> None:
        if depth > max_depth:
            return
        real_cur = os.path.realpath(cur)
        if not _is_within(vault_real, real_cur) or _is_within(archive_real, real_cur) or real_cur in visited_dirs:
            return
        visited_dirs.add(real_cur)
        try:
            entries = sorted(cur.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for entry in entries:
            if entry.name.startswith('.'):
                continue
            try:
                real_str = os.path.realpath(entry)
            except OSError:
                continue
            if not _is_within(vault_real, real_str) or _is_within(archive_real, real_str):
                continue
            rel_parts = Path(os.path.relpath(real_str, vault_real)).parts
            if any(part.startswith('.') or part == 'archive' for part in rel_parts):
                continue
            if os.path.isdir(real_str):
                walk(Path(real_str), depth + 1)
            elif os.path.isfile(real_str) and real_str.endswith('.md') and real_str != root_lessons and real_str not in visited_files:
                visited_files.add(real_str)
                found.append(Path(real_str))

    walk(vault, 0)
    return found


def _fingerprint(vault_files: list[Path], lessons_file: Path | None, skills: list[tuple[str, Path]]) -> str:
    h = hashlib.sha256()
    items: list[Path] = list(vault_files) + [p for _, p in skills]
    if lessons_file is not None and lessons_file.is_file():
        items.append(lessons_file)
    for p in items:
        try:
            st = p.stat()
            h.update(f'{p}\0{st.st_mtime_ns}\0{st.st_size}\n'.encode('utf-8', 'replace'))
        except OSError:
            continue
    return h.hexdigest()


def _init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = NORMAL;
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS docs (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, slug TEXT NOT NULL,
            title TEXT NOT NULL, path TEXT NOT NULL, body TEXT NOT NULL
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
            id UNINDEXED, kind UNINDEXED, slug, title, body,
            tokenize = 'porter unicode61'
        );
        """
    )


def _rebuild(conn: sqlite3.Connection, vault: Path | None, vault_files: list[Path],
             lessons_file: Path | None, skills: list[tuple[str, Path]], fp: str) -> dict:
    counts = {'docs': 0, 'vault': 0, 'skills': 0, 'lessons': 0}
    vault_real = Path(os.path.realpath(vault)) if vault is not None else None
    with conn:
        conn.execute('DELETE FROM docs')
        conn.execute('DELETE FROM docs_fts')
        ins_doc = 'INSERT OR REPLACE INTO docs (id, kind, slug, title, path, body) VALUES (?, ?, ?, ?, ?, ?)'
        ins_fts = 'INSERT INTO docs_fts (id, kind, slug, title, body) VALUES (?, ?, ?, ?, ?)'

        def add(doc_id: str, kind: str, slug: str, title: str, path_str: str, body: str) -> None:
            conn.execute(ins_doc, (doc_id, kind, slug, title, path_str, body[:8000]))
            conn.execute(ins_fts, (doc_id, kind, slug.replace('-', ' '), title, body[:6000]))
            counts['docs'] += 1
            counts['vault' if kind == 'vault' else 'skills' if kind == 'skill' else 'lessons'] += 1

        for md in vault_files:
            text = _safe_read(md)
            if not text.strip():
                continue
            rel = md.relative_to(vault_real).as_posix() if vault_real is not None else md.name
            m = _TITLE_RE.search(text)
            add(f'vault:{rel}', 'vault', md.stem, m.group(1).strip() if m else md.stem, str(md), text)

        if lessons_file is not None and lessons_file.is_file():
            for idx, line in enumerate(_safe_read(lessons_file, 64_000).splitlines(), 1):
                m = _LESSON_RE.fullmatch(line.strip())
                if m:
                    body = m.group(1).strip()
                    add(f'lesson:{idx}', 'lesson', f'lesson-{idx}', body[:80], str(lessons_file), body)

        for slug, skill_md in skills:
            text = _safe_read(skill_md, 6000)
            if not text.strip():
                continue
            dm = _DESC_RE.search(text[:1200])
            add(f'skill:{slug}', 'skill', slug, dm.group(1).strip() if dm else slug, str(skill_md), text)

        conn.execute('INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)', ('fingerprint', fp))
        conn.execute('INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)', ('counts', json.dumps(counts)))
    return counts


def _fts_query(text: str) -> str:
    raw = [t.lower() for t in _TOKEN_RE.findall(text)]
    terms = [t for t in raw if len(t) >= 2 and t not in _STOP_FTS] or [t for t in raw if len(t) >= 2]
    dedup = list(dict.fromkeys(terms))[:12]
    return ' OR '.join(f'"{t}"*' if len(t) >= 4 else f'"{t}"' for t in dedup) if dedup else ''


def _open_and_query(db_path: Path, v_root: Path | None, vault_files: list[Path],
                    lessons_file: Path | None, skills: list[tuple[str, Path]], fp: str,
                    fts_q: str, kind: str | None, cap: int, reindex: bool) -> tuple[dict, bool, list[dict]]:
    conn = sqlite3.connect(str(db_path))
    try:
        _init_db(conn)
        row = conn.execute("SELECT value FROM meta WHERE key = 'fingerprint'").fetchone()
        cached = (not reindex) and row is not None and row[0] == fp
        if cached:
            crow = conn.execute("SELECT value FROM meta WHERE key = 'counts'").fetchone()
            counts = json.loads(crow[0]) if crow else {'docs': 0, 'vault': 0, 'skills': 0, 'lessons': 0}
        else:
            counts = _rebuild(conn, v_root, vault_files, lessons_file, skills, fp)
        hits: list[dict] = []
        if fts_q:
            sql = ('SELECT d.kind, d.slug, d.title, d.path, snippet(docs_fts, 4, "", "", " ... ", 18), bm25(docs_fts) '
                   'FROM docs_fts JOIN docs d ON d.id = docs_fts.id WHERE docs_fts MATCH ?')
            params: list = [fts_q]
            if kind in ('vault', 'skill', 'lesson'):
                sql += ' AND d.kind = ?'
                params.append(kind)
            sql += ' ORDER BY 6 LIMIT ?'
            params.append(cap)
            try:
                for r in conn.execute(sql, params).fetchall():
                    hits.append({'kind': r[0], 'slug': r[1], 'title': r[2], 'path': r[3],
                                 'excerpt': ' '.join(str(r[4] or '').split())[:240], 'score': round(float(r[5]), 4)})
            except sqlite3.OperationalError:
                hits = []
        return counts, cached, hits
    finally:
        conn.close()


def search(
    query: str, *, vault: Path | None = None, state_root: Path | None = None,
    kind: str | None = None, limit: int = 8, reindex: bool = False, extra_skill_roots: list[Path] | None = None,
) -> dict:
    """Search vault markdown (excluding archive/), lessons, and symlinked skills via SQLite FTS5."""
    t0 = time.monotonic()
    v_root = Path(vault).expanduser() if vault is not None else vault_root()
    if not v_root.is_dir():
        v_root = None
    s_root = Path(state_root).expanduser() if state_root is not None else state_dir()
    s_root.mkdir(parents=True, exist_ok=True)
    db_path = s_root / 'vault-fts5.db'

    vault_files = _walk_vault_md(v_root) if v_root is not None else []
    lessons_file = (v_root / 'lessons.md') if v_root is not None else None
    skills = _collect_skills(_catalog_skill_roots(v_root, extra_skill_roots))
    fp = _fingerprint(vault_files, lessons_file, skills)
    normalized = normalize_voice_text(query or '', load_voice_aliases(v_root))
    fts_q = _fts_query(normalized)
    cap = max(1, min(int(limit or 8), 50))

    try:
        counts, cached, hits = _open_and_query(db_path, v_root, vault_files, lessons_file, skills, fp, fts_q, kind, cap, reindex)
    except sqlite3.DatabaseError:
        for suf in ('', '-wal', '-shm'):
            Path(f'{db_path}{suf}').unlink(missing_ok=True)
        counts, cached, hits = _open_and_query(db_path, v_root, vault_files, lessons_file, skills, fp, fts_q, kind, cap, True)

    return {
        'query': query, 'normalized_query': normalized,
        'stats': {**counts, 'ms': round((time.monotonic() - t0) * 1000, 2), 'cached': cached},
        'hits': hits,
    }
