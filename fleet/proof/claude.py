"""A run on Claude, for the finalists: `claude -p` stays outside with its own sign-in and settings switched off; its only tools work
inside the room. What the harness says in a chat (rules, notes, the list of skills) is handed over as the app would."""
import collections, json, re
from pathlib import Path
from ..store import HOME, read, read_json
from . import room

HERE = Path(__file__).resolve().parent; SKILLS = 220  # characters of a description an app shows


def shelf(folder):
    """The list of skills as a chat sees it: name, what it is for, where it lies."""
    out = []
    for f in sorted(Path(folder).glob('*/SKILL.md')):
        about = re.search(r'(?ms)^description:\s*(.*?)(?=^\w[\w-]*:|^---)', read(f)); out.append(f"- {f.parent.name}: {' '.join((about.group(1) if about else '').strip(' \"\'>|-').split())[:SKILLS]} ({HOME}/.gemini/config/skills/{f.parent.name}/SKILL.md)")
    return 'Skills: read the SKILL.md of one that fits the request before you start.\n' + '\n'.join(out) if out else ''


def notes(run, homes, cwd, ask, config, spec):
    """What the harness's own hooks add to the first request, asked inside the room in Antigravity's format."""
    said = []; chat = run / 'chat.jsonl'; chat.write_text(json.dumps({'type': 'USER_INPUT', 'content': f'<USER_REQUEST>\n{ask}\n</USER_REQUEST>'}) + '\n')
    given = json.dumps({'conversationId': 'proof', 'transcriptPath': '/tmp/chat.jsonl', 'workspacePaths': [str(cwd)], 'invocationNum': 0})
    for plug in sorted((config / 'plugins').glob('*/hooks.json')) if config else []:
        for group in read_json(plug, {}).values():
            for event in ('SessionStart', 'PreInvocation'):
                for h in [h for e in group.get(event, []) for h in e.get('hooks', [e])]:
                    line = h['command'].replace('${extensionPath}', f'{HOME}/.gemini/config/plugins/{plug.parent.name}'); room.go(room.room(run, homes, f'{HOME}/.gemini/config/plugins/{plug.parent.name}', ['bash', '-c', line], config=config, binds=[(chat, '/tmp/chat.jsonl')], env=spec.get('env')), run / 'hook.out', run / 'hook.err', 60, given=given)
                    said += re.findall(r'"(?:systemMessage|additionalContext|ephemeralMessage)":\s*"((?:[^"\\]|\\.)*)"', read(run / 'hook.out'))
    return '\n\n'.join(json.loads(f'"{s}"') for s in said)


def talk(run, homes, cwd, ask, model, config, spec):
    desk = run / 'desk'; desk.mkdir(exist_ok=True); rules = read(config / 'AGENTS.md') if config else ''; extra = notes(run, homes, cwd, ask, config, spec) if config else ''
    hands = room.room(run, homes, cwd, ['python3', '-B', '/tmp/tools.py'], config=config, binds=[(HERE / 'tools.py', '/tmp/tools.py')], ro=[Path(str(p).replace('~', str(HOME), 1)) for p in spec.get('ro', [])], env=spec.get('env'))
    (run / 'mcp.json').write_text(json.dumps({'mcpServers': {'room': {'command': hands[0], 'args': hands[1:]}}}))
    (run / 'system.md').write_text('\n\n'.join(x for x in (f'You work on the user\'s computer through the tools bash, read, write and edit. The working directory is {cwd}; there is no other.', rules, shelf(config / 'skills') if config else '') if x))
    argv = ['claude', '-p', '--model', model, '--setting-sources', '', '--tools', '', '--strict-mcp-config', '--mcp-config', str(run / 'mcp.json'), '--allowedTools', 'mcp__room', '--append-system-prompt-file', str(run / 'system.md'), '--output-format', 'stream-json', '--verbose', '--no-session-persistence']
    code, seconds = room.go(['env', '-C', str(desk), *argv], run / 'events.jsonl', run / 'stderr.txt', int(spec.get('minutes', 12)) * 60, given=(f'<system-reminder>\n{extra}\n</system-reminder>\n\n' if extra else '') + ask)
    return code, seconds, parse(run / 'events.jsonl')


def parse(path):
    names, last, steps = collections.Counter(), {}, 0
    for line in read(path).splitlines():
        try: e = json.loads(line)
        except ValueError: continue
        if e.get('type') == 'assistant': steps += 1; names.update(b['name'].removeprefix('mcp__room__') for b in e['message']['content'] if b.get('type') == 'tool_use')
        if e.get('type') == 'result': last = e
    u = last.get('usage') or {}
    return {'reply': last.get('result') or '', 'in': u.get('input_tokens', 0) + round(1.25 * u.get('cache_creation_input_tokens', 0)), 'out': u.get('output_tokens', 0), 'cached': u.get('cache_read_input_tokens', 0), 'steps': steps, 'tools': sum(names.values()), 'names': dict(names), 'usd': round(last.get('total_cost_usd') or 0, 4)}