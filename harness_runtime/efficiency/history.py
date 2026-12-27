"""The one reader of OpenCode's own history: sessions, steps and tool calls. Read-only; hides the database's shape.

Only the session tables are read. The same file holds sign-ins, in tables this module never names.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import sqlite3


@dataclass
class Session:
    id: str
    parent: str | None
    title: str
    agent: str
    folder: str
    began: float  # seconds


@dataclass
class Step:
    """One model request. Times in seconds; tokens as the provider counted them."""
    id: str
    session: str
    start: float
    end: float
    kind: str  # assistant | compaction
    provider: str
    model: str
    fresh: int
    output: int
    cache_read: int
    cache_write: int
    plan_used: float | None  # share of the weekly plan the provider reported, 0..1

    @property
    def context(self) -> int:
        return self.fresh + self.cache_read + self.cache_write


@dataclass
class Call:
    session: str
    step: str
    name: str
    start: float
    end: float
    text: str
    error: str
    script: str


@dataclass
class Message:
    """Something typed or sent into a session."""
    session: str
    at: float
    text: str
    by_owner: bool


@dataclass
class History:
    sessions: dict[str, Session]
    steps: list[Step]
    messages: list[Message]
    calls: list[Call] = field(default_factory=list)
    since: float = 0  # nothing older was read

    def root(self, session: str) -> str:
        seen = set()
        while (row := self.sessions.get(session)) and row.parent and session not in seen:
            seen.add(session)
            session = row.parent
        return session

    def is_helper(self, session: str) -> bool:
        row = self.sessions.get(session)
        return bool(row and row.parent)

    def title(self, session: str) -> str:
        row = self.sessions.get(session)
        return ' '.join((row.title if row else '').split())[:48] or session


def database() -> Path:
    data = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share')
    return Path(os.environ.get('OPENCODE_DB') or data / 'opencode' / 'opencode.db')


STEPS = """select id, session_id, type, time_created, json_extract(data,'$.time.completed'),
  json_extract(data,'$.model.providerID'), json_extract(data,'$.model.id'), json_extract(data,'$.tokens.input'),
  json_extract(data,'$.tokens.output'), json_extract(data,'$.tokens.reasoning'), json_extract(data,'$.tokens.cache.read'),
  json_extract(data,'$.tokens.cache.write'), json_extract(data,'$.native.rateLimit.unifiedWindows.seven_day.utilization')
  from session_message where time_created >= ? and time_created < ? and type in ('assistant', 'compaction') order by time_created"""


def merge(base: History, extra: History) -> History:
    """Combine two History windows (e.g. OpenCode + Stolos) in chronological order."""
    sessions = {**base.sessions, **extra.sessions}
    steps = sorted(base.steps + extra.steps, key=lambda s: s.start)
    messages = sorted(base.messages + extra.messages, key=lambda m: m.at)
    calls = sorted(base.calls + extra.calls, key=lambda c: c.start)
    return History(sessions, steps, messages, calls, since=min(base.since, extra.since) if base.since and extra.since else (base.since or extra.since))


def read(since: float, until: float, calls: bool = True, path: Path | None = None,
         include_stolos: bool | None = None, stolos_root: Path | None = None) -> History:
    want_stolos = (
        (stolos_root is not None) or (path is None and not os.environ.get('OPENCODE_DB'))
        if include_stolos is None else include_stolos
    )
    stolos = None
    if want_stolos:
        from harness_runtime.efficiency import stolos_history
        stolos = stolos_history.read(since, until, calls=calls, root=stolos_root)

    db_path = path or database()
    if not db_path.is_file():
        if stolos and (stolos.steps or stolos.messages):
            return stolos
        raise FileNotFoundError(f'no OpenCode history at {db_path}')
    link = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True, timeout=5)
    try:
        window = (int(since * 1000), int(until * 1000))
        sessions = {row[0]: Session(row[0], row[1], row[2] or '', row[3] or '', row[4] or '', row[5] / 1000)
                    for row in link.execute('select id, parent_id, title, agent, directory, time_created from session_v2')}
        steps = [Step(row[0], row[1], row[3] / 1000, (row[4] or row[3]) / 1000, row[2], row[5] or '', row[6] or '', row[7] or 0,
                      (row[8] or 0) + (row[9] or 0), row[10] or 0, row[11] or 0, row[12]) for row in link.execute(STEPS, window)]
        messages = []
        for session, at, data in link.execute(
                "select session_id, time_created, data from session_message where time_created >= ? and time_created < ? and type = 'user' order by time_created", window):
            body = json.loads(data)
            helper = bool(sessions.get(session) and sessions[session].parent)
            origin = (body.get('metadata') or {}).get('sessionOrigin')
            messages.append(Message(session, at / 1000, str(body.get('text') or ''), not helper and not origin))
        history = History(sessions, steps, messages, since=since)
        if calls:
            history.calls = [_call(*row) for row in link.execute(
                """select session_id, message_id, data from session_part where type = 'tool' and message_id in
                   (select id from session_message where time_created >= ? and time_created < ? and type = 'assistant')""", window)]
        return merge(history, stolos) if stolos and (stolos.sessions or stolos.steps or stolos.messages) else history
    finally:
        link.close()


def _call(session: str, step: str, data: str) -> Call:
    part = json.loads(data)
    state, clock = part.get('state') or {}, part.get('time') or {}
    text = ''.join(item.get('text') or '' for item in state.get('content') or [] if isinstance(item, dict))
    error = state.get('error') if state.get('status') == 'error' else ''
    asked = state.get('input') if isinstance(state.get('input'), dict) else {}
    start = clock.get('ran') or clock.get('created') or 0
    return Call(session, step, part.get('name') or '', start / 1000, (clock.get('completed') or start) / 1000, text,
                error if isinstance(error, str) else json.dumps(error), str(asked.get('code') or asked.get('command') or ''))