#!/usr/bin/env python3
"""External OpenCode swarm-ledger sync (polling bridge).

Why this exists: the in-process Fleet plugin only learns session info when its
setup runs, and a long-lived OpenCode service does not re-setup plugin
instances on reload/touch in this build — so ledgers stay bare until restart.
This poller derives the ledgers directly from the session API every few
seconds and is the canonical writer for the files the Fleet pane reads:

  brain/<root>/.system_generated/swarm/members.json   roster (canonical bytes shared with the JS bridge)
  brain/<root>/.system_generated/swarm/board.jsonl    dispatch/completion posts derived verbatim from messages
  brain/<root>/.system_generated/swarm/plan.json      latest root todowrite, when present
  brain/<member>/.system_generated/logs/transcript.jsonl  Antigravity-shaped steps from real messages

The transcript files are what make the pane truthful: swarm_store derives
per-member status/activity/recent-tools/tokens from them exactly as it does
for Antigravity. Only sessions inside the retention window (default 7 days,
plus busy sessions, plus ancestors/descendants of those) are kept as members;
stale brain directories are moved to brain-archive/ instead of flooding the
pane picker. Messages are fetched only for sessions changed since the last
fetch and inside the fetch window (default 24h, or busy).

Nothing is polled unless the pane has a viewer (see sync_idle.py).

Auth: loopback service password from ~/.config/opencode/service.json (Basic
auth, never printed). Base URL from `opencode service status` or
FLEET_OPENCODE_SERVICE_URL. Swarm root from FLEET_OPENCODE_SWARM_ROOT or
$XDG_DATA_HOME/unified-agent-harness/opencode-swarm (same as the JS bridge).
The JS in-process bridge writes the identical members.json byte format
(change-only), so the two writers converge instead of flip-flopping.
"""

from __future__ import annotations

import argparse
import base64
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves it off
import sync_idle  # noqa: E402

SESSION_ID_RE = re.compile(r"^ses_[A-Za-z0-9_-]+$")
DAY_MS = 24 * 3600 * 1000
WINDOW_DAYS = float(os.environ.get("FLEET_OPENCODE_SYNC_WINDOW_DAYS", "7"))
MESSAGE_FETCH_WINDOW_HOURS = float(os.environ.get("FLEET_OPENCODE_SYNC_FETCH_HOURS", "24"))
MESSAGE_TAIL_LIMIT = int(os.environ.get("FLEET_OPENCODE_SYNC_TAIL_LIMIT", "150"))
_REDACT_RE = re.compile(r"""(?ix)
    (?P<key>password|passwd|secret|token|api[_-]?key|access[_-]?token|client[_-]?secret|authorization)["']?
    \s*[:=]\s*["']?(?!(?i:bearer)\s)(?P<val>[^\s",}]+)
    | \b(?P<key2>password|passwd|secret|token|api[_-]?key|access[_-]?token|client[_-]?secret)\s+(?P<val2>[A-Za-z0-9_\-+./=]{8,})
    | \bBearer\s+(?P<val3>[A-Za-z0-9._\-+/=]{8,})
    """)


def swarm_root() -> Path:
    override = os.environ.get("FLEET_OPENCODE_SWARM_ROOT")
    if override:
        return Path(override).expanduser()
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return data / "unified-agent-harness" / "opencode-swarm"


def service_base() -> str:
    env = os.environ.get("FLEET_OPENCODE_SERVICE_URL")
    if env:
        return env.rstrip("/")
    try:
        out = subprocess.run(
            ["opencode", "service", "status"], capture_output=True, text=True, timeout=20
        ).stdout
    except Exception:
        out = ""
    match = re.search(r"https?://127\.0\.0\.1:\d+", out or "")
    if match:
        return match.group(0)
    raise SystemExit("could not discover OpenCode service URL (opencode service status)")


def service_password() -> str:
    path = Path.home() / ".config" / "opencode" / "service.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"cannot read service password at {path}: {exc}") from exc
    password = str(data.get("password") or "")
    if not password:
        raise SystemExit(f"no password in {path}")
    return password


def _auth_header(password: str) -> str:
    return "Basic " + base64.b64encode(f"opencode:{password}".encode()).decode()


def _get_json(base: str, password: str, path: str):
    req = urllib.request.Request(base + path, headers={"Authorization": _auth_header(password)})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_sessions(base: str, password: str) -> list[dict]:
    sessions: list[dict] = []
    cursor: str | None = None
    for _ in range(5):
        url = f"{base}/api/session?limit=200"
        if cursor:
            url += f"&cursor={urllib.parse.quote(cursor)}"
        req = urllib.request.Request(url, headers={"Authorization": _auth_header(password)})
        with urllib.request.urlopen(req, timeout=15) as resp:
            page = json.loads(resp.read().decode("utf-8"))
        items = page.get("data") if isinstance(page, dict) else page
        if isinstance(items, list):
            sessions.extend(s for s in items if isinstance(s, dict))
        cursor = (page.get("cursor") or {}).get("next") if isinstance(page, dict) else None
        if not cursor:
            break
    return sessions


def _msg_created_ms(msg: dict) -> int:
    info = msg.get("info") if isinstance(msg.get("info"), dict) else msg
    t = info.get("time") or msg.get("time") or {}
    try:
        return int(t.get("created") or 0)
    except (TypeError, ValueError):
        return 0


def fetch_messages(base: str, password: str, sid: str, limit: int | None = None) -> list[dict]:
    """Newest-tail messages in chronological order (API returns newest first)."""
    lim = MESSAGE_TAIL_LIMIT if limit is None else limit
    page = _get_json(base, password, f"/api/session/{sid}/message?limit={int(lim)}")
    items = page.get("data") if isinstance(page, dict) else page
    if not isinstance(items, list):
        return []
    msgs = [m for m in items if isinstance(m, dict)]
    msgs.sort(key=lambda m: (_msg_created_ms(m), str(m.get("id") or (m.get("info") or {}).get("id") or "")))
    return msgs


def fetch_active_ids(base: str, password: str) -> set[str] | None:
    try:
        page = _get_json(base, password, "/api/session/active")
    except Exception:
        return None
    data = page.get("data") if isinstance(page, dict) else page
    if isinstance(data, dict):
        return {str(k) for k in data.keys() if SESSION_ID_RE.match(str(k))}
    if isinstance(data, list):
        out: set[str] = set()
        for item in data:
            sid = str(item.get("id") if isinstance(item, dict) else item or "")
            if SESSION_ID_RE.match(sid):
                out.add(sid)
        return out
    return None


class HttpFetcher:
    def __init__(self, base: str, pw: str):
        self.base = base
        self.pw = pw

    def sessions(self) -> list[dict]:
        return fetch_sessions(self.base, self.pw)

    def fetch_messages(self, sid: str) -> list[dict]:
        return fetch_messages(self.base, self.pw, sid)

    def active_ids(self) -> set[str] | None:
        return fetch_active_ids(self.base, self.pw)


