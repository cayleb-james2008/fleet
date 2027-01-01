#!/usr/bin/env python3
"""The one hook of every app: `hooks.py prompt|cut --format antigravity|claude|codex|opencode`, its payload on standard input.

prompt  keep the user's words, and say what this request needs (project, rules for that kind of work)
cut     the chat's memory was cut: their own words and those rules once more
A hook that fails says nothing, and the chat goes on."""
import json, os, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fleet import context, words  # noqa: E402
from fleet.store import mark, read_json, safe, state_dir, write  # noqa: E402
from fleet.transcript import Turn, turns  # noqa: E402
from fleet.words import plain  # noqa: E402

BACK = '''This chat's memory was cut. The summary is an old plan with the user's words worn off; these are their own, newest last. They outrank it:
<<<
{said}
>>>{skills}'''


def who(p): return str(p.get('conversationId') or p.get('session_id') or p.get('sessionID') or 'x')
def where(p): return Path(p.get('cwd') or (p.get('workspacePaths') or [os.getcwd()])[0])
def seen_file(chat): return state_dir() / 'context' / f'{safe(chat)}.json'


def prompt(p, text, last=Turn()):
    """What this message needs that the chat was not told yet; the message itself is written down, with what it answers (`last`)."""
    chat = who(p); f = seen_file(chat); old = read_json(f, {}); n, keys, places = context.note(text, where(p), old.get('seen', []))
    if not p.get('helper'): words.keep(chat, text, where(p), [*places, *words.touched(last.did)], last.reply)
    write(f, json.dumps({**old, 'seen': old.get('seen', []) + keys}))
    return '\n\n'.join(filter(None, [n, '' if p.get('helper') else context.came_back(text, last.reply)]))


def said(rows):
    """Their own words, and the skills they called by name: a summary leaves a loaded skill's text out."""
    if not rows: return ''
    names = list(dict.fromkeys(n for r in rows for n in re.findall(r'(?<!\S)/([a-z][a-z0-9-]{2,})(?=\s|$)', r['text'][:200]) if r['text'].startswith('/')))
    return BACK.format(said=words.told(rows), skills=f"\nThey called these skills by name, an order that still stands; load again what is gone: {', '.join('/' + n for n in names)}" if names else '')


def cut(p):
    """Everything the summary may have lost: their words, and the rules the chat had been given."""
    rows = words.load(words.chat_file(who(p))); parts, seen = [], []
    for r in rows:
        n, keys, _ = context.note(r['text'], Path(r['cwd']), seen); seen += keys
        if n: parts.append(n)
    f = seen_file(who(p)); write(f, json.dumps({**read_json(f, {}), 'seen': seen}))
    return '\n\n'.join(filter(None, [said(rows), *parts]))


def antigravity(event, p):
    # before every model call: say something only for a new message or after a cut
    now, before, last_cut = turns(p.get('transcriptPath')); ask = plain(str(p.get('lastUserInput') or '')) or now.ask; f = seen_file(who(p)); old = read_json(f, {}); out = ''
    if last_cut and last_cut != old.get('cut'): out = cut(p); write(f, json.dumps({**read_json(f, {}), 'cut': last_cut, 'last': mark(ask)}))
    elif ask and mark(ask) != old.get('last'): write(f, json.dumps({**old, 'last': mark(ask)})); out = prompt(p, ask, before if now.ask == ask else now)
    return {'injectSteps': [{'systemMessage': {'systemMessage': out}}]} if out else {}


def claude(event, p):  # and Codex, which copied its hooks
    if event == 'cut': out = cut(p)
    else: ask = plain(str(p.get('prompt') or '')); now, before, _ = turns(p.get('transcript_path')); out = prompt(p, ask, before if now.ask == ask else now)
    return {'hookSpecificOutput': {'hookEventName': 'SessionStart' if event == 'cut' else 'UserPromptSubmit', 'additionalContext': out}} if out else {}


def opencode(event, p):  # called by opencode-plugin/, which pins what comes back in the session
    return {'say': said(words.load(words.chat_file(who(p)))) if event == 'cut' else prompt(p, str(p.get('prompt') or ''), Turn('', [tuple(x) for x in p.get('did') or []], str(p.get('got') or '')))}


APPS = {'antigravity': antigravity, 'claude': claude, 'codex': claude, 'opencode': opencode}


def main(argv):
    try:
        event, app = argv[0], argv[argv.index('--format') + 1]
        out = APPS[app](event, json.loads(sys.stdin.read(4_000_000) or '{}'))
    except Exception:
        if os.environ.get('FLEET_DEBUG'): raise
        out = {}
    print(json.dumps(out))


if __name__ == '__main__': main(sys.argv[1:])