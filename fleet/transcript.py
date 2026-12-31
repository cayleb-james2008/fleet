"""A chat as the app wrote it down (Antigravity, Claude Code, Codex): the last request, the one before it, and what was done for each."""
import json, re
from dataclasses import dataclass, field
from .words import plain

TAIL = 3_000_000  # bytes read from the end


@dataclass
class Turn:
    ask: str = ''
    did: list = field(default_factory=list)  # (tool, arguments)
    reply: str = ''


def text_of(content): return content if isinstance(content, str) else '\n'.join(c.get('text', '') for c in content or [] if isinstance(c, dict) and c.get('type') == 'text')


def turns(path):
    """(the last request, the one before it, the last memory cut)"""
    now, before, cut = Turn(), Turn(), ''
    try:
        with open(path, 'rb') as f: f.seek(0, 2); f.seek(max(0, f.tell() - TAIL)); rows = f.read().decode('utf-8', 'replace').splitlines()
    except (OSError, TypeError): return now, before, cut
    for line in rows:
        try: s = json.loads(line)
        except ValueError: continue
        if not isinstance(s, dict): continue
        kind, msg = s.get('type'), s.get('message') if isinstance(s.get('message'), dict) else {}; ask = None
        if kind == 'USER_INPUT': t = str(s.get('content', '')); m = re.search(r'<USER_REQUEST>(.*?)</USER_REQUEST>', t, re.S); ask = m[1] if m else t
        elif kind == 'user' and isinstance(msg.get('content'), str) and not s.get('isCompactSummary') and not s.get('isMeta'): ask = msg['content']
        elif kind == 'CHECKPOINT': cut = str(s.get('step_index') or s.get('created_at'))
        elif kind == 'PLANNER_RESPONSE': now.reply = str(s.get('content') or '') or now.reply
        elif kind == 'assistant':
            now.reply = text_of(msg.get('content')) or now.reply
            now.did += [(str(c.get('name', '')), c.get('input') or {}) for c in msg.get('content') or [] if isinstance(c, dict) and c.get('type') == 'tool_use']
        if ask is not None: before, now = now, Turn(plain(ask))
        now.did += [(str(c.get('name', '')), c.get('args') or c.get('arguments') or {}) for c in s.get('tool_calls') or []]
    return now, before, cut