def model_str(session: dict) -> str:
    model = session.get("model")
    if isinstance(model, str):
        return model
    if isinstance(model, dict):
        text = f"{model.get('providerID') or model.get('providerId') or ''}/{model.get('id') or model.get('modelID') or model.get('modelId') or ''}"
        if model.get("variant"):
            text += f"#{model['variant']}"
        return text.strip("/")
    meta = session.get("metadata") if isinstance(session.get("metadata"), dict) else {}
    return model_str(meta) if meta else ""


def is_busy(session: dict, active_ids: set[str] | None = None, now_ms: int | None = None) -> bool:
    sid = str(session.get("id") or "")
    if active_ids is not None and sid in active_ids:
        return True
    times = session.get("time") or {}
    busy, idle = times.get("busy") or 0, times.get("idle") or 0
    busy_clock = bool(busy) and busy > idle
    if times.get("archived"):
        if not busy_clock:
            return False
        if now_ms is not None and (now_ms - _session_updated_ms(session)) > 15 * 60 * 1000:
            return False
        return True
    return busy_clock


def root_of(session: dict, by_id: dict[str, dict]) -> str:
    seen: set[str] = set()
    cur = session
    while True:
        parent = cur.get("parentID") or cur.get("parentId")
        if not parent or parent in seen:
            return str(cur.get("id") or "")
        seen.add(str(cur.get("id")))
        nxt = by_id.get(parent)
        if nxt is None:
            return str(parent)
        cur = nxt


def name_for(session: dict, used: set[str]) -> str:
    base = str(session.get("agent") or ("worker" if (session.get("parentID") or session.get("parentId")) else "coordinator"))
    base = re.sub(r"[^A-Za-z0-9_.-]+", "-", base).strip("-") or "agent"
    name = base
    sid = str(session.get("id") or "")
    if name in used:
        name = f"{base}-{sid[-4:]}"
    counter = 2
    while name in used:
        name = f"{base}-{sid[-4:]}-{counter}"
        counter += 1
    used.add(name)
    return name


def _session_updated_ms(session: dict) -> int:
    t = session.get("time") or {}
    try:
        return int(t.get("updated") or t.get("created") or 0)
    except (TypeError, ValueError):
        return 0


def select_sessions(
    sessions: list[dict],
    now_ms: int,
    window_days: float = WINDOW_DAYS,
    active_ids: set[str] | None = None,
) -> dict[str, dict]:
    """Retention window: recent or busy sessions, closed over ancestors/descendants."""
    by_id: dict[str, dict] = {}
    for s in sessions:
        sid = str(s.get("id") or "")
        if SESSION_ID_RE.match(sid):
            by_id[sid] = s
    window_ms = window_days * DAY_MS
    seeds = set()
    for sid, s in by_id.items():
        if (s.get("time") or {}).get("archived") and not is_busy(s, active_ids=active_ids, now_ms=now_ms):
            continue
        if (now_ms - _session_updated_ms(s)) <= window_ms:
            seeds.add(sid)
    children: dict[str, list[str]] = {}
    for sid, s in by_id.items():
        parent = str(s.get("parentID") or s.get("parentId") or "")
        if parent:
            children.setdefault(parent, []).append(sid)
    keep = set(seeds)
    stack = list(seeds)
    while stack:
        cur = stack.pop()
        s = by_id.get(cur)
        if s:
            parent = str(s.get("parentID") or s.get("parentId") or "")
            if parent in by_id and parent not in keep:
                keep.add(parent)
                stack.append(parent)
        for kid in children.get(cur, []):
            if kid not in keep:
                keep.add(kid)
                stack.append(kid)
    return {sid: by_id[sid] for sid in keep}


def canonical_members_payload(title: str, members: dict) -> str:
    """Byte-identical to the JS bridge: JSON.stringify(doc, null, 1) + newline, raw unicode."""
    return json.dumps({"title": title, "members": members}, indent=1, ensure_ascii=False) + "\n"


def member_entry(session: dict, root_id: str, busy: bool, last_read_seq: int = 0) -> dict:
    sid = str(session.get("id") or "")
    is_archived = bool((session.get("time") or {}).get("archived"))
    killed = is_archived and not busy
    running = busy and not killed
    return {
        "conversation_id": sid,
        "role": "coordinator" if sid == root_id else "worker",
        "desired_state": "KILLED" if killed else "RUNNING",
        "desired_model": model_str(session),
        "applied_model": model_str(session),
        "workspace_mode": "inherit",
        "phase": "KILLED" if killed else ("RUNNING" if running else "WAITING"),
        "wake_mode": "working" if running else "mentions",
        "wait_since": 0,
        "last_read_seq": int(last_read_seq or 0),
        "last_nudged_seq": 0,
        "last_park_blocked_seq": 0,
        "killed": killed,
        "model": model_str(session),
    }


