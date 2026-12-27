#!/usr/bin/env python3
"""Harness guard: prove every app still starts its sessions on the same rules, memory and skills.

owner(2026-12-12): "promise me (make absolutely sure) each and every session i work in the future across opencode,
antigravity, and claude desktop will follow the same harness methods weve built here, an everexpanding/improving
architecture."

It runs only when someone runs it. owner(2026-12-22): "remove any scheduled/automated tasks, i dont always have usage
available".

One run: `fleet status`, the authority check and the always-on budget; if the wiring is off, `fleet setup` once and
check again. Then real sessions: OpenCode (on the active session model or `FLEET_GUARD_MODELS`) and Antigravity
(`agy -p`) answer four questions that the harness context answers, with no tool calls allowed; an answer that came from
reading files does not count. Claude Code and Claude Desktop are checked through the exact rule-file link, plugin hook,
settings and MCP server they use; with --claude, one real Claude Code session too (it spends a little Claude usage). The
intake (`fleet ratchet scout`) runs last. An app that could not be checked is a problem, not a pass. A problem that setup
could not repair adds one line to the vault inbox and at most one desktop notification a day.

Usage: guard.py run [--no-live] [--claude] | status
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import sys

PLUGIN = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(PLUGIN / 'scripts'), str(PLUGIN)]  # `python3 -I` leaves the script's folder off the path
from guard_probes import check_claude_code, check_claude_desktop, check_stolos, home, probe_antigravity, probe_claude, probe_opencode, sh  # noqa: E402
from harness_runtime.core import state_dir, vault_root  # noqa: E402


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
        if match:
            problems.append(f'{match.group(1)}: {match.group(3).strip()}')
    if code and not problems:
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


def run_intake():
    """The intake; returns (summary, problem or '')."""
    code, out, err = sh([sys.executable, str(PLUGIN / 'scripts' / 'ratchet.py'), 'scout'], timeout=900)
    try:
        report = json.loads(out)
    except ValueError:
        report = {}
    if code != 0 or not report:
        return {}, f'the intake did not finish (exit {code}): ' + ' '.join((err or out).split())[-160:]
    intake = report.get('intake') or {}
    if not intake.get('channels'):
        return report, 'the intake watches no channel (vault methods/intake.md)'
    if len(intake.get('errors') or []) >= intake['channels']:
        return report, 'the intake could not read any watched channel'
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
    apps = [_safe('claude', check_claude_code), _safe('claude-desktop', check_claude_desktop), _safe('stolos', check_stolos)]
    if live:
        apps += [_safe('opencode', probe_opencode), _safe('antigravity', probe_antigravity)]
    if claude:
        apps.append(_safe('claude-live', probe_claude))
    problems = [f'wiring: {p}' for p in wiring] + [f"{a['app']}: {a['detail']}" for a in apps if a['ok'] is False]
    # An installed app that could not be checked is not a pass, including a used-up plan: it was not checked today.
    problems += [f"{a['app']}: could not be checked: {a['detail']}" for a in apps
                 if a['ok'] is None and 'not installed' not in a['detail']]
    try:
        report, intake_problem = run_intake()
    except Exception as error:
        report, intake_problem = {}, f'the intake crashed: {type(error).__name__}: {error}'[:300]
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
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    runner = sub.add_parser('run', help='Check every app now, repair drift, and record the result')
    runner.add_argument('--no-live', action='store_true', help='Skip the real OpenCode and Antigravity sessions')
    runner.add_argument('--claude', action='store_true', help='Also run one real Claude Code session (spends a little Claude usage)')
    sub.add_parser('status', help='Show the last result')
    args = parser.parse_args(argv)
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
