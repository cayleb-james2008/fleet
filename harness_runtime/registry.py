"""Local, review-gated shared capability registry.

SQLite serializes writers and commits publication/head updates atomically. The
registry is for trusted local collaborators, not a multi-tenant authorization
service. Hashes detect accidental corruption, not a malicious database owner.
Package contents are inert data: importing, reviewing and exporting never run it.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

KINDS = frozenset({"skill", "agent", "tool", "app"})
MAX_FILES = 256
MAX_ENTRIES = 1024
MAX_FILE_BYTES = 1024 * 1024
MAX_TOTAL_BYTES = 10 * 1024 * 1024
_IDENT = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?\Z")
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}\Z")
_COMPONENT = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.-]{0,127}\Z")
_RESERVED = frozenset({"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                       *(f"LPT{i}" for i in range(1, 10))})


class RegistryError(ValueError):
    """Invalid input, state transition, collision, or integrity failure."""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _text(value, label, limit=2048):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\x00" in value:
        raise RegistryError(f"{label} must be nonempty text of at most {limit} characters")
    return value.strip()


def _identity(kind, name, version=None):
    if kind not in KINDS:
        raise RegistryError("kind must be skill, agent, tool, or app")
    if not isinstance(name, str) or not _IDENT.fullmatch(name):
        raise RegistryError("name must be a lowercase hyphenated identifier (maximum 64 characters)")
    if version is not None and (not isinstance(version, str) or not _VERSION.fullmatch(version)):
        raise RegistryError("invalid version")


def _safe_component(component):
    return bool(_COMPONENT.fullmatch(component)) and ".." not in component and not component.endswith(".") and \
        component.split(".", 1)[0].upper() not in _RESERVED


def _snapshot(source):
    root = Path(source)
    if root.is_symlink() or not root.is_dir():
        raise RegistryError("source must be a non-symlink directory")
    files, total, seen = [], 0, set()
    def walk_error(exc):
        raise RegistryError("cannot traverse package directory") from exc
    for directory, dirs, names in os.walk(root, followlinks=False, onerror=walk_error):
        dirs.sort()
        names.sort()
        for component in dirs + names:
            if not _safe_component(component):
                raise RegistryError(f"unsafe package path component: {component!r}")
            path = Path(directory) / component
            key = path.relative_to(root).as_posix().casefold()
            if key in seen or len(seen) >= MAX_ENTRIES:
                raise RegistryError("package contains a case collision or too many paths")
            seen.add(key)
            if path.is_symlink():
                raise RegistryError("package symlinks are not accepted")
        for name in names:
            path = Path(directory) / name
            flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) |
                     getattr(os, "O_NONBLOCK", 0))
            try:
                fd = os.open(path, flags)
                with os.fdopen(fd, "rb") as stream:
                    info = os.fstat(stream.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
                        raise RegistryError("package files must be regular files no larger than 1 MiB")
                    data = stream.read(MAX_FILE_BYTES + 1)
            except OSError as exc:
                raise RegistryError(f"cannot read package file: {path.name}") from exc
            if len(data) > MAX_FILE_BYTES:
                raise RegistryError("package file exceeds 1 MiB")
            total += len(data)
            if total > MAX_TOTAL_BYTES or len(files) >= MAX_FILES:
                raise RegistryError("package exceeds file count or total size limit")
            files.append({"path": path.relative_to(root).as_posix(), "executable": bool(info.st_mode & stat.S_IXUSR),
                          "sha256": hashlib.sha256(data).hexdigest(), "content": base64.b64encode(data).decode("ascii")})
    if not files:
        raise RegistryError("package must contain at least one file")
    return files


def _digest(document):
    return hashlib.sha256(_json(document).encode("utf-8")).hexdigest()


def _public(document, revision, **extra):
    return {"kind": document["kind"], "name": document["name"], "version": document["version"],
            "author": document["author"], "provenance": document["provenance"], "revision": revision,
            "files": [{k: f[k] for k in ("path", "sha256", "executable")} for f in document["files"]], **extra}


def _read_document(encoded, revision):
    document = json.loads(encoded)
    if _digest(document) != revision:
        raise RegistryError("stored package integrity check failed")
    return document


class Registry:
    """A durable registry at a caller-selected local SQLite database path."""

    def __init__(self, db_path):
        self.db_path = Path(db_path)
        if str(db_path) == ":memory:":
            raise RegistryError("the registry requires a durable database path")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if self.db_path.is_symlink():
            raise RegistryError("registry database cannot be a symlink")
        try:
            fd = os.open(self.db_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS drafts (
                    id TEXT PRIMARY KEY, document TEXT NOT NULL, revision TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('draft','reviewed','published')),
                    created_at TEXT NOT NULL, reviewer TEXT, notes TEXT, reviewed_at TEXT
                );
                CREATE TABLE IF NOT EXISTS revisions (
                    revision TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, version TEXT NOT NULL,
                    document TEXT NOT NULL, published_at TEXT NOT NULL, reviewer TEXT NOT NULL,
                    notes TEXT NOT NULL, UNIQUE(kind,name,version)
                );
                CREATE TABLE IF NOT EXISTS heads (
                    kind TEXT NOT NULL, name TEXT NOT NULL, revision TEXT NOT NULL REFERENCES revisions(revision),
                    PRIMARY KEY(kind,name)
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, event TEXT NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL,
                    revision TEXT NOT NULL, occurred_at TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS revisions_no_update BEFORE UPDATE ON revisions
                    BEGIN SELECT RAISE(ABORT, 'published revisions are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS revisions_no_delete BEFORE DELETE ON revisions
                    BEGIN SELECT RAISE(ABORT, 'published revisions are immutable'); END;
            """)

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(str(self.db_path), timeout=30)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def create_draft(self, kind, name, version, source, provenance, author):
        _identity(kind, name, version)
        if version is None:
            raise RegistryError("version is required")
        document = {"kind": kind, "name": name, "version": version,
                    "provenance": _text(provenance, "provenance"), "author": _text(author, "author", 256),
                    "files": _snapshot(source)}
        revision, draft_id, created = _digest(document), str(uuid.uuid4()), _now()
        with self._connect() as db:
            db.execute("INSERT INTO drafts(id,document,revision,state,created_at) VALUES (?,?,?,'draft',?)",
                       (draft_id, _json(document), revision, created))
        return _public(document, revision, draft_id=draft_id, state="draft", created_at=created)

    def list_drafts(self):
        with self._connect() as db:
            rows = db.execute("SELECT * FROM drafts ORDER BY created_at,id").fetchall()
        return [_public(_read_document(row["document"], row["revision"]), row["revision"],
                        draft_id=row["id"], state=row["state"], created_at=row["created_at"],
                        reviewer=row["reviewer"], notes=row["notes"], reviewed_at=row["reviewed_at"]) for row in rows]

    def get_draft(self, draft_id):
        with self._connect() as db:
            row = db.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if not row:
            raise RegistryError("draft not found")
        document = _read_document(row["document"], row["revision"])
        return _public(document, row["revision"], draft_id=row["id"], state=row["state"],
                       reviewer=row["reviewer"], notes=row["notes"], created_at=row["created_at"])

    def review(self, draft_id, reviewer, notes):
        reviewer, notes = _text(reviewer, "reviewer", 256), _text(notes, "review notes")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
            if not row or row["state"] != "draft":
                raise RegistryError("draft not found or no longer awaiting review")
            document = _read_document(row["document"], row["revision"])
            reviewed_at = _now()
            db.execute("UPDATE drafts SET state='reviewed',reviewer=?,notes=?,reviewed_at=? WHERE id=?",
                       (reviewer, notes, reviewed_at, draft_id))
        return _public(document, row["revision"], draft_id=draft_id, state="reviewed", reviewer=reviewer,
                       notes=notes, reviewed_at=reviewed_at)

    def publish(self, draft_id):
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
            if not row or row["state"] != "reviewed":
                raise RegistryError("publication requires an explicitly reviewed draft")
            document = _read_document(row["document"], row["revision"])
            existing = db.execute("SELECT revision FROM revisions WHERE kind=? AND name=? AND version=?",
                                  (document["kind"], document["name"], document["version"])).fetchone()
            if existing:
                raise RegistryError("that capability version is already published and cannot be replaced")
            published = _now()
            db.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?,?,?)", (row["revision"], document["kind"],
                       document["name"], document["version"], row["document"], published, row["reviewer"], row["notes"]))
            db.execute("INSERT INTO heads VALUES (?,?,?) ON CONFLICT(kind,name) DO UPDATE SET revision=excluded.revision",
                       (document["kind"], document["name"], row["revision"]))
            db.execute("UPDATE drafts SET state='published' WHERE id=?", (draft_id,))
            db.execute("INSERT INTO events(event,kind,name,revision,occurred_at) VALUES ('publish',?,?,?,?)",
                       (document["kind"], document["name"], row["revision"], published))
        return _public(document, row["revision"], state="published", reviewer=row["reviewer"],
                       notes=row["notes"], published_at=published, active=True)

    def list_revisions(self, kind=None, name=None):
        if kind is not None and kind not in KINDS:
            raise RegistryError("invalid kind")
        if name is not None and (not isinstance(name, str) or not _IDENT.fullmatch(name)):
            raise RegistryError("invalid name")
        with self._connect() as db:
            rows = db.execute("""SELECT r.*,h.revision AS active_revision FROM revisions r
                LEFT JOIN heads h ON h.kind=r.kind AND h.name=r.name
                WHERE (? IS NULL OR r.kind=?) AND (? IS NULL OR r.name=?)
                ORDER BY r.kind,r.name,r.published_at,r.version""", (kind, kind, name, name)).fetchall()
        return [_public(_read_document(row["document"], row["revision"]), row["revision"],
                        reviewer=row["reviewer"], notes=row["notes"], published_at=row["published_at"],
                        active=row["active_revision"] == row["revision"]) for row in rows]

    def _get_row(self, kind, name, version):
        _identity(kind, name, version)
        with self._connect() as db:
            if version is None:
                row = db.execute("""SELECT r.*,1 AS active FROM heads h JOIN revisions r ON r.revision=h.revision
                    WHERE h.kind=? AND h.name=?""", (kind, name)).fetchone()
            else:
                row = db.execute("""SELECT r.*,h.revision=r.revision AS active FROM revisions r
                    LEFT JOIN heads h ON r.kind=h.kind AND r.name=h.name
                    WHERE r.kind=? AND r.name=? AND r.version=?""", (kind, name, version)).fetchone()
        if not row:
            raise RegistryError("published capability not found")
        return row, _read_document(row["document"], row["revision"])

    def get(self, kind, name, version=None):
        row, document = self._get_row(kind, name, version)
        return _public(document, row["revision"], reviewer=row["reviewer"], notes=row["notes"],
                       published_at=row["published_at"], active=bool(row["active"]))

    def rollback(self, kind, name, version):
        _identity(kind, name, version)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM revisions WHERE kind=? AND name=? AND version=?",
                             (kind, name, version)).fetchone()
            if not row:
                raise RegistryError("published capability version not found")
            document = _read_document(row["document"], row["revision"])
            db.execute("UPDATE heads SET revision=? WHERE kind=? AND name=?", (row["revision"], kind, name))
            db.execute("INSERT INTO events(event,kind,name,revision,occurred_at) VALUES ('rollback',?,?,?,?)",
                       (kind, name, row["revision"], _now()))
        return _public(document, row["revision"], active=True, published_at=row["published_at"])

    def history(self, kind, name):
        """Return publication and active-revision changes in commit order."""
        _identity(kind, name)
        with self._connect() as db:
            rows = db.execute("""SELECT e.event,e.revision,e.occurred_at,r.version FROM events e
                JOIN revisions r ON r.revision=e.revision WHERE e.kind=? AND e.name=? ORDER BY e.id""",
                              (kind, name)).fetchall()
        return [dict(row) for row in rows]

    def export(self, kind, name, destination, version=None):
        row, document = self._get_row(kind, name, version)
        return self._export_document(document, row["revision"], destination)

    def export_draft(self, draft_id, destination):
        """Export the frozen draft for inspection before a reviewer approves it."""
        with self._connect() as db:
            row = db.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if not row:
            raise RegistryError("draft not found")
        document = _read_document(row["document"], row["revision"])
        return self._export_document(document, row["revision"], destination)

    def _export_document(self, document, revision, destination):
        destination = Path(destination)
        try:
            destination.mkdir(mode=0o700)
        except FileExistsError as exc:
            raise RegistryError("export destination already exists") from exc
        try:
            for entry in document["files"]:
                # Revalidate persisted paths as defense in depth before writing.
                parts = entry["path"].split("/")
                if any(not _safe_component(p) for p in parts):
                    raise RegistryError("unsafe path in stored package")
                data = base64.b64decode(entry["content"], validate=True)
                if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                    raise RegistryError("stored file integrity check failed")
                output = destination.joinpath(*parts)
                output.parent.mkdir(parents=True, exist_ok=True)
                with output.open("xb") as stream:
                    stream.write(data)
                if entry["executable"]:
                    output.chmod(0o700)
        except Exception:
            shutil.rmtree(destination)
            raise
        return _public(document, revision, destination=str(destination))
