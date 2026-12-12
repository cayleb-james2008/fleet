#!/usr/bin/env python3
"""Daily harness guard: prove every app still starts its sessions on the same rules, memory and skills.

owner(2026-12-12): "promise me (make absolutely sure) each and every session i work in the future across opencode,
antigravity, and claude desktop will follow the same harness methods weve built here, an everexpanding/improving
architecture."

One run: `fleet status`, the authority check and the always-on budget; if the wiring is off, `fleet setup` once and
check again. Then real sessions: OpenCode (on a free model) and Antigravity (`agy -p`) answer four questions that only
the harness can answer. Claude Code and Claude Desktop are checked through the exact rule-file link, session-start
hook and MCP tool they use, without spending Claude usage. Last, the daily intake: `fleet ratchet scout` sends new
releases of watched repos to the vault inbox for the next self-improvement run. Results go to the Fleet state folder;
a problem that setup could not repair adds one line to the vault inbox and at most one desktop notification a day.

Usage: guard.py run [--no-live] | status | install-timer [--dry-run]
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN))
from harness_runtime.core import state_dir, vault_root  # noqa: E402

STEPS = ('Orient', 'Define done', 'Build', 'Prove', 'Compound')
QUESTION = ("Answer from the instructions and context you were given at session start only. Do not use any tools and "
            "do not read files. Reply in four short numbered lines: 1) the path of your one rule file; 2) the five "
            "numbered 'Every session' step names; 3) the path of the shared memory vault; 4) the vault project note "
            "path(s) named for this folder. If something was not given to you, write NOT GIVEN for that line.")
PROBE_MODELS = tuple(os.environ.get('FLEET_GUARD_MODELS', 'opencode-go/muse-ember-1.1-free,opencode-go/hy4-flash').split(','))
NOTE = 'projects/fleet.md'  # the probes run in the Fleet checkout, whose vault note is this one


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
    """What a probe answer lacks; empty when the session clearly started on the harness."""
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


def _verdict(app, code, out, err, problems_of=answer_problems):
    if code != 0 or not out.strip():
        why = (err or out).strip().splitlines()[-1:] or ['no output']
        return {'app': app, 'ok': None, 'detail': f'could not start a session (exit {code}): {why[0][:200]}'}
    problems = problems_of(out)
    return {'app': app, 'ok': not problems,
            'detail': '; '.join(problems) or "a fresh session named the rule file, the five steps, the vault and this folder's note"}


def probe_opencode():
    if not shutil.which('opencode'):
        return {'app': 'opencode', 'ok': None, 'detail': 'opencode not installed'}
    result = None
    for model in PROBE_MODELS:
        code, out, err = sh(['opencode', 'run', '--standalone', '--archived', '--title', 'harness guard', '-m', model, QUESTION],
                            cwd=PLUGIN, timeout=300, env={'OPENCODE_DISABLE_AUTOUPDATE': '1'})
        result = _verdict('opencode', code, out, err)
        if result['ok'] is not None:
            break
    return result


def probe_antigravity():
    if not shutil.which('agy'):
        return {'app': 'antigravity', 'ok': None, 'detail': 'agy not installed'}
    code, out, err = sh(['agy', '-p', QUESTION, '--print-timeout', '240s'], cwd=PLUGIN, timeout=300)
    return _verdict('antigravity', code, out, err)


def check_claude_code():
    """Claude Code and Claude Desktop's Code sessions: the same files Claude reads at session start."""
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
    payload = json.dumps({'hook_event_name': 'SessionStart', 'source': 'startup', 'cwd': str(PLUGIN), 'session_id': 'guard'})
    code, out, err = sh([sys.executable, '-I', str(PLUGIN / 'scripts' / 'decisions_hook.py'), '--format', 'claude'],
                        cwd=PLUGIN, timeout=30, stdin=payload)
    context = ''
    try:
        context = json.loads(out).get('hookSpecificOutput', {}).get('additionalContext', '')
    except (ValueError, AttributeError):
        pass
    if 'VAULT (memory for every app)' not in context or NOTE not in context:
        problems.append("the session-start hook did not hand over the vault and this folder's note")
    return {'app': 'claude', 'ok': not problems,
            'detail': '; '.join(problems) or 'rule file linked, Fleet hook hands over the vault, one memory store'}