def _group_sessions(kept: dict[str, dict], by_all: dict[str, dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for sid, s in kept.items():
        groups.setdefault(root_of(s, by_all), []).append(s)
    for root_id, members in groups.items():
        members.sort(key=lambda s: (str(s.get("id")) != root_id, str(s.get("id") or "")))
    return groups


def build_groups(kept: dict[str, dict], by_all: dict[str, dict], busy_by_id: dict[str, bool],
                 board_heads: dict[str, int] | None = None) -> dict[str, dict]:
    board_heads = board_heads or {}
    out: dict[str, dict] = {}
    for root_id, ordered in _group_sessions(kept, by_all).items():
        root_session = kept.get(root_id) or by_all.get(root_id) or {"id": root_id}
        members: dict[str, dict] = {}
        names: dict[str, str] = {}
        used: set[str] = set()
        for session in ordered:
            sid = str(session.get("id") or "")
            names[sid] = name_for(session, used)
        for session in ordered:
            sid = str(session.get("id") or "")
            members[names[sid]] = member_entry(session, root_id, bool(busy_by_id.get(sid, is_busy(session))),
                                               last_read_seq=board_heads.get(root_id, 0))
        title = _redact(str(root_session.get("title") or "OpenCode session"))
        out[root_id] = {"title": title, "members": members, "_session_ids": [str(s.get("id")) for s in ordered],
                        "_names": names}
    return out


def write_if_changed(path: Path, payload: str) -> bool:
    try:
        if path.exists() and path.read_text(encoding="utf-8") == payload:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.sync.{os.getpid()}.tmp"
    tmp.write_text(payload, encoding="utf-8")
    os.replace(tmp, path)
    return True


def write_group(root: Path, root_id: str, doc: dict) -> bool:
    swarm_dir = root / "brain" / root_id / ".system_generated" / "swarm"
    swarm_dir.mkdir(parents=True, exist_ok=True)
    changed = write_if_changed(swarm_dir / "members.json", canonical_members_payload(doc["title"], doc["members"]))
    meta = swarm_dir / "swarm.json"
    if not meta.exists():
        meta.write_text(json.dumps({"version": 1, "backend": "opencode", "swarm_id": root_id,
                                    "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}), encoding="utf-8")
        changed = True
    return changed


def remove_ghost(root: Path, session_id: str) -> bool:
    swarm_dir = root / "brain" / session_id / ".system_generated" / "swarm"
    removed = False
    for name in ("members.json", "swarm.json"):
        target = swarm_dir / name
        if target.exists():
            target.unlink()
            removed = True
    return removed


def gc_stale(root: Path, kept_ids: set[str], now_ms: int, window_days: float = WINDOW_DAYS,
             fetched_ids: set[str] | None = None) -> int:
    # Move brain dirs that are not in the kept set. Membership (not file
    # mtime) decides: old seeders wrote fresh members.json files for ancient
    # sessions, so mtime-based GC never fires. A 5m grace protects a session
    # the JS bridge in another window has just created/written.
    brain = root / "brain"
    if not brain.is_dir():
        return 0
    archive = root / "brain-archive"
    moved = 0
    grace_ms = 5 * 60 * 1000
    for entry in list(brain.iterdir()):
        if entry.name in kept_ids or not SESSION_ID_RE.match(entry.name) or not entry.is_dir():
            continue
        members = entry / ".system_generated" / "swarm" / "members.json"
        try:
            mtime_ms = int(members.stat().st_mtime * 1000)
        except OSError:
            try:
                mtime_ms = int(entry.stat().st_mtime * 1000)
            except OSError:
                continue
        if now_ms - mtime_ms <= grace_ms:
            continue
        if fetched_ids is not None and entry.name not in fetched_ids and now_ms - mtime_ms <= window_days * DAY_MS:
            # Beyond the fetch horizon (5 pages) but possibly still inside the
            # retention window by session age: do not archive on absence alone.
            continue
        archive.mkdir(parents=True, exist_ok=True)
        dest = archive / entry.name
        if dest.exists():
            stamp = _dt.datetime.now().strftime("%Y%m%d%H%M%S")
            dest = archive / f"{entry.name}-{stamp}"
        try:
            shutil.move(str(entry), str(dest))
            moved += 1
        except OSError:
            pass
    # Prune the archive itself: entries older than 30 days are deleted.
    if archive.is_dir():
        for entry in list(archive.iterdir()):
            try:
                if now_ms - int(entry.stat().st_mtime * 1000) > 30 * DAY_MS:
                    shutil.rmtree(entry, ignore_errors=True)
            except OSError:
                continue
    return moved


# ---------------------------------------------------------------- messages -> steps

def _unfold(msg: dict) -> dict:
    """Classic v1 messages wrap payload in info{}; v2 messages are flat. Return the flat-ish view."""
    info = msg.get("info") if isinstance(msg.get("info"), dict) else {}
    out = dict(msg)
    if info:
        for k in ("role", "time", "agent", "model", "tokens", "cost", "finish"):
            if k not in out and k in info:
                out[k] = info[k]
        out.setdefault("type", "assistant" if info.get("role") == "assistant" else "user")
    return out


def _msg_kind(msg: dict) -> str:
    m = _unfold(msg)
    t = str(m.get("type") or "")
    if t in ("user", "assistant", "idle"):
        return t
    role = str(m.get("role") or "")
    return "assistant" if role == "assistant" else "user"


def _parts(msg: dict) -> list[dict]:
    m = _unfold(msg)
    parts = m.get("content") or m.get("parts") or []
    return [p for p in parts if isinstance(p, dict)] if isinstance(parts, list) else []


def _part_text(part: dict) -> str:
    if isinstance(part.get("text"), str):
        return part["text"]
    content = part.get("content")
    if isinstance(content, str):
        return content
    return ""


def _msg_text(msg: dict) -> str:
    m = _unfold(msg)
    if isinstance(m.get("text"), str) and m["text"]:
        return m["text"]
    return "".join(_part_text(p) for p in _parts(m) if p.get("type") == "text")


def _tool_name(part: dict) -> str:
    return str(part.get("name") or part.get("tool") or "")


def _tool_input(part: dict) -> dict:
    state = part.get("state") if isinstance(part.get("state"), dict) else {}
    inp = state.get("input") if isinstance(state.get("input"), dict) else {}
    if not inp and isinstance(part.get("input"), dict):
        inp = part["input"]
    return inp


def _tool_status(part: dict) -> str:
    state = part.get("state") if isinstance(part.get("state"), dict) else {}
    return str(state.get("status") or "")


# Every match of _REDACT_RE contains one of these; most text has none.
_REDACT_HINT_RE = re.compile(r"(?i)passw|secret|token|api|authorization|bearer")


def _redact(line: str) -> str:
    if not _REDACT_HINT_RE.search(line):
        return line

    def repl(m: re.Match) -> str:
        if m.group("key"):
            return f"{m.group('key')}=REDACTED"
        if m.group("key2"):
            return f"{m.group('key2')} REDACTED"
        return "Bearer REDACTED"
    return _REDACT_RE.sub(repl, line)


_HOME_PATH_RE = re.compile(r"(?<![A-Za-z0-9_.:/-])(?:/home/[A-Za-z0-9._-]+|/Users/[A-Za-z0-9._-]+)")


def _mask_home(text: str) -> str:
    return _HOME_PATH_RE.sub("~", str(text or ""))


def _one_line(text: str, limit: int) -> str:
    out = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(out) > limit:
        out = out[: limit - 1].rstrip() + "…"
    return out


def _tool_summary_impl(name: str, inp: dict) -> str:
    if not isinstance(inp, dict):
        inp = {}

    def s(*keys):
        for k in keys:
            v = inp.get(k)
            if isinstance(v, str) and v.strip():
                return v
        return ""

    path = s("path", "filePath", "file_path", "filepath", "target", "TargetFile")
    base = Path(path).name if path else ""
    if name in ("execute", "shell", "bash", "terminal", "run"):
        code = s("code", "command", "CommandLine", "cmd")
        if not code.strip():
            return "Running Code Mode" if name == "execute" else name
        # Unwrap Code Mode shell/file/web/agent helpers so summaries show the real action.
        wrapped = (
            re.search(r"command\s*:\s*`([^`]*)`", code, re.S)
            or re.search(r'command\s*:\s*"([^"]*)"', code)
            or re.search(r"command\s*:\s*'([^']*)'", code)
        )
        if wrapped:
            code = wrapped.group(1)
        else:
            file_call = re.search(
                r'''tools\.(read|write|edit)\s*\(\s*\{[^}]*?\bpath\s*:\s*(?:[A-Za-z_]\w*\s*\+\s*)?['"`]([^'"`\n]+)['"`]''',
                code,
                re.S,
            )
            if file_call:
                verb = file_call.group(1).capitalize()
                target = Path(file_call.group(2)).name or file_call.group(2)
                return _one_line(f"{verb} {target}", 110)
            web_call = re.search(
                r'''tools\.websearch\s*\(\s*\{[^}]*?\bquery\s*:\s*['"`]([^'"`\n]+)['"`]''',
                code,
                re.S,
            )
            if web_call:
                return _one_line(f"Search web {web_call.group(1)}", 110)
            fetch_call = re.search(
                r'''tools\.(?:fetch|webfetch)\s*\(\s*\{[^}]*?\burl\s*:\s*['"`]([^'"`\n]+)['"`]''',
                code,
                re.S,
            )
            if fetch_call:
                return _one_line(f"Fetch {fetch_call.group(1)}", 110)
            if re.search(r"\bagent(?:\.start)?\s*\(", code):
                return "Delegate via Code Mode"
            partial_file = re.search(r"\btools\.(read|write|edit)\s*\(", code)
            if partial_file:
                return f"{partial_file.group(1).capitalize()} file via Code Mode"
            if re.search(r"\btools\.shell\s*\(", code):
                return "Run shell command via Code Mode"
            if re.search(r"\btools\.websearch\s*\(", code):
                return "Search web via Code Mode"
            if re.search(r"\btools\.(?:fetch|webfetch)\s*\(", code):
                return "Fetch URL via Code Mode"
        line = ""
        fallback_line = ""
        for part in code.splitlines():
            stripped = part.strip()
            if not stripped:
                continue
            if not fallback_line:
                fallback_line = stripped
            if re.match(r"^(?://|import\b|(?:const|let|var)\s+[A-Za-z_]\w*\s*=\s*(?:[^a-zA-Z0-9_]|\"|'|`|[A-Za-z_.\s]+;?$))", stripped) and "tools." not in stripped and "await " not in stripped:
                continue
            line = stripped
            break
        line = _redact(line or fallback_line)
        return _one_line(f"Run {line}", 110) if line else name
    if name == "read":
        return f"Read {base or path or 'file'}"
    if name == "write":
        return f"Write {base or path or 'file'}"
    if name in ("edit", "apply_patch", "patch"):
        return f"Edit {base or path or 'file'}"
    if name == "todowrite":
        todos = inp.get("todos") if isinstance(inp.get("todos"), list) else []
        return f"Update todo list ({len(todos)} items)"
    if name == "subagent":
        agent = s("agent") or "agent"
        desc = s("description", "prompt", "task")
        return _one_line(f"Delegate to {agent}: {desc.splitlines()[0] if desc else ''}", 130)
    if name == "skill":
        return f"Load skill {s('id', 'name') or name}"
    if name == "question":
        qs = inp.get("questions") if isinstance(inp.get("questions"), list) else []
        head = ""
        if qs and isinstance(qs[0], dict):
            head = str(qs[0].get("header") or qs[0].get("question") or "")
        return _one_line(f"Ask question: {head}", 110) if head else "Ask question"
    if name in ("grep", "search"):
        return _one_line(f"Search {s('pattern', 'query', 'Query')}", 110)
    if name == "websearch":
        return _one_line(f"Search web {s('query', 'Query')}", 110)
    if name in ("fetch", "webfetch"):
        return _one_line(f"Fetch {s('url', 'URL')}", 110)
    detail = s("description", "title", "prompt", "query", "pattern", "url", "command", "code")
    if detail:
        return _one_line(f"{name}: {detail.splitlines()[0]}", 110)
    return name


def tool_summary(name: str, inp: dict) -> str:
    return _redact(_tool_summary_impl(name, inp))


def _iso_from_ms(ms: int) -> str:
    dt = _dt.datetime.fromtimestamp(ms / 1000, tz=_dt.timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms % 1000:03d}Z"


def _board_time_from_ms(ms: int) -> str:
    return _dt.datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M:%S")


def _model_of(msg: dict) -> str:
    m = _unfold(msg)
    model = m.get("model")
    if isinstance(model, dict):
        text = f"{model.get('providerID') or model.get('providerId') or ''}/{model.get('id') or model.get('modelID') or model.get('modelId') or ''}"
        if model.get("variant"):
            text += f"#{model['variant']}"
        return text.strip("/")
    if isinstance(model, str):
        return model
    meta = m.get("metadata") if isinstance(m.get("metadata"), dict) else {}
    inner = meta.get("model") if isinstance(meta.get("model"), dict) else {}
    if inner:
        return _model_of({"model": inner})
    return ""


def _usage_of(msg: dict) -> dict | None:
    m = _unfold(msg)
    tok = m.get("tokens") if isinstance(m.get("tokens"), dict) else None
    if not tok:
        return None
    cache = tok.get("cache") if isinstance(tok.get("cache"), dict) else {}
    usage = {
        "input_tokens": int(tok.get("input") or 0),
        "output_tokens": int(tok.get("output") or 0),
        "cache_read_tokens": int(cache.get("read") or 0),
    }
    return usage if any(usage.values()) else None


def steps_from_messages(messages: list[dict]) -> list[dict]:
    steps: list[dict] = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        kind = _msg_kind(msg)
        created_ms = _msg_created_ms(msg)
        if kind == "user":
            text = _msg_text(msg)
            if not text.strip():
                continue
            steps.append({"type": "USER_INPUT", "step_index": len(steps),
                          "created_at": _iso_from_ms(created_ms), "content": _redact(text)[:4000]})
            continue
        if kind == "idle":
            # Session idle marker: terminal step so the pane reads waiting,
            # not working-forever on an unfinished tool-call step.
            steps.append({"type": "PLANNER_RESPONSE", "step_index": len(steps),
                          "created_at": _iso_from_ms(created_ms), "finish": "idle"})
            continue
        reasoning = "".join(_part_text(p) for p in _parts(msg) if p.get("type") == "reasoning").strip()
        text = "".join(_part_text(p) for p in _parts(msg) if p.get("type") == "text").strip()
        tool_calls = []
        for p in _parts(msg):
            if p.get("type") != "tool":
                continue
            tname = _tool_name(p)
            if not tname:
                continue
            tool_calls.append({"name": tname, "args": {"toolSummary": tool_summary(tname, _tool_input(p))}})
        err = _unfold(msg).get("error")
        if err and not reasoning and not text and not tool_calls:
            emsg = err.get("message") if isinstance(err, dict) else str(err)
            steps.append({"type": "ERROR_MESSAGE", "step_index": len(steps),
                          "created_at": _iso_from_ms(created_ms), "error": _redact(str(emsg or "Model error"))[:300]})
            continue
        if not reasoning and not text and not tool_calls:
            continue
        step: dict = {"type": "PLANNER_RESPONSE", "step_index": len(steps), "created_at": _iso_from_ms(created_ms)}
        model = _model_of(msg)
        if model:
            step["model"] = model
        usage = _usage_of(msg)
        if usage:
            step["usage"] = usage
        if reasoning:
            step["thinking"] = _redact(reasoning)[:8000]
        if text:
            step["content"] = _redact(text)[:8000]
        if tool_calls:
            step["tool_calls"] = tool_calls
        finish = _unfold(msg).get("finish")
        if isinstance(finish, str) and finish:
            step["finish"] = finish
        steps.append(step)
    return steps


_STATE_CACHE: dict[str, tuple[int, int, str]] = {}


def _transcript_state(root: Path, sid: str) -> str:
    """missing | terminal | working | other, from the last transcript line only."""
    path = root / "brain" / sid / ".system_generated" / "logs" / "transcript.jsonl"
    try:
        st = path.stat()
    except OSError:
        return "missing"
    hit = _STATE_CACHE.get(str(path))
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2]
    state = _read_transcript_state(path, st.st_size)
    _STATE_CACHE[str(path)] = (st.st_mtime_ns, st.st_size, state)
    return state


def _read_transcript_state(path: Path, size: int) -> str:
    try:
        if size == 0:
            return "missing"
        with path.open("rb") as fh:
            # A single step can be ~20KB (thinking+content caps); read a
            # generous tail so the last complete line is always in window.
            fh.seek(max(0, size - 262144))
            tail = fh.read().decode("utf-8", "replace").strip().splitlines()
    except OSError:
        return "missing"
    for line in reversed(tail):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if obj.get("type") == "PLANNER_RESPONSE" and obj.get("tool_calls"):
            return "working"
        if obj.get("type") == "PLANNER_RESPONSE":
            return "terminal"
        return "other"
    return "other"


def terminalize_steps(steps: list[dict], *, busy: bool, updated_ms: int) -> list[dict]:
    """Append an idle terminal step when a session ended mid-turn in the data
    (error/killed/no reply), so status derives waiting instead of working."""
    if busy or not steps:
        return list(steps)
    last = steps[-1]
    if last.get("type") == "PLANNER_RESPONSE" and not last.get("tool_calls"):
        return list(steps)
    out = list(steps)
    out.append({"type": "PLANNER_RESPONSE", "step_index": len(out),
                "created_at": _iso_from_ms(int(updated_ms or 0)), "finish": "idle"})
    return out


def derive_busy(session: dict, messages: list[dict] | None, now_ms: int | None = None, *, active: bool | None = None) -> bool:
    is_archived = bool((session.get("time") or {}).get("archived"))
    if active is False:
        return False
    if is_archived and active is not True and not is_busy(session, now_ms=now_ms):
        return False
    if not messages:
        return True if active is True else is_busy(session)
    for msg in reversed(messages):
        kind = _msg_kind(msg)
        if kind == "user":
            # A trailing user prompt with the session already idle (idle
            # timestamp set, not active, or untouched for 10m) means the agent
            # stopped before replying — not working forever.
            times = session.get("time") or {}
            if times.get("idle") and not is_busy(session) and active is not True:
                return False
            if now_ms is not None and now_ms - _session_updated_ms(session) > 10 * 60 * 1000 and active is not True:
                return False
            return True
        if kind == "idle":
            return False
        if any(_tool_status(p) == "running" for p in _parts(msg) if p.get("type") == "tool"):
            return True
        t = (_unfold(msg).get("time") or {})
        if not t.get("completed"):
            return True
        if str(_unfold(msg).get("finish") or "") == "tool-calls":
            return True
        return False
    return True if active is True else is_busy(session)


def effective_busy(session: dict, messages: list[dict] | None, now_ms: int | None = None, *, active: bool | None = None) -> bool:
    """Message-derived busy, converged with the JS bridge's session-clock busy."""
    is_archived = bool((session.get("time") or {}).get("archived"))
    if active is False:
        return False
    if active is True:
        return True
    if is_archived and not is_busy(session, now_ms=now_ms):
        return False
    if derive_busy(session, messages, now_ms, active=active):
        return True
    if messages and _msg_kind(messages[-1]) == "user":
        return False
    return is_busy(session)


def _transcript_conflicts(root: Path, sid: str, session: dict, *, active: bool | None = None, now_ms: int | None = None) -> bool:
    """On-disk transcript disagrees with live active/clock state: caller should refetch."""
    busy_clock = active if active is not None else is_busy(session)
    stale_idle = (
        active is False
        or ((session.get("time") or {}).get("idle") and not is_busy(session))
        or (active is None and now_ms is not None and now_ms - _session_updated_ms(session) > 10 * 60 * 1000)
    )
    state = _transcript_state(root, sid)
    if state == "terminal" and busy_clock:
        return True
    if state in ("working", "other") and not busy_clock and stale_idle:
        return True
    return False


_MAX_SCREENSHOT_BYTES = 8 * 1024 * 1024
_MIN_SCREENSHOT_BYTES = 1024
_MAX_SCREENSHOTS_PER_SESSION = 16
_DATA_IMG_RE = re.compile(r"^data:image/(png|jpe?g|webp);base64,([A-Za-z0-9+/=\s]+)$", re.I)
_FILE_IMG_RE = re.compile(r"""((?:file://)?/[^\s'"`<>|()]+?\.(?:png|jpe?g|webp))""", re.I)
_SENSITIVE_PATH_RE = re.compile(
    r"/(?:\.ssh|\.gnupg|\.talos-wallet|\.bifrost|\.mahoraga-backup|\.hermes|\.config/chromium|\.config/opencode)(?:/|$)"
)


def _image_ext_from_magic(raw: bytes) -> str | None:
    if len(raw) < _MIN_SCREENSHOT_BYTES or len(raw) > _MAX_SCREENSHOT_BYTES:
        return None
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return None


def _read_safe_image_file(raw_uri: str) -> bytes | None:
    import posixpath
    import stat

    clean = str(raw_uri or "").strip()
    if clean.lower().startswith("file://"):
        clean = urllib.parse.unquote(clean[7:])
    if not clean.startswith("/") or ".." in clean.split("/"):
        return None
    norm = posixpath.normpath(clean)
    if not norm.startswith("/") or ".." in norm.split("/"):
        return None
    if _SENSITIVE_PATH_RE.search(norm):
        return None
    p = Path(norm)
    try:
        for anc in (p, *p.parents):
            if anc != Path("/") and anc.is_symlink():
                return None
        if not stat.S_ISREG(p.lstat().st_mode):
            return None
        resolved = str(p.resolve())
        if _SENSITIVE_PATH_RE.search(resolved):
            return None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(norm, flags)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                return None
            if st.st_size < _MIN_SCREENSHOT_BYTES or st.st_size > _MAX_SCREENSHOT_BYTES:
                return None
            chunks: list[bytes] = []
            total = 0
            while total <= _MAX_SCREENSHOT_BYTES:
                buf = os.read(fd, 65536)
                if not buf:
                    break
                total += len(buf)
                if total > _MAX_SCREENSHOT_BYTES:
                    return None
                chunks.append(buf)
            data = b"".join(chunks)
        finally:
            os.close(fd)
    except OSError:
        return None
    return data if _image_ext_from_magic(data) else None


def _decode_data_image(uri: str) -> bytes | None:
    m = _DATA_IMG_RE.match(str(uri or "").strip())
    if not m:
        return None
    b64 = re.sub(r"\s+", "", m.group(2))
    if len(b64) > (_MAX_SCREENSHOT_BYTES * 4) // 3 + 16:
        return None
    try:
        data = base64.b64decode(b64, validate=False)
    except Exception:
        return None
    return data if _image_ext_from_magic(data) else None


def _shot_slug(raw_name: str, fallback: str = "") -> str:
    stem = Path(urllib.parse.unquote(str(raw_name or "").split("?")[0])).stem
    clean = re.sub(r"\.pending-[a-z0-9.-]+$", "", stem, flags=re.I)
    clean = re.sub(r"[^A-Za-z0-9_-]+", "-", clean).strip("-_")
    if not clean and fallback:
        clean = re.sub(r"[^A-Za-z0-9_-]+", "-", fallback).strip("-_")
    return clean[:48]


def _extract_message_shots(msgs: list[dict]) -> list[tuple[int, str, str, str, bytes]]:
    import hashlib
    out: list[tuple[int, str, str, str, bytes]] = []
    seen_hashes: set[str] = set()

    def add_bytes(created_ms: int, data: bytes | None, slug: str = "") -> bool:
        if not data:
            return False
        ext = _image_ext_from_magic(data)
        if not ext:
            return False
        digest = hashlib.sha256(data).hexdigest()[:10]
        if digest in seen_hashes:
            return True
        seen_hashes.add(digest)
        out.append((max(1, int(created_ms)), digest, ext, slug, data))
        return True

    for msg in msgs or []:
        if not isinstance(msg, dict):
            continue
        created_ms = _msg_created_ms(msg)
        for p in _parts(msg):
            ptype = p.get("type")
            if ptype == "file" and str(p.get("mime") or "").startswith("image/"):
                uri = p.get("url") or p.get("uri") or ""
                fname = str(p.get("filename") or p.get("name") or "")
                if str(uri).startswith("data:"):
                    add_bytes(created_ms, _decode_data_image(str(uri)), _shot_slug(fname, "capture"))
                elif uri:
                    add_bytes(created_ms, _read_safe_image_file(str(uri)), _shot_slug(fname or str(uri), "capture"))
                continue
            if ptype != "tool":
                continue
            tname = _tool_name(p)
            state = p.get("state") if isinstance(p.get("state"), dict) else {}
            content = state.get("content") if isinstance(state.get("content"), list) else []
            attachments = state.get("attachments") if isinstance(state.get("attachments"), list) else []
            # Prefer real file:// images when a tool call emits both a local URI and a thumbnail preview.
            found_media_file = False
            for item in content:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text":
                    txt = str(item.get("text") or "")
                    has_media_marker = '"type":"media"' in txt or '"type": "media"' in txt
                    for m in _FILE_IMG_RE.finditer(txt):
                        if add_bytes(created_ms, _read_safe_image_file(m.group(1)), _shot_slug(m.group(1), tname)) and has_media_marker:
                            found_media_file = True
                elif item.get("type") == "file" and not str(item.get("uri") or item.get("url") or "").startswith("data:"):
                    u = str(item.get("uri") or item.get("url") or "")
                    add_bytes(created_ms, _read_safe_image_file(u), _shot_slug(str(item.get("name") or u), tname))
            for item in [*content, *attachments]:
                if not isinstance(item, dict):
                    continue
                uri = str(item.get("uri") or item.get("url") or "")
                if uri.startswith("data:image/"):
                    if found_media_file and uri.lower().startswith("data:image/jpeg"):
                        continue
                    fname = str(item.get("filename") or item.get("name") or "")
                    add_bytes(created_ms, _decode_data_image(uri), _shot_slug(fname, tname or "capture"))
    return out[-_MAX_SCREENSHOTS_PER_SESSION:]


def _sync_screenshots(root: Path, sid: str, msgs: list[dict]) -> int:
    shots = _extract_message_shots(msgs)
    if not shots:
        return 0
    sdir = root / "brain" / sid / "screenshots"
    sdir.mkdir(parents=True, exist_ok=True)
    existing_by_hash: dict[str, Path] = {}
    for p in sdir.iterdir():
        if p.is_file() and not p.is_symlink() and p.name.startswith("shot-"):
            stem = p.stem
            parts = stem.split("-")
            if len(parts) >= 3:
                existing_by_hash[parts[-1]] = p
    writes = 0
    keep_names: set[str] = set()
    for created_ms, digest, ext, slug, data in shots:
        mid_part = f"{slug}-{digest[:8]}" if slug else digest
        fname = f"shot-{created_ms:013d}-{mid_part}.{ext}"
        keep_names.add(fname)
        prev = existing_by_hash.get(digest) or existing_by_hash.get(digest[:8])
        target = sdir / fname
        if prev is not None and prev.exists():
            if prev.name != fname and slug and prev.name == f"shot-{created_ms:013d}-{digest}.{ext}":
                os.replace(prev, target)
                writes += 1
            else:
                keep_names.add(prev.name)
            continue
        tmp = sdir / f".{fname}.{os.getpid()}.tmp"
        tmp.write_bytes(data)
        ts = created_ms / 1000.0
        os.utime(tmp, (ts, ts))
        os.replace(tmp, target)
        writes += 1
    existing_shots = sorted(
        (p for p in sdir.iterdir() if p.is_file() and not p.is_symlink() and p.name.startswith("shot-")),
        key=lambda p: p.name,
    )
    if len(existing_shots) > _MAX_SCREENSHOTS_PER_SESSION:
        for old in existing_shots[: len(existing_shots) - _MAX_SCREENSHOTS_PER_SESSION]:
            if old.name not in keep_names:
                try:
                    old.unlink()
                except OSError:
                    pass
    return writes

def _last_final(messages: list[dict]):
    """(msg_id, text, completed_ms) for the latest finished text turn, or None."""
    for msg in reversed(messages or []):
        if _msg_kind(msg) == "user":
            return None
        if _msg_kind(msg) != "assistant":
            continue
        t = (_unfold(msg).get("time") or {})
        if not t.get("completed"):
            return None
        if str(_unfold(msg).get("finish") or "") == "tool-calls":
            return None
        if any(_tool_status(p) == "running" for p in _parts(msg) if p.get("type") == "tool"):
            return None
        text = _msg_text(msg).strip()
        if not text:
            return None
        mid = str(msg.get("id") or (_unfold(msg).get("id") or ""))
        return mid, text, int(t.get("completed") or 0)
    return None


def _first_user_text(messages: list[dict]) -> str:
    for msg in messages or []:
        if _msg_kind(msg) == "user":
            return _msg_text(msg).strip()
    return ""


def plan_from_messages(messages: list[dict]) -> dict | None:
    latest: dict | None = None
    for msg in messages or []:
        for p in _parts(msg):
            if p.get("type") == "tool" and _tool_name(p) == "todowrite":
                inp = _tool_input(p)
                todos = inp.get("todos") if isinstance(inp.get("todos"), list) else []
                tasks: dict[str, str] = {}
                for todo in todos:
                    if not isinstance(todo, dict):
                        continue
                    content = _redact(str(todo.get("content") or todo.get("title") or "").strip())[:160]
                    if not content:
                        continue
                    status = str(todo.get("status") or todo.get("state") or "pending").strip()[:40] or "pending"
                    tasks[content] = status
                if tasks:
                    latest = {"tasks": tasks}
    return latest


# ---------------------------------------------------------------- board

def new_sync_state() -> dict:
    return {"fetched_updated": {}, "boards": {}}


def _load_board(board_path: Path) -> dict:
    entries: list[dict] = []
    seen: set[str] = set()
    max_seq = 0
    try:
        lines = board_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        entries.append(obj)
        rid = str(obj.get("request_id") or "")
        if rid:
            seen.add(rid)
        try:
            max_seq = max(max_seq, int(obj.get("seq") or 0))
        except (TypeError, ValueError):
            pass
    return {"entries": entries, "seen": seen, "next_seq": max_seq + 1}


def _board_additions(group_sessions: list[dict], names: dict[str, str], root_id: str,
                     messages_by_id: dict[str, list[dict] | None], coord_name: str, now_ms: int | None = None,
                     active_ids: set[str] | None = None) -> list[dict]:
    candidates: list[tuple[int, str, dict]] = []
    for session in group_sessions:
        sid = str(session.get("id") or "")
        msgs = messages_by_id.get(sid)
        if not msgs:
            continue
        name = names.get(sid) or "agent"
        active = (sid in active_ids) if active_ids is not None else None
        if sid != root_id:
            prompt = _first_user_text(msgs)
            if prompt:
                created = int((session.get("time") or {}).get("created") or _msg_created_ms(msgs[0]))
                candidates.append((created, f"oc-dispatch-{sid}", {
                    "agent": coord_name,
                    "text": f"@{name} {_one_line(_mask_home(_redact(prompt)), 200)}",
                    "kind": "brief",
                    "request_id": f"oc-dispatch-{sid}",
                    "_time_ms": created,
                }))
            if not effective_busy(session, msgs, now_ms, active=active):
                final = _last_final(msgs)
                if final:
                    mid, text, completed = final
                    candidates.append((completed, f"oc-done-{sid}-{mid}", {
                        "agent": name,
                        "text": _one_line(_mask_home(_redact(text)), 300) or "Finished its task.",
                        "kind": "update",
                        "request_id": f"oc-done-{sid}-{mid}",
                        "_time_ms": completed,
                    }))
        else:
            final = _last_final(msgs)
            if final:
                mid, text, completed = final
                candidates.append((completed, f"oc-root-{mid}", {
                    "agent": name,
                    "text": _one_line(_mask_home(_redact(text)), 300) or "Update.",
                    "kind": "update",
                    "request_id": f"oc-root-{mid}",
                    "_time_ms": completed,
                }))
    candidates.sort(key=lambda c: (c[0], c[1]))
    return [c[2] for c in candidates]


def _sync_board(root: Path, root_id: str, group_sessions: list[dict], names: dict[str, str],
                messages_by_id: dict[str, list[dict] | None], state: dict, now_ms: int | None = None,
                active_ids: set[str] | None = None) -> tuple[int, bool]:
    swarm_dir = root / "brain" / root_id / ".system_generated" / "swarm"
    board_path = swarm_dir / "board.jsonl"
    boards = state.setdefault("boards", {})
    board = boards.get(root_id)
    if board is None:
        board = _load_board(board_path)
        if not board["entries"]:
            # Brain dir was archived by GC and the session later revived:
            # adopt the archived board so history/seq survive the round trip.
            archived = _load_board(root / "brain-archive" / root_id / ".system_generated" / "swarm" / "board.jsonl")
            if archived["entries"]:
                board = archived
        boards[root_id] = board
    coord_name = names.get(root_id) or "coordinator"
    changed = False
    for cand in _board_additions(group_sessions, names, root_id, messages_by_id, coord_name, now_ms, active_ids=active_ids):
        rid = cand["request_id"]
        if rid in board["seen"]:
            continue
        board["seen"].add(rid)
        entry = {"seq": board["next_seq"], "agent": cand["agent"], "text": cand["text"],
                 "time": _board_time_from_ms(int(cand["_time_ms"])), "kind": cand["kind"], "request_id": rid}
        board["next_seq"] += 1
        board["entries"].append(entry)
        changed = True
    if changed:
        payload = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in board["entries"])
        write_if_changed(board_path, payload)
    return board["next_seq"] - 1, changed


# ---------------------------------------------------------------- sync

def sync_once(fetcher, root: Path, *, now_ms: int | None = None, state: dict | None = None) -> tuple[int, int, int]:
    now_ms = int(now_ms if now_ms is not None else time.time() * 1000)
    state = state if state is not None else new_sync_state()
    fetched = state.setdefault("fetched_updated", {})
    # A transcript that still disagrees after one refetch of the same data is not
    # fetched again until something changes (or 15 s while the session runs).
    retried = state.setdefault("retried", {})
    retries: dict[str, tuple] = {}
    scanned = state.setdefault("scanned", {})  # sid -> finished messages already searched for images
    plans_new: dict[str, dict] = {}
    sessions = fetcher.sessions()
    active_ids = fetcher.active_ids() if hasattr(fetcher, "active_ids") else None
    by_all: dict[str, dict] = {}
    for s in sessions:
        sid = str(s.get("id") or "")
        if SESSION_ID_RE.match(sid):
            by_all[sid] = s
    if not sessions:
        # A successful-but-empty session list must never GC the whole brain.
        return 0, 0, 0
    kept = select_sessions(sessions, now_ms, active_ids=active_ids)
    for sid in [s for s in scanned if s not in kept]:
        del scanned[sid]  # archived brain dirs take their screenshots with them
    writes = 0
    messages_by_id: dict[str, list[dict] | None] = {}
    fetch_window_ms = MESSAGE_FETCH_WINDOW_HOURS * 3600 * 1000
    urgent: list[tuple[int, str, dict, int]] = []
    backlog: list[tuple[int, str, dict, int]] = []
    for sid, session in kept.items():
        messages_by_id[sid] = None
        upd = _session_updated_ms(session)
        active = (sid in active_ids) if active_ids is not None else None
        if fetched.get(sid) == upd:
            if not _transcript_conflicts(root, sid, session, active=active, now_ms=now_ms):
                continue
            sig = (upd, active, is_busy(session, now_ms=now_ms))
            last = retried.get(sid)
            if last and last[0] == sig and (active is not True or now_ms - last[1] < 15_000):
                continue
            retries[sid] = (sig, now_ms)
        tstate = _transcript_state(root, sid) if sid not in fetched else "other"
        if active is True or is_busy(session, active_ids=active_ids, now_ms=now_ms) or now_ms - upd <= 3600 * 1000:
            urgent.append((upd, sid, session, upd))
        elif now_ms - upd <= fetch_window_ms or tstate in ("missing", "working", "other"):
            backlog.append((upd, sid, session, upd))
    urgent.sort(key=lambda c: -c[0])
    backlog.sort(key=lambda c: -c[0])
    max_fetch = int(os.environ.get("FLEET_OPENCODE_SYNC_MAX_FETCH_PER_CYCLE", "40"))
    todo = urgent[:10]
    todo += backlog[: max(0, max_fetch - len(todo))]
    if len(todo) < max_fetch:
        todo += [c for c in urgent[10:] if c not in todo][: max_fetch - len(todo)]
    for _upd_sort, sid, session, upd in todo:
        try:
            msgs = fetcher.fetch_messages(sid)
        except Exception:
            continue
        fetched[sid] = upd
        if sid in retries:
            retried[sid] = retries[sid]
        todo_plan = plan_from_messages(msgs)
        if todo_plan:
            plans_new[sid] = todo_plan
        active = (sid in active_ids) if active_ids is not None else None
        busy_now = derive_busy(session, msgs, now_ms, active=active)
        steps = terminalize_steps(
            steps_from_messages(msgs),
            busy=busy_now,
            updated_ms=upd,
        )
        tpath = root / "brain" / sid / ".system_generated" / "logs" / "transcript.jsonl"
        if not steps and not busy_now and _transcript_state(root, sid) in ("working", "other"):
            try:
                existing_steps = [json.loads(ln) for ln in tpath.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
            except (OSError, ValueError):
                existing_steps = []
            steps = terminalize_steps(existing_steps, busy=False, updated_ms=upd)
        if steps:
            payload = "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in steps)
            if write_if_changed(tpath, payload):
                writes += 1
        new_msgs, finished = sync_idle.unscanned(msgs, scanned.get(sid, ()), _msg_kind)
        writes += _sync_screenshots(root, sid, new_msgs)
        scanned[sid] = finished
        messages_by_id[sid] = sync_idle.slim_messages(msgs, _msg_kind, _parts)
        msgs = new_msgs = steps = payload = None  # do not hold bodies across the next fetch
    busy_by_id = {
        sid: effective_busy(s, messages_by_id.get(sid), now_ms, active=(sid in active_ids) if active_ids is not None else None)
        for sid, s in kept.items()
    }
    grouped = _group_sessions(kept, by_all)
    board_heads: dict[str, int] = {}
    names_by_root: dict[str, dict[str, str]] = {}
    for root_id, ordered in grouped.items():
        used: set[str] = set()
        names = {str(s.get("id") or ""): name_for(s, used) for s in ordered}
        names_by_root[root_id] = names
        head, board_changed = _sync_board(root, root_id, ordered, names, messages_by_id, state, now_ms, active_ids=active_ids)
        board_heads[root_id] = head
        if board_changed:
            writes += 1
    groups = build_groups(kept, by_all, busy_by_id, board_heads)
    plans_cache = state.setdefault("plans", {})
    for root_id, doc in groups.items():
        if write_group(root, root_id, doc):
            writes += 1
        for sid in doc["_session_ids"]:
            if sid != root_id:
                remove_ghost(root, sid)
        ppath = root / "brain" / root_id / ".system_generated" / "swarm" / "plan.json"
        todo_plan = plans_new.get(root_id)
        if todo_plan:
            plans_cache[root_id] = todo_plan
            payload = json.dumps({"title": doc["title"], "goal": doc["title"], "tasks": todo_plan["tasks"]}, indent=1, ensure_ascii=False) + "\n"
            if write_if_changed(ppath, payload):
                writes += 1
        elif root_id in plans_cache:
            # Preserve last seen todowrite plan when it scrolls past MESSAGE_TAIL_LIMIT.
            payload = json.dumps({"title": doc["title"], "goal": doc["title"], "tasks": plans_cache[root_id]["tasks"]}, indent=1, ensure_ascii=False) + "\n"
            if write_if_changed(ppath, payload):
                writes += 1
        elif len(doc["_session_ids"]) > 1:
            # No todowrite yet: synthesize truthful workstreams from dispatched workers.
            has_existing_tasks = False
            if ppath.exists():
                try:
                    existing_plan = json.loads(ppath.read_text(encoding="utf-8"))
                    has_existing_tasks = bool(isinstance(existing_plan, dict) and existing_plan.get("tasks"))
                except (OSError, ValueError):
                    has_existing_tasks = False
            if not has_existing_tasks:
                workstreams = []
                for sid in doc["_session_ids"]:
                    if sid == root_id:
                        continue
                    ws_session = kept.get(sid) or by_all.get(sid) or {}
                    wname = doc["_names"].get(sid) or "worker"
                    wbusy = bool(busy_by_id.get(sid, False))
                    w_msgs = messages_by_id.get(sid)
                    w_err = bool(w_msgs and _unfold(w_msgs[-1]).get("error"))
                    w_status = "running" if wbusy else ("blocked" if w_err else "done")
                    w_title = _one_line(_mask_home(_redact(str(ws_session.get("title") or wname))), 120)
                    workstreams.append({"id": sid, "title": w_title, "owner": wname, "status": w_status})
                if workstreams:
                    payload = json.dumps({"title": doc["title"], "goal": doc["title"], "workstreams": workstreams}, indent=1, ensure_ascii=False) + "\n"
                    if write_if_changed(ppath, payload):
                        writes += 1
    for sid, s in by_all.items():
        if sid in kept or not (s.get("time") or {}).get("archived"):
            continue
        mpath = root / "brain" / sid / ".system_generated" / "swarm" / "members.json"
        if not mpath.is_file():
            continue
        upd = _session_updated_ms(s)
        tpath = root / "brain" / sid / ".system_generated" / "logs" / "transcript.jsonl"
        if tpath.is_file() and _transcript_state(root, sid) in ("working", "other"):
            try:
                existing_steps = [json.loads(ln) for ln in tpath.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
            except (OSError, ValueError):
                existing_steps = []
            term_steps = terminalize_steps(existing_steps, busy=False, updated_ms=upd)
            if term_steps:
                if write_if_changed(tpath, "".join(json.dumps(st, ensure_ascii=False) + "\n" for st in term_steps)):
                    writes += 1
        try:
            doc = json.loads(mpath.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get("members"), dict):
            changed_m = False
            for m_obj in doc["members"].values():
                if isinstance(m_obj, dict) and not m_obj.get("killed"):
                    m_obj["killed"] = True
                    m_obj["phase"] = "KILLED"
                    m_obj["desired_state"] = "KILLED"
                    m_obj["wake_mode"] = "mentions"
                    changed_m = True
            if changed_m and write_if_changed(mpath, canonical_members_payload(str(doc.get("title") or ""), doc["members"])):
                writes += 1
    gc = 0
    # Archiving walks every brain dir (tens of thousands): once a minute is enough.
    if abs(now_ms - state.get("gc_at", 0)) >= 60_000:
        state["gc_at"] = now_ms
        gc = gc_stale(root, set(kept.keys()), now_ms, fetched_ids=set(by_all.keys()))
    return len(groups), writes, gc


def main() -> int:
    parser = argparse.ArgumentParser(description="Polling OpenCode swarm-ledger sync (see module docstring).")
    parser.add_argument("--interval", type=float, default=3.0, help="seconds between polls (default 3)")
    parser.add_argument("--once", action="store_true", help="sync one pass and exit")
    args = parser.parse_args()

    base = service_base()
    pw = service_password()
    fetcher = HttpFetcher(base, pw)
    root = swarm_root()
    root.mkdir(parents=True, exist_ok=True)
    pid_path = root / "sync.pid"

    if args.once:
        groups, writes, gc = sync_once(fetcher, root)
        print(f"opencode-swarm-sync: {groups} groups, {writes} writes, {gc} gc")
        return 0

    try:
        existing = int(pid_path.read_text(encoding="utf-8").strip())
        if existing != os.getpid():
            os.kill(existing, 0)
            print(f"opencode-swarm-sync: already running (pid {existing})")
            return 0
    except (OSError, ValueError):
        pass
    pid_path.write_text(str(os.getpid()) + "\n", encoding="utf-8")
    print(f"opencode-swarm-sync: pid={os.getpid()} base={base} root={root} interval={args.interval}s", flush=True)
    state = new_sync_state()
    sync_idle.pin_mmap_threshold()

    def sync_pass() -> None:
        try:
            sync_once(fetcher, root, state=state)
        except Exception as exc:  # keep polling through transient API errors
            print(f"opencode-swarm-sync: poll failed: {exc}", file=sys.stderr, flush=True)

    try:
        sync_idle.run_loop(root, sync_pass, args.interval)
    except KeyboardInterrupt:
        return 0
    finally:
        try:
            if pid_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
                pid_path.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
