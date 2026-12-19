#!/usr/bin/env python3
"""Daily harness guard: prove every app still starts its sessions on the same rules, memory and skills.

owner(2026-12-12): "promise me (make absolutely sure) each and every session i work in the future across opencode,
antigravity, and claude desktop will follow the same harness methods weve built here, an everexpanding/improving
architecture."

One run: `fleet status`, the authority check and the always-on budget; if the wiring is off, `fleet setup` once and
check again. Then real sessions: OpenCode (on the active session model or `FLEET_GUARD_MODELS`) and Antigravity (`agy -p`) answer four questions that the
harness context answers, with no tool calls allowed; an answer that came from reading files does not count. Claude Code
and Claude Desktop are checked through the exact rule-file link, plugin hook, settings and MCP server they use; with
--claude, one real Claude Code session too (it spends a little Claude usage). The self-improvement loop must be alive,
and the daily intake (`fleet ratchet scout`) runs last. An app that could not be checked is a problem, not a pass. A
problem that setup could not repair adds one line to the vault inbox and at most one desktop notification a day.

Usage: guard.py run [--no-live] [--claude] | status | install-timer [--dry-run]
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
        attempts = [['opencode', 'run', '--standalone', '--archived', '--format', 'json', '--title', 'harness guard', '-m', model, QUESTION]
                    for model in PROBE_MODELS for _ in range(2)]
    else:
        attempts = [['opencode', 'run', '--standalone', '--archived', '--format', 'json', '--title', 'harness guard', QUESTION]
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


def stale_copies():
    """App copies of the Fleet skills that no longer match the source, e.g. after a skill edit without `fleet setup`."""
    h = home()
    try:
        version = json.loads((PLUGIN / 'plugin.json').read_text(encoding='utf-8'))['version']
    except (OSError, ValueError, KeyError):
        version = ''
    codex = Path(os.environ.get('CODEX_HOME') or h / '.codex')
    copies = {'antigravity': h / '.gemini' / 'config' / 'plugins' / 'fleet' / 'skills',
              'codex': codex / 'plugins' / 'cache' / 'fleet-local' / 'fleet' / version / 'skills'}

    def listing(root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in Path(root).rglob('*.md') if p.is_file()}
    source = listing(PLUGIN / 'skills')
    return [app for app, path in copies.items() if path.is_dir() and listing(path) != source]


def check_wiring():
    problems = []
    code, out, err = sh([sys.executable, str(PLUGIN / 'harness.py'), 'status'], timeout=300)
    for line in out.splitlines():
        match = re.match(r'^\s{2}(\w[\w-]*)\s+(MISSING|FAIL|STALE|OFF|DRIFT|BROKEN)\b\s*(.*)$', line)
        if match and match.group(1) != 'guard':  # the guard's own row reports the last run, not the wiring
            problems.append(f'{match.group(1)}: {match.group(3).strip()}')
    # status exits 1 for any failed row, including the guard's own last run; that row must not lock the guard out.
    guard_row_failed = any(re.match(r'^\s{2}guard\s+MISSING\b', line) for line in out.splitlines())
    if code and not problems and not guard_row_failed:
        detail = ' '.join(err.strip().splitlines())[:300]
        problems.append(f'harness status failed (exit {code})' + (f': {detail}' if detail else ''))
    problems += [f'{app}: its copy of the Fleet skills is out of date' for app in stale_copies()]
    code, out, err = sh([sys.executable, str(PLUGIN / 'scripts' / 'authority_check.py')], timeout=120)
    if code:
        problems.append('authority check: ' + ' '.join(l.strip() for l in out.splitlines() if l.strip().startswith('-'))[:300])
    code, out, err = sh([sys.executable, str(PLUGIN / 'scripts' / 'ratchet.py'), 'measure'], timeout=120)
    if 'within budget' not in out:
        problems.append('always-on budget: ' + out.strip()[-200:])
    return problems


def check_evolve(now=None):
    """The self-improvement loop is alive: its last run did not crash, it ran within four days, nothing waits too long."""
    now = now or datetime.now(timezone.utc)
    folder = state_dir() / 'evolve'
    log = folder / 'log.md'
    entries = [line for line in (log.read_text(encoding='utf-8', errors='replace').splitlines() if log.is_file() else [])
               if re.match(r'^- \d{4}-\d\d-\d\dT', line)]
    if not entries:
        return ['the self-improvement loop has never run: `fleet evolve run`']
    match = re.match(r'^- (\d{4}-\d\d-\d\d)T\S*\s+([A-Za-z][A-Za-z ]*?):', entries[-1])
    if not match:
        return [f'the last self-improvement log entry could not be read: {entries[-1][:120]}']
    day, outcome = match.group(1), match.group(2).upper()
    problems = []
    if outcome == 'FAILED':
        problems.append(f'the last self-improvement run failed ({day}): {entries[-1][len(match.group(0)):].strip()[:160]}')
    if (now.date() - datetime.strptime(day, '%Y-%m-%d').date()).days > 4:
        problems.append(f'no self-improvement run since {day}')
    try:
        pending = json.loads((folder / 'state.json').read_text(encoding='utf-8')).get('pending') or []
    except (OSError, ValueError, AttributeError):
        pending = []
    for item in pending:
        try:
            waited = (now.date() - datetime.strptime(str(item.get('since', ''))[:8], '%Y%m%d').date()).days
        except (ValueError, AttributeError):
            problems.append('a saved self-improvement change has no readable date')
            break
        if waited > 4:
            problems.append(f'a self-improvement change that passed every check has waited {waited} days for a clean Fleet checkout')
            break
    return problems


def run_intake():
    """The daily intake; returns (summary, problem or '')."""
    code, out, err = sh([sys.executable, str(PLUGIN / 'scripts' / 'ratchet.py'), 'scout'], timeout=900)
    try:
        report = json.loads(out)
    except ValueError:
        report = {}
    if code != 0 or not report:
        return {}, f'the daily intake did not finish (exit {code}): ' + ' '.join((err or out).split())[-160:]
    intake = report.get('intake') or {}
    if not intake.get('channels'):
        return report, 'the daily intake watches no channel (vault methods/intake.md)'
    if len(intake.get('errors') or []) >= intake['channels']:
        return report, 'the daily intake could not read any watched channel'
    return report, ''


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


def _safe(app, check):
    """A check that crashes is a failed check, and the run still records its result."""
    try:
        return check()
    except Exception as error:
        return {'app': app, 'ok': False, 'detail': f'the check crashed: {type(error).__name__}: {error}'[:300]}


def _run_daily_shortlist(today: str) -> dict:
    """Best-effort Signal Factory scan + due follow-up checks + meta-scout + offline top-3 shortlist."""
    summary: dict = {'scan': None, 'checks': None, 'scout': None, 'proposals': [], 'paths': [], 'errors': []}
    state = state_dir()
    vault = vault_root()
    try:
        from harness_runtime import signals as sig_rt
    except Exception as error:
        summary['errors'].append(f'signals import: {type(error).__name__}: {error}'[:200])
        sig_rt = None

    if sig_rt is not None:
        for key, fn in (
            ('scan', lambda: sig_rt.scan_sources(state_root=state, vault_path=vault)),
            ('checks', lambda: sig_rt.run_due_checks(state_root=state)),
            ('scout', lambda: sig_rt.run_meta_scout(state_root=state)),
        ):
            try:
                summary[key] = fn()
            except Exception as error:
                summary['errors'].append(f'{key}: {type(error).__name__}: {error}'[:200])

    try:
        scripts_dir = str(PLUGIN / 'scripts')
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import ideate  # noqa: E402
        if hasattr(ideate, 'propose_specs'):
            res = ideate.propose_specs(project='fleet', top=3, live=False, state_root=state, vault_path=vault)
        else:
            res = ideate.propose(project='fleet', top_k=3, offline=True)
        summary['proposals'] = (res or {}).get('proposals') or []
    except Exception as error:
        summary['errors'].append(f'ideate: {type(error).__name__}: {error}'[:200])

    lines = [f'# Daily Morning Shortlist ({today})', '']
    scan = summary['scan'] or {}
    checks = summary['checks'] or {}
    scout = summary['scout'] or {}
    lines.append(
        f"- Signals: scanned={scan.get('scanned', '?')}, added={scan.get('added', '?')}, "
        f"open_reports={scan.get('open_reports', '?')} | "
        f"Due checks: checked={checks.get('checked', '?')}, passed={checks.get('passed', '?')}, failed={checks.get('failed', '?')} | "
        f"Meta-scout observations: {scout.get('observations', '?')}"
    )
    lines.append('')
    lines.append('## Top 3 Proposals')
    lines.append('')
    if summary['proposals']:
        for idx, prop in enumerate(summary['proposals'][:3], 1):
            goal = ((prop.get('nlspec') or {}).get('goal') or '').strip()
            lines.append(f"{idx}. **[{prop.get('score', '?')}] ({prop.get('area', 'fleet')}) {prop.get('title', 'Untitled')}**")
            if prop.get('rationale'):
                lines.append(f"   - Rationale: {prop['rationale']}")
            if goal:
                lines.append(f"   - Goal: {goal}")
    else:
        lines.append('_No proposals generated._')
    if summary['errors']:
        lines.append('')
        lines.append('## Non-fatal errors')
        for err in summary['errors']:
            lines.append(f'- {err}')
    digest = '\n'.join(lines).rstrip() + '\n'

    state_out = state / 'signals' / 'daily-shortlist.md'
    try:
        state_out.parent.mkdir(parents=True, exist_ok=True)
        state_out.write_text(digest, encoding='utf-8')
        summary['paths'].append(str(state_out))
    except OSError as error:
        summary['errors'].append(f'write state shortlist: {error}'[:200])

    if (vault / 'Home.md').is_file():
        vault_out = vault / 'harness' / 'daily-shortlist.md'
        try:
            vault_out.parent.mkdir(parents=True, exist_ok=True)
            vault_out.write_text(digest, encoding='utf-8')
            summary['paths'].append(str(vault_out))
        except OSError as error:
            summary['errors'].append(f'write vault shortlist: {error}'[:200])
    return summary


def run_guard(live=True, claude=False):
    stamp = datetime.now(timezone.utc)
    today = stamp.strftime('%Y-%m-%d')
    folder = state_dir() / 'guard'
    folder.mkdir(parents=True, exist_ok=True)
    def wiring_now():
        try:
            return check_wiring()
        except Exception as error:
            return [f'the wiring check crashed: {type(error).__name__}: {error}'[:300]]
    wiring = wiring_now()
    repaired = None
    if wiring:
        code, out, err = sh([sys.executable, str(PLUGIN / 'scripts' / 'install.py')], timeout=900)
        after = wiring_now()
        repaired = {'before': wiring, 'setup_exit': code, 'after': after}
        wiring = after
    apps = [_safe('claude', check_claude_code), _safe('claude-desktop', check_claude_desktop)]
    if live:
        apps += [_safe('opencode', probe_opencode), _safe('antigravity', probe_antigravity)]
    if claude:
        apps.append(_safe('claude-live', probe_claude))
    problems = [f'wiring: {p}' for p in wiring] + [f"{a['app']}: {a['detail']}" for a in apps if a['ok'] is False]
    # An installed app that could not be checked is not a pass, including a used-up plan: it was not checked today.
    problems += [f"{a['app']}: could not be checked: {a['detail']}" for a in apps
                 if a['ok'] is None and 'not installed' not in a['detail']]
    evolve_check = _safe('evolve', lambda: {'app': 'evolve', 'ok': None, 'problems': check_evolve()})
    problems += evolve_check['problems'] if 'problems' in evolve_check else [f"self-improvement: {evolve_check['detail']}"]
    code, out, err = sh(['systemctl', '--user', 'is-active', 'fleet-guard.timer'], timeout=10)
    timer_state = out.strip()
    if code != 0 or timer_state != 'active':
        problems.append(f'the daily guard timer is off ({timer_state or "no output"}): `fleet guard install-timer`')
    try:
        report, intake_problem = run_intake()
    except Exception as error:
        report, intake_problem = {}, f'the daily intake crashed: {type(error).__name__}: {error}'[:300]
    if intake_problem:
        problems.append(intake_problem)
    code, out, err = sh(['git', '-C', str(PLUGIN), 'rev-parse', '--short', 'HEAD'], timeout=10)
    result = {'time': stamp.isoformat(timespec='seconds'), 'fleet_commit': out.strip(), 'ok': not problems, 'apps': apps,
              'wiring': wiring, 'repaired': repaired, 'problems': problems,
              'unchecked': [f"{a['app']}: {a['detail']}" for a in apps if a['ok'] is None],
              'intake': report.get('intake', {})}
    (folder / 'last.json').write_text(json.dumps(result, indent=1) + '\n', encoding='utf-8')
    with (folder / 'log.md').open('a', encoding='utf-8') as log:
        log.write(f"- {result['time']} {'PASS' if result['ok'] else 'FAIL'} (Fleet {result['fleet_commit']})"
                  + (f": {'; '.join(problems)[:500]}" if problems else '')
                  + (' (repaired by setup)' if repaired and not wiring else '') + '\n')
    if problems and _write_inbox(problems, today):
        notified = folder / 'notified'
        if (notified.read_text(encoding='utf-8').strip() if notified.is_file() else '') != today and shutil.which('notify-send'):
            sh(['notify-send', 'Harness guard: a session app lost the harness', '; '.join(problems)[:200]], timeout=10)
            notified.write_text(today, encoding='utf-8')
    try:
        _run_daily_shortlist(today)
    except Exception:
        pass
    return result


def install_timer(dry_run=False):
    units = Path(os.environ.get('XDG_CONFIG_HOME') or home() / '.config') / 'systemd' / 'user'
    path = f'{home()}/.local/bin:/usr/local/bin:/usr/bin'
    files = {
        'fleet-guard.service': (
            '[Unit]\nDescription=Fleet harness guard: every app still loads the same rules, memory and skills\n'
            'After=network-online.target\n\n'
            f'[Service]\nType=oneshot\nEnvironment=PATH={path}\n'
            f'ExecStart={sys.executable} {Path(__file__).resolve()} run\nTimeoutStartSec=90min\n'),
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
    runner.add_argument('--claude', action='store_true', help='Also run one real Claude Code session (spends a little Claude usage)')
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
        data = run_guard(live=not args.no_live, claude=args.claude)
    print(f"harness guard {data['time']} (Fleet {data.get('fleet_commit', '?')}): {'PASS' if data['ok'] else 'FAIL'}")
    for app in data['apps']:
        mark = {True: 'ok  ', False: 'FAIL', None: 'n/a '}[app['ok']]
        print(f"  {app['app']:<15}{mark}  {app['detail']}")
    for problem in data['wiring']:
        print(f'  wiring         FAIL  {problem}')
    if data.get('repaired'):
        print('  repair         `fleet setup` ran: ' + ('fixed it' if not data['wiring'] else 'did not fix everything'))
    shown = {f"{a['app']}: {a['detail']}" for a in data['apps']}
    for problem in data['problems']:
        if not problem.startswith('wiring:') and problem not in shown:
            print(f'  problem        {problem}')
    intake = data.get('intake') or {}
    if intake:
        print(f"  intake         {intake.get('channels', 0)} channels, {intake.get('new', 0)} new uploads"
              + (f", unreadable: {', '.join(intake.get('errors'))}" if intake.get('errors') else ''))
    return 0 if data['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
