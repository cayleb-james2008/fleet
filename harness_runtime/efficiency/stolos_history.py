"""Read-only reader for Stolos (Fleet IDE) history: state.json + sessions/*.jsonl.

Maps Stolos turns, token usage, user prompts and tool calls into the same History
dataclasses OpenCode uses so `fleet efficiency` attributes losses across both apps.
Never reads credentials, key stores or secret files.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
from typing import Any

from harness_runtime.efficiency.history import Call, History, Message, Session, Step


def data_dir() -> Path:
    raw = os.environ.get('FLEET_IDE_DATA')
    if raw:
        return Path(raw)
    base = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share')
    return base / 'fleet-ide'


def _parse_ts(val: Any) -> float | None:
    """Convert epoch-ms int/float or ISO-8601 string to epoch seconds; reject invalid values."""
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        if val < 0:
            return None
        try:
            sec = val / 1000.0
        except OverflowError:
            return None
        return sec if math.isfinite(sec) else None
    if isinstance(val, float):
        if not math.isfinite(val) or val < 0:
            return None
        sec = val / 1000.0
        return sec if math.isfinite(sec) else None
    if isinstance(val, str):
        raw = val.strip()
        if '-' not in raw:
            return None
        if raw.endswith(('Z', 'z')):
            raw = raw[:-1] + '+00:00'
        try:
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            sec = dt.timestamp()
        except (ValueError, OverflowError, OSError):
            return None
        return sec if math.isfinite(sec) and sec >= 0 else None
    return None


def _num(obj: Any, *keys: str) -> int:
    if not isinstance(obj, dict):
        return 0
    for key in keys:
        val = obj.get(key)
        if isinstance(val, bool):
            continue
        if isinstance(val, int) and val >= 0:
            return val
        if isinstance(val, float) and math.isfinite(val) and val >= 0:
            return int(val)
    return 0


def _usage_tokens(raw: Any) -> tuple[int, int, int, int]:
    """Return (fresh_input, output, cache_read, cache_write) from Stolos/ACP usage dicts."""
    if not isinstance(raw, dict):
        return 0, 0, 0, 0
    cache = raw.get('cache') if isinstance(raw.get('cache'), dict) else {}
    fresh = _num(raw, 'inputTokens', 'input_tokens', 'input', 'prompt_tokens', 'used')
    output = _num(raw, 'outputTokens', 'output_tokens', 'output', 'completion_tokens') + _num(raw, 'reasoning', 'reasoningTokens')
    cache_read = _num(raw, 'cachedReadTokens', 'cacheReadTokens', 'cache_read_input_tokens', 'cacheRead') or _num(cache, 'read')
    cache_write = _num(raw, 'cachedWriteTokens', 'cacheWriteTokens', 'cache_creation_input_tokens', 'cacheWrite') or _num(cache, 'write')
    if cache_read and fresh >= cache_read and 'inputTokens' in raw:
        fresh -= cache_read
    return max(0, fresh), output, cache_read, cache_write


def _load_state(root: Path) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    state_file = root / 'state.json'
    if not state_file.is_file():
        return {}, {}
    try:
        doc = json.loads(state_file.read_text(encoding='utf-8'))
    except (OSError, ValueError, RecursionError):
        return {}, {}
    if not isinstance(doc, dict):
        return {}, {}
    raw_projects = doc.get('projects')
    projects = {
        str(p['id']): str(p.get('path') or '')
        for p in (raw_projects if isinstance(raw_projects, list) else [])
        if isinstance(p, dict) and p.get('id')
    }
    raw_sessions = doc.get('sessions')
    sessions = {
        str(s['id']): s
        for s in (raw_sessions if isinstance(raw_sessions, list) else [])
        if isinstance(s, dict) and s.get('id')
    }
    return projects, sessions


def _tool_call(session_id: str, step_id: str, start: float, end: float, tool: dict[str, Any]) -> Call:
    name = str(tool.get('name') or tool.get('kind') or '')
    raw_in = tool.get('rawInput') if isinstance(tool.get('rawInput'), dict) else {}
    script = str(raw_in.get('command') or raw_in.get('code') or raw_in.get('path') or '')
    raw_out = tool.get('rawOutput')
    text = raw_out if isinstance(raw_out, str) else (json.dumps(raw_out) if raw_out is not None else '')
    error = text[:400] if tool.get('status') == 'failed' else ''
    return Call(session_id, step_id, name, start, end, text[:2000], error, script[:500])


def read(since: float, until: float, calls: bool = True, root: Path | None = None) -> History:
    """Read Stolos sessions/*.jsonl in [since, until) seconds into a History."""
    base = root or data_dir()
    sess_dir = base / 'sessions'
    if not sess_dir.is_dir():
        return History({}, [], [], [], since=since)

    projects, meta = _load_state(base)
    sessions: dict[str, Session] = {}
    steps: list[Step] = []
    messages: list[Message] = []
    call_rows: list[Call] = []

    for log_file in sorted(sess_dir.glob('*.jsonl')):
        sid = log_file.stem
        rec = meta.get(sid) or {}
        if rec.get('hidden'):
            continue
        folder = projects.get(str(rec.get('projectId') or ''), '')
        title = str(rec.get('title') or sid)
        began = _parse_ts(rec.get('createdAt')) or 0.0
        provider = str(rec.get('connection') or rec.get('provider') or 'stolos')
        model = str(rec.get('model') or '')
        sessions[sid] = Session(sid, None, title, 'stolos', folder, began)

        turn_start: dict[str, float] = {}
        turn_tools: dict[str, dict[str, tuple[float | None, dict[str, Any]]]] = {}
        current_turn = 't0'
        try:
            lines = log_file.read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError:
            continue

        for raw_line in lines:
            if not raw_line.strip():
                continue
            try:
                ev = json.loads(raw_line)
            except (ValueError, RecursionError):
                continue
            if not isinstance(ev, dict):
                continue
            at = _parse_ts(ev.get('at'))
            ev_type = ev.get('type')
            data = ev.get('data') if isinstance(ev.get('data'), dict) else {}

            if ev_type == 'session.updated' and isinstance(data.get('session'), dict):
                s = data['session']
                model = str(s.get('model') or model)
                provider = str(s.get('connection') or s.get('provider') or provider)
                if s.get('title'):
                    sessions[sid].title = str(s['title'])
                continue

            if ev_type == 'user.message':
                current_turn = str(data.get('turnId') or current_turn)
                if at is not None and since <= at < until:
                    messages.append(Message(sid, at, str(data.get('text') or ''), True))
            elif ev_type == 'turn.started':
                tid = str(data.get('turnId') or f't{ev.get("seq", 0)}')
                current_turn = tid
                if at is not None:
                    turn_start[tid] = at
            elif ev_type in ('tool.call', 'tool.update') and calls:
                tool = data.get('tool') if isinstance(data.get('tool'), dict) else None
                if tool and tool.get('toolCallId'):
                    cid = str(tool['toolCallId'])
                    bucket = turn_tools.setdefault(current_turn, {})
                    prev_at = bucket[cid][0] if cid in bucket else None
                    bucket[cid] = (prev_at if prev_at is not None else at, tool)
            elif ev_type == 'turn.ended':
                tid = str(data.get('turnId') or current_turn)
                start = turn_start.get(tid, at)
                end = at if at is not None else start
                if start is not None and end is not None and (since <= end < until or since <= start < until):
                    fresh, out_tok, c_read, c_write = _usage_tokens(data.get('usage'))
                    step_id = f'{sid}:{tid}'
                    steps.append(Step(step_id, sid, start, max(end, start), 'assistant', provider, model, fresh, out_tok, c_read, c_write, None))
                    if calls:
                        for _, (t_start, tool) in turn_tools.pop(tid, {}).items():
                            call_start = start if t_start is None else t_start
                            call_rows.append(_tool_call(sid, step_id, call_start, max(end, call_start), tool))
            elif ev_type == 'helper' and isinstance(data.get('name'), str):
                hid = f"{sid}:helper:{data['name']}"
                if hid not in sessions:
                    sessions[hid] = Session(hid, sid, str(data.get('task') or data['name'])[:48], str(data.get('role') or 'helper'), folder, at or 0.0)

    steps.sort(key=lambda s: s.start)
    messages.sort(key=lambda m: m.at)
    return History(sessions, steps, messages, call_rows, since=since)