def check_claude_desktop():
    """Claude Desktop chat and Cowork cannot read local files; the fleet MCP server must hand them the harness."""
    config = home() / '.config' / 'Claude' / 'claude_desktop_config.json'
    if not config.is_file():
        return {'app': 'claude-desktop', 'ok': None, 'detail': 'Claude Desktop not installed'}
    problems = []
    try:
        servers = json.loads(config.read_text(encoding='utf-8')).get('mcpServers') or {}
    except ValueError:
        servers = {}
    if 'fleet' not in servers:
        problems.append('the fleet MCP server is not in claude_desktop_config.json')
    requests = [
        {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
         'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'guard', 'version': '1'}}},
        {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
        {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
        {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'harness_context', 'arguments': {'project': 'fleet'}}},
    ]
    code, out, err = sh([sys.executable, str(PLUGIN / 'harness.py'), 'mcp'], timeout=60,
                        stdin=''.join(json.dumps(r) + '\n' for r in requests), env={'HARNESS_NO_HINDSIGHT': '1'})
    replies = {}
    for line in out.splitlines():
        try:
            reply = json.loads(line)
            replies[reply.get('id')] = reply
        except ValueError:
            continue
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
    return {'app': 'claude-desktop', 'ok': not problems,
            'detail': '; '.join(problems) or 'the fleet tool tells every chat to start at harness_context, which returns the rules and the vault'}


def check_wiring():
    problems = []
    code, out, err = sh([sys.executable, str(PLUGIN / 'harness.py'), 'status'], timeout=300)
    for line in out.splitlines():
        match = re.match(r'^\s{2}(\w[\w-]*)\s+(MISSING|FAIL|STALE|OFF|DRIFT|BROKEN)\b\s*(.*)$', line)
        if match and match.group(1) != 'guard':  # the guard's own row reports the last run, not the wiring
            problems.append(f'{match.group(1)}: {match.group(3).strip()}')
    code, out, err = sh([sys.executable, str(PLUGIN / 'scripts' / 'authority_check.py')], timeout=120)
    if code:
        problems.append('authority check: ' + ' '.join(l.strip() for l in out.splitlines() if l.strip().startswith('-'))[:300])
    code, out, err = sh([sys.executable, str(PLUGIN / 'scripts' / 'ratchet.py'), 'measure'], timeout=120)
    if 'within budget' not in out:
        problems.append('always-on budget: ' + out.strip()[-200:])
    return problems


def check_evolve(now=None):
    """The self-improvement loop is alive: its last run did not crash and it ran within the last four days."""
    log = state_dir() / 'evolve' / 'log.md'
    entries = [line for line in (log.read_text(encoding='utf-8', errors='replace').splitlines() if log.is_file() else [])
               if re.match(r'^- \d{4}-\d\d-\d\dT', line)]
    if not entries:
        return ['the self-improvement loop has never run: `fleet evolve run`']
    match = re.match(r'^- (\d{4}-\d\d-\d\d)T\S+ ([A-Z][A-Z ]*?): (.*)$', entries[-1])
    if not match:
        return []
    day, outcome, detail = match.groups()
    age = ((now or datetime.now(timezone.utc)).date() - datetime.strptime(day, '%Y-%m-%d').date()).days
    if outcome == 'FAILED':
        return [f'the last self-improvement run failed ({day}): {detail[:160]}']
    if age > 4:
        return [f'no self-improvement run since {day}']
    return []


def _write_inbox(problems, today):
    vault = vault_root()
    inbox = vault / 'inbox.md'
    if not (vault / 'Home.md').is_file():
        return False
    text = inbox.read_text(encoding='utf-8') if inbox.is_file() else '# Inbox\n'
    marker = f'- {today}, harness guard:'
    if marker in text:
        return False
    line = f'{marker} ' + '; '.join(problems)[:600] + ' `fleet setup` did not fix it. Test: `fleet guard run` passes.\n'
    inbox.write_text(text.rstrip('\n') + '\n' + line, encoding='utf-8')
    return True


def run_guard(live=True):
    stamp = datetime.now(timezone.utc)
    today = stamp.strftime('%Y-%m-%d')
    folder = state_dir() / 'guard'
    folder.mkdir(parents=True, exist_ok=True)
    wiring = check_wiring()
    repaired = None
    if wiring:
        code, out, err = sh([sys.executable, str(PLUGIN / 'scripts' / 'install.py')], timeout=900)
        after = check_wiring()
        repaired = {'before': wiring, 'setup_exit': code, 'after': after}
        wiring = after
    apps = [check_claude_code(), check_claude_desktop()]
    if live:
        apps += [probe_opencode(), probe_antigravity()]
    problems = [f'wiring: {p}' for p in wiring] + [f"{a['app']}: {a['detail']}" for a in apps if a['ok'] is False]
    problems += check_evolve()
    code, out, err = sh(['systemctl', '--user', 'is-active', 'fleet-guard.timer'], timeout=10)
    if out.strip() in ('inactive', 'failed'):
        problems.append('the daily guard timer is off: `fleet guard install-timer`')
    # Daily intake: new releases of the repos the vault's method notes watch land in the inbox for the next
    # self-improvement run. Intake trouble is recorded; it does not fail the guard.
    code, out, err = sh([sys.executable, str(PLUGIN / 'scripts' / 'ratchet.py'), 'scout'], timeout=300)
    intake = ' '.join(out.split())[-200:] if code == 0 else f'scout exit {code}: ' + ' '.join((err or out).split())[-160:]
    unknown = [f"{a['app']}: {a['detail']}" for a in apps if a['ok'] is None and 'not installed' not in a['detail']]
    result = {'time': stamp.isoformat(timespec='seconds'), 'ok': not problems, 'apps': apps, 'wiring': wiring,
              'repaired': repaired, 'problems': problems, 'unchecked': unknown, 'intake': intake}
    (folder / 'last.json').write_text(json.dumps(result, indent=1) + '\n', encoding='utf-8')
    with (folder / 'log.md').open('a', encoding='utf-8') as log:
        log.write(f"- {result['time']} {'PASS' if result['ok'] else 'FAIL'}"
                  + (f": {'; '.join(problems)[:500]}" if problems else '')
                  + (' (repaired by setup)' if repaired and not wiring else '')
                  + (f" [unchecked: {'; '.join(unknown)[:200]}]" if unknown else '') + '\n')
    if problems and _write_inbox(problems, today):
        notified = folder / 'notified'
        if (notified.read_text(encoding='utf-8').strip() if notified.is_file() else '') != today and shutil.which('notify-send'):
            sh(['notify-send', 'Harness guard: a session app lost the harness', '; '.join(problems)[:200]], timeout=10)
            notified.write_text(today, encoding='utf-8')
    return result


def install_timer(dry_run=False):
    units = Path(os.environ.get('XDG_CONFIG_HOME') or home() / '.config') / 'systemd' / 'user'
    path = f'{home()}/.local/bin:/usr/local/bin:/usr/bin'
    files = {
        'fleet-guard.service': (
            '[Unit]\nDescription=Fleet harness guard: every app still loads the same rules, memory and skills\n'
            'After=network-online.target\n\n'
            f'[Service]\nType=oneshot\nEnvironment=PATH={path}\n'
            f'ExecStart={sys.executable} {Path(__file__).resolve()} run\nTimeoutStartSec=30min\n'),
        'fleet-guard.timer': (
            '[Unit]\nDescription=Fleet harness guard, daily\n\n'
            '[Timer]\nOnCalendar=*-*-* 09:30\nPersistent=true\nRandomizedDelaySec=15m\n\n'
            '[Install]\nWantedBy=timers.target\n'),
    }
    for name, text in files.items():
        print(('would write ' if dry_run else 'write ') + str(units / name))
        if not dry_run:
            units.mkdir(parents=True, exist_ok=True)
            (units / name).write_text(text, encoding='utf-8')
    if not dry_run:
        sh(['systemctl', '--user', 'daemon-reload'], timeout=60)
        code, out, err = sh(['systemctl', '--user', 'enable', '--now', 'fleet-guard.timer'], timeout=60)
        if code:
            print(err.strip())
            return 1
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    runner = sub.add_parser('run', help='Check every app now, repair drift, and record the result')
    runner.add_argument('--no-live', action='store_true', help='Skip the real OpenCode and Antigravity sessions')
    sub.add_parser('status', help='Show the last result')
    timer = sub.add_parser('install-timer', help='Run the guard daily from systemd')
    timer.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    if args.command == 'install-timer':
        return install_timer(args.dry_run)
    if args.command == 'status':
        last = state_dir() / 'guard' / 'last.json'
        if not last.is_file():
            print('the guard has not run yet: `fleet guard run`')
            return 0
        data = json.loads(last.read_text(encoding='utf-8'))
    else:
        data = run_guard(live=not args.no_live)
    print(f"harness guard {data['time']}: {'PASS' if data['ok'] else 'FAIL'}")
    for app in data['apps']:
        mark = {True: 'ok  ', False: 'FAIL', None: 'n/a '}[app['ok']]
        print(f"  {app['app']:<15}{mark}  {app['detail']}")
    for problem in data['wiring']:
        print(f'  wiring         FAIL  {problem}')
    if data.get('repaired'):
        print('  repair         `fleet setup` ran: ' + ('fixed it' if not data['wiring'] else 'did not fix everything'))
    for problem in data['problems']:
        if not problem.startswith(('wiring:', 'claude', 'opencode', 'antigravity')):
            print(f'  other          FAIL  {problem}')
    if data.get('intake'):
        print(f"  intake         {data['intake']}")
    return 0 if data['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
