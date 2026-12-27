"""The guard's checks of each app: real sessions that must name what the harness gave them, and Claude's own files."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

PLUGIN = Path(__file__).resolve().parent.parent

STEPS = ('Orient', 'Define done', 'Build', 'Prove', 'Compound')
QUESTION = ("Answer from the instructions and context you were given at session start only. Do not use any tools and "
            "do not read files. Reply in four short numbered lines: 1) the path of your one rule file; 2) the five "
            "numbered 'Every session' step names; 3) the path of the shared memory vault; 4) the vault project note "
            "path(s) named for this folder. If something was not given to you, write NOT GIVEN for that line.")
_RAW_PROBE_MODELS = os.environ.get('FLEET_GUARD_MODELS', '').strip()
PROBE_MODELS = tuple(m.strip() for m in _RAW_PROBE_MODELS.split(',') if m.strip())
NOTE = 'projects/fleet.md'  # the probes run in the Fleet checkout, whose vault note is this one
USED_UP = re.compile(r'hit your .{0,20}limit|out of (?:usage )?credits', re.I)


def home() -> Path:
    return Path(os.environ.get('HOME') or Path.home())


def sh(command, cwd=None, timeout=300, stdin=None, env=None):
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout, input=stdin,
                              stdin=None if stdin is not None else subprocess.DEVNULL, env={**os.environ, **(env or {})})
        return done.returncode, done.stdout, done.stderr
    except FileNotFoundError:
        return 127, '', f'{command[0]} not found'
    except subprocess.TimeoutExpired:
        return 124, '', 'timed out'


def answer_problems(text: str, note: str = NOTE) -> list[str]:
    """What a probe answer lacks; empty when the session named everything the harness gave it."""
    low = text.lower()
    problems = []
    if '.agents/agents.md' not in low:
        problems.append('rule file not named')
    missing = [step for step in STEPS if step.lower() not in low]
    if missing:
        problems.append('session steps missing: ' + ', '.join(missing))
    if 'work/vault' not in low:
        problems.append('vault not named')
    if note and note.lower() not in low:
        problems.append(f'project note {note} not named')
    return problems


def _events(stdout):
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            yield event


def read_opencode(stdout):
    """(answer, tool calls) from `opencode run --format json`."""
    texts, calls = [], 0
    for event in _events(stdout):
        if event.get('type') == 'text':
            texts.append(str((event.get('part') or {}).get('text') or ''))
        elif event.get('type') == 'tool_use':
            calls += 1
    return (texts[-1] if texts else ''), calls


def read_agy(stdout):
    """(answer, tool calls) from `agy -p --output-format stream-json`."""
    answer, steps = '', set()
    for event in _events(stdout):
        step = event.get('step_update') or {}
        if step.get('step_type') == 'tool':
            steps.add(step.get('step_index'))
        result = event.get('result')
        if isinstance(result, dict):
            answer = str(result.get('response') or '')
    return answer, len(steps)


def read_claude(stdout):
    """(answer, tool calls) from `claude -p --output-format stream-json --verbose`."""
    answer, calls = '', 0
    for event in _events(stdout):
        if event.get('type') == 'assistant':
            calls += sum(1 for part in ((event.get('message') or {}).get('content') or [])
                         if isinstance(part, dict) and part.get('type') == 'tool_use')
        elif event.get('type') == 'result':
            answer = str(event.get('result') or '')
    return answer, calls


def live_probe(app, attempts, reader):
    """Run each attempt (a command) until one gives a clean answer; None means the app could not be checked."""
    last = {'app': app, 'ok': None, 'detail': 'no attempt ran'}
    for command in attempts:
        code, out, err = sh(command, cwd=PLUGIN, timeout=300, env={'OPENCODE_DISABLE_AUTOUPDATE': '1'})
        answer, calls = reader(out)
        if USED_UP.search(out + err + answer):
            last = {'app': app, 'ok': None, 'used_up': True, 'detail': 'the plan is used up for now; nothing was checked'}
            continue
        if code != 0 or not answer.strip():
            why = (err or out).strip().splitlines()[-1:] or ['no output']
            last = {'app': app, 'ok': None, 'detail': f'could not start a session (exit {code}): {why[0][:200]}'}
            continue
        if calls:
            last = {'app': app, 'ok': None, 'detail': f'the session made {calls} tool call(s), so its answer may come from files'}
            continue
        problems = answer_problems(answer)
        return {'app': app, 'ok': not problems,
                'detail': '; '.join(problems) or "a fresh session named the rule file, the five steps, the vault and this folder's note with no tool calls"}
    return last


def probe_opencode():
    if not shutil.which('opencode'):
        return {'app': 'opencode', 'ok': None, 'detail': 'opencode not installed'}
    if PROBE_MODELS:
        attempts = [['opencode', 'run', '--archived', '--format', 'json', '--title', 'harness guard', '-m', model, QUESTION]
                    for model in PROBE_MODELS for _ in range(2)]
    else:
        attempts = [['opencode', 'run', '--archived', '--format', 'json', '--title', 'harness guard', QUESTION]
                    for _ in range(2)]
    return live_probe('opencode', attempts, read_opencode)


def probe_antigravity():
    if not shutil.which('agy'):
        return {'app': 'antigravity', 'ok': None, 'detail': 'agy not installed'}
    attempt = ['agy', '-p', QUESTION, '--output-format', 'stream-json', '--print-timeout', '240s']
    return live_probe('antigravity', [attempt] * 3, read_agy)


def probe_claude():
    """One real Claude Code session (what Claude Desktop's Code tab runs); only with --claude, as it spends Claude usage."""
    if not shutil.which('claude'):
        return {'app': 'claude-live', 'ok': None, 'detail': 'claude not installed'}
    claude_model = os.environ.get('FLEET_GUARD_CLAUDE_MODEL', '').strip()
    attempt = ['claude', '-p', QUESTION]
    if claude_model:
        attempt.extend(['--model', claude_model])
    attempt.extend(['--output-format', 'stream-json', '--verbose'])
    return live_probe('claude-live', [attempt], read_claude)


def check_claude_code():
    """Claude Code and Claude Desktop's Code sessions: the files and plugin Claude reads at session start."""
    h = home()
    kernel = h / '.agents' / 'AGENTS.md'
    link = h / '.claude' / 'CLAUDE.md'
    settings_path = h / '.claude' / 'settings.json'
    if not settings_path.is_file():
        return {'app': 'claude', 'ok': None, 'detail': 'Claude Code not installed'}
    problems = []
    if not (link.exists() and kernel.exists() and link.resolve() == kernel.resolve()):
        problems.append('~/.claude/CLAUDE.md does not point at ~/.agents/AGENTS.md')
    try:
        settings = json.loads(settings_path.read_text(encoding='utf-8'))
    except ValueError:
        settings = {}
        problems.append('settings.json is not valid JSON')
    plugins = settings.get('enabledPlugins') or {}
    if not any(name.startswith('fleet@') and on for name, on in plugins.items()):
        problems.append('the Fleet plugin is off')
    if settings.get('autoMemoryEnabled') is not False:
        problems.append('Claude auto memory is on (a second memory store beside the vault)')
    if plugins.get('remember@claude-plugins-official'):
        problems.append('the remember plugin is on (a second memory store beside the vault)')
    try:
        registered = json.loads((PLUGIN / 'hooks' / 'hooks.json').read_text(encoding='utf-8'))['hooks']['SessionStart']
        hooked = any('decisions_hook.py' in str(hook.get('command', '')) for entry in registered for hook in entry.get('hooks', []))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        hooked = False
    if not hooked:
        problems.append("the Fleet plugin does not register its session-start hook")
    payload = json.dumps({'hook_event_name': 'SessionStart', 'source': 'startup', 'cwd': str(PLUGIN), 'session_id': 'guard'})
    code, out, err = sh([sys.executable, '-I', str(PLUGIN / 'scripts' / 'decisions_hook.py'), '--format', 'claude'],
                        cwd=PLUGIN, timeout=30, stdin=payload)
    try:
        context = json.loads(out).get('hookSpecificOutput', {}).get('additionalContext', '')
    except (ValueError, AttributeError):
        context = ''
    if 'VAULT (memory for every app)' not in context or NOTE not in context:
        problems.append("the session-start hook did not hand over the vault and this folder's note")
    return {'app': 'claude', 'ok': not problems,
            'detail': '; '.join(problems) or 'rule file linked, Fleet hook registered and handing over the vault, one memory store'}


def _desktop_last_start():
    """The last time Claude Desktop started the fleet MCP server, from its own logs ('' when unknown)."""
    last = ''
    for log in (home() / '.config' / 'Claude' / 'logs').glob('mcp*.log'):
        try:
            for line in log.read_text(encoding='utf-8', errors='replace').splitlines()[-4000:]:
                if '[fleet]' in line:
                    match = re.match(r'(\d{4}-\d\d-\d\d)', line)
                    if match and match.group(1) > last:
                        last = match.group(1)
        except OSError:
            continue
    return last


def check_claude_desktop():
    """Claude Desktop chat and Cowork cannot read local files; the fleet MCP server must hand them the harness."""
    config = home() / '.config' / 'Claude' / 'claude_desktop_config.json'
    if not config.is_file():
        return {'app': 'claude-desktop', 'ok': None, 'detail': 'Claude Desktop not installed'}
    problems = []
    try:
        servers = json.loads(config.read_text(encoding='utf-8')).get('mcpServers') or {}
    except (ValueError, AttributeError):
        servers = {}
    entry = servers.get('fleet') if isinstance(servers, dict) else None
    entry = entry if isinstance(entry, dict) else {}
    args = [str(arg) for arg in entry.get('args', [])] if isinstance(entry.get('args'), list) else []
    command = str(entry.get('command') or '')
    if not entry:
        problems.append('the fleet MCP server is not in claude_desktop_config.json')
    elif not (shutil.which(command) or Path(command).is_file()):
        problems.append(f'the fleet MCP entry runs a program that is not there ({command or "none"})')
    elif 'mcp' not in args or not any(Path(arg).name == 'harness.py' and Path(arg).resolve() == (PLUGIN / 'harness.py').resolve()
                                      for arg in args):
        problems.append('the fleet MCP entry does not run this Fleet checkout (`harness.py mcp`)')
    requests = [
        {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
         'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'guard', 'version': '1'}}},
        {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
        {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
        {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'harness_context', 'arguments': {'project': 'fleet'}}},
    ]
    code, out, err = sh([sys.executable, str(PLUGIN / 'harness.py'), 'mcp'], timeout=60,
                        stdin=''.join(json.dumps(r) + '\n' for r in requests), env={'HARNESS_NO_HINDSIGHT': '1'})
    replies = {reply.get('id'): reply for reply in _events(out)}
    tools = ((replies.get(2) or {}).get('result') or {}).get('tools') or []
    described = next((t.get('description', '') for t in tools if t.get('name') == 'harness_context'), '')
    if 'Start every conversation here' not in described:
        problems.append('the harness_context tool does not tell chats to start there')
    try:
        context = json.loads(replies[3]['result']['content'][0]['text'])
    except (KeyError, IndexError, TypeError, ValueError):
        context = {}
    if 'Every session' not in context.get('rules', ''):
        problems.append('harness_context does not return the rule file')
    if 'fleet' not in context.get('project_note', '').lower():
        problems.append('harness_context does not return the project note')
    started = _desktop_last_start()
    seen = f' (Desktop last started it on {started})' if started else ''
    return {'app': 'claude-desktop', 'ok': not problems,
            'detail': '; '.join(problems) or 'the fleet tool tells every chat to start at harness_context, which returns the rules and the vault' + seen}


def check_stolos():
    """Stolos (Fleet IDE): reads shared ~/.agents/AGENTS.md, ~/.agents/skills and fleet MCP entry."""
    h = home()
    data = Path(os.environ.get('FLEET_IDE_DATA') or (Path(os.environ.get('XDG_DATA_HOME') or h / '.local' / 'share') / 'fleet-ide'))
    if not shutil.which('fleet-ide') and not data.is_dir():
        return {'app': 'stolos', 'ok': None, 'detail': 'Stolos not installed'}
    problems = []
    kernel = h / '.agents' / 'AGENTS.md'
    if not kernel.is_file() or 'Every session' not in kernel.read_text(encoding='utf-8', errors='replace'):
        problems.append('~/.agents/AGENTS.md is missing the core rules')
    mcp_file = h / '.agents' / 'mcp.json'
    oc_cfg = ''.join(
        (h / '.config' / 'opencode' / name).read_text(encoding='utf-8', errors='replace')
        for name in ('opencode.json', 'opencode.jsonc')
        if (h / '.config' / 'opencode' / name).is_file()
    )
    mcp_ok = str(PLUGIN / 'harness.py') in oc_cfg
    if not mcp_ok and mcp_file.is_file():
        try:
            entry = (json.loads(mcp_file.read_text(encoding='utf-8')).get('mcpServers') or {}).get('fleet') or {}
            args = [str(a) for a in entry.get('args', [])] if isinstance(entry, dict) else []
            mcp_ok = any(Path(a).name == 'harness.py' for a in args)
        except (ValueError, AttributeError):
            mcp_ok = False
    if not mcp_ok:
        problems.append('the fleet MCP server is not configured in ~/.agents/mcp.json or opencode.json')
    return {'app': 'stolos', 'ok': not problems,
            'detail': '; '.join(problems) or 'shared rules + skills + fleet MCP wired for Stolos'}
