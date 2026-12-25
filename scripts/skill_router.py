#!/usr/bin/env python3
"""Name the skills a request needs, so nobody has to call them, and keep their text current.

owner(2026-12-14): "I dont want to worry about calling skills or tools when im prompting, id like the method to be kept
up to date with each new session breifly checking the skills and updating them in the categories its working in"

The catalog is `<vault>/skills.json`: categories (prompt words, folder markers, SKILL.md files to read) and upstream
sources. Every app's per-prompt hook runs this; it only adds a short note, never refuses anything, and stays silent on
any error. Skills are named by path, so they need not sit in the app's skill menu.

Updates: when a category is in play, its sources are checked at most every 12 hours, waiting 3 seconds and then
finishing in the background. Plain text changes are applied and the old files kept under <state>/skill-backups.
Anything else (new script, executable, link, risky instruction, new web host) is held and noted in the vault inbox.
Offline keeps what is installed.

Usage: skill_router.py --format claude|codex|antigravity|opencode (hook payload on stdin)
       skill_router.py --check | --route "a prompt" | --refresh SOURCE_ID... | --apply SOURCE_ID...
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys

# `python3 -I` leaves this folder and the package root off the path
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
from harness_runtime.core import state_dir  # noqa: E402
from skill_catalog import check, load_catalog, skill_path  # noqa: E402,F401
from skill_match import forged_tools_note, match, note, ranked  # noqa: E402
from skill_sources import _git, _read_json, _record, _write_json, freshen, refresh  # noqa: E402,F401


def _antigravity_prompt(payload: dict) -> str:
    if payload.get('lastUserInput'):
        return str(payload['lastUserInput'])
    try:
        with open(payload['transcriptPath'], 'rb') as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - 400_000))
            lines = handle.read().decode('utf-8', 'replace').splitlines()
    except (KeyError, OSError, TypeError):
        return ''
    for line in reversed(lines):
        try:
            step = json.loads(line)
        except ValueError:
            continue
        if step.get('type') == 'USER_INPUT':
            text = str(step.get('content', ''))
            found = re.search(r'<USER_REQUEST>(.*?)</USER_REQUEST>', text, re.S)
            return (found.group(1) if found else text).strip()
    return ''


def run(fmt: str, payload: dict) -> dict:
    catalog = load_catalog()
    cwd = payload.get('cwd') or (payload.get('workspacePaths') or [None])[0] or os.getcwd()
    cwd = Path(cwd)
    session = re.sub(r'[^A-Za-z0-9_-]', '', str(payload.get('session_id') or payload.get('conversationId') or ''))[:80]
    memory = state_dir() / 'skill-router' / f'{session}.json' if session else None
    if payload.get('hook_event_name') == 'SessionStart':  # compacted or cleared: the files are gone from context
        if memory:
            memory.unlink(missing_ok=True)
        return {}
    if fmt == 'opencode':
        # The OpenCode hook rebuilds its system text on every request: the same prompts must give the same text.
        seen, seen_tools, categories, fits = set(), set(), [], []
        prompts = [str(p) for p in (payload.get('prompts') or [str(payload.get('prompt') or '')])]
        for prompt in prompts:
            these = ranked(catalog, prompt, cwd)
            fits += [c for c in these if c not in fits]
            categories += [c for c in match(catalog, prompt, cwd, these) if c not in categories]
        text = note(catalog, categories, seen, fits)
        if text:
            freshen(catalog, categories)
        tools_text = forged_tools_note(' '.join(prompts)[:8000], seen_tools)
        combined = '\n\n'.join(part for part in (text, tools_text) if part)
        return {'context': combined} if combined else {}
    prompt = _antigravity_prompt(payload) if fmt == 'antigravity' else str(payload.get('prompt') or '')
    state_data = _read_json(memory) if memory else {}
    seen = set(state_data.get('seen', []))
    seen_tools = set(state_data.get('seen_tools', []))
    fits = ranked(catalog, prompt[:8000], cwd)
    categories = match(catalog, prompt[:8000], cwd, fits)
    text = note(catalog, categories, seen, fits)
    tools_text = forged_tools_note(prompt[:8000], seen_tools)
    if categories:
        freshen(catalog, categories)
    combined = '\n\n'.join(part for part in (text, tools_text) if part)
    if not combined:
        return {}
    if memory:
        _write_json(memory, {'seen': sorted(seen), 'seen_tools': sorted(seen_tools)})
    if fmt == 'antigravity':
        return {'injectSteps': [{'systemMessage': {'systemMessage': combined}}]}
    return {'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': combined}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--format', choices=('claude', 'codex', 'antigravity', 'opencode'))
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--route')
    parser.add_argument('--refresh', nargs='+')
    parser.add_argument('--apply', nargs='+')
    args = parser.parse_args(argv)
    if args.format:
        try:
            raw = sys.stdin.read(1_000_000)
            out = run(args.format, json.loads(raw) if raw.strip() else {})
        except Exception:  # a hook must never break or delay a session
            out = {}
        if out or args.format in ('antigravity', 'opencode'):
            print(json.dumps(out))
        return 0
    catalog = load_catalog()
    if args.check:
        problems = check(catalog)
        print('\n'.join(problems) or f"ok: {len(catalog['categories'])} categories")
        return 1 if problems else 0
    if args.route is not None:
        fits = ranked(catalog, args.route, Path.cwd())
        skills_out = note(catalog, match(catalog, args.route, Path.cwd(), fits), set(), fits)
        tools_out = forged_tools_note(args.route, set())
        print('\n\n'.join(part for part in (skills_out, tools_out) if part) or 'no category')
        return 0
    asked = (args.refresh or []) + (args.apply or [])
    unknown = set(asked) - {s['id'] for s in catalog.get('sources', [])}
    if unknown:
        print('no such source: ' + ', '.join(sorted(unknown)))
        return 1
    for source in catalog.get('sources', []):
        if source['id'] in asked:
            print(source['id'], refresh(source, approve=source['id'] in (args.apply or [])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
