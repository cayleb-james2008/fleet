#!/usr/bin/env python3
"""Where time and usage went in your OpenCode sessions, what was lost, and what fixes it. Reads history only: no model, no spend, no timer."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness_runtime.core import state_dir  # noqa: E402
from harness_runtime.efficiency import history, report  # noqa: E402


def host_cli() -> str:
    """The program that talks to the running OpenCode: the desktop app brings its own."""
    found = sorted(Path.home().glob('.local/share/rune-opencode/cli/*/opencode-cli'), key=lambda path: path.stat().st_mtime)
    return str(found[-1]) if found else shutil.which('opencode') or ''


def start_parts(session: str) -> str:
    """What a session carries before its first word of work, largest first."""
    program = host_cli()
    if not program:
        return 'OpenCode was not found, so the parts cannot be listed.'
    done = subprocess.run([program, 'api', 'GET', f'/api/experimental/session/{session}/context/usage'], capture_output=True, text=True, timeout=60)
    try:
        prompt = json.loads(done.stdout)['data']['prompt']
    except (ValueError, KeyError, TypeError):
        return f'OpenCode gave no answer for {session}: {(done.stderr or done.stdout)[:200]}'
    parts = Counter()
    for tool in prompt.get('tools') or []:
        name = str(tool.get('label') or '?')
        parts['tools: ' + (name.split('_')[0] + ' (each one in every session)' if '_' in name else name)] += tool.get('tokens') or 0
    for part in prompt.get('system') or []:
        parts['text: ' + str(part.get('label') or part.get('key') or '?')] += part.get('tokens') or 0
    rows = [f'{count:>7,}  {name}' for name, count in parts.most_common(14)]
    return '\n'.join([f'{sum(parts.values()):,} tokens of tools and instructions in {session}, largest first:', *rows])


def newest_lead(hours: float) -> str:
    now = time.time()
    seen = history.read(now - hours * 3600, now, calls=False)
    return next((s.session for s in reversed(seen.steps) if not seen.is_helper(s.session)), '')


def errors(hours: float) -> str:
    now = time.time()
    seen = history.read(now - hours * 3600, now)
    kinds, sample = Counter(), {}
    for call in seen.calls:
        if call.error:
            said = re.search(r'"message":\s*"((?:[^"\\]|\\.)*)"', call.error)
            words = ' '.join((said[1] if said else call.error).split())[:110]
            kind = re.sub(r"/[^\s'\"]+|\d+|ses_\w+", '…', words)
            kinds[kind] += 1
            sample.setdefault(kind, words)
    if not kinds:
        return 'No call failed.'
    return '\n'.join(f'{count:>5}  {sample[kind]}' for kind, count in kinds.most_common(15))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='fleet efficiency', description=__doc__)
    parser.add_argument('--hours', type=float, default=48, help='how far back to look (default 48)')
    parser.add_argument('--ago', type=float, default=0, help='end the window this many hours ago, to compare with an earlier one')
    parser.add_argument('--session', default='', help='only this session and its helpers')
    parser.add_argument('--start', action='store_true', help='what the newest session (or --session) carries before its first word of work')
    parser.add_argument('--errors', action='store_true', help='refused and failed calls, by message')
    parser.add_argument('--line', action='store_true', help='refresh the one line that every new session gets, and print it')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.line:
            os.nice(10)
            print(report.save_line(state_dir()))
        elif args.start:
            print(start_parts(args.session or newest_lead(args.hours)))
        elif args.errors:
            print(errors(args.hours))
        else:
            found = report.measure(args.hours, time.time() - args.ago * 3600, args.session)
            print(json.dumps(found, indent=1) if args.json else report.text(found))
    except FileNotFoundError as gone:
        print(f'{gone}. `fleet efficiency` reads OpenCode sessions only.', file=sys.stderr)
        return 1
    except sqlite3.Error as broken:
        print(f'The OpenCode history at {history.database()} cannot be read: {broken}. If an OpenCode update changed its shape, '
              'harness_runtime/efficiency/history.py is the one file to mend.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())