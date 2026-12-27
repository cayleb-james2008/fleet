#!/usr/bin/env python3
"""SessionStart hook: inject standing decisions, top lessons, recent harness updates, and project recall."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves this folder off the path
from decisions_vault import (  # noqa: E402,F401
    GLOBAL_SHARE, INJECT_BUDGET, LESSONS_SHARE, LESSON_TAG_RE, PANE_NOTE, REPEAT_RE,
    _above_log, _find_repo_root, _fit, _frontmatter, _git_common_dir, _matching_notes,
    _now_section, _repo_spine_note, _short, _vault_lessons, _vault_root,
    build_vault_context as _build_vault_context, dedup_bullets,
)

SOURCES = (
    (
        'HARNESS_DECISIONS',
        'decisions.md',
        'STANDING DECISIONS. Check these before asking the owner a question or calling anything a blocker.',
    ),
    (
        'HARNESS_LESSONS',
        'top-lessons.md',
        'TOP LESSONS from earlier sessions, repeats first. Check each against what you see, and put the ones that apply into every worker brief.',
    ),
)

SHIPPED_RE = re.compile(r'^- (\d{4}-\d\d-\d\dT\d{2}:\d{2}Z)\s+SHIPPED:\s+(.+)$')
DEFAULT_HINDSIGHT_TIMEOUT = 3.5


def _default_state_root() -> Path:
    if os.environ.get('HARNESS_HOME'):
        return Path(os.environ['HARNESS_HOME']).expanduser()
    xdg = os.environ.get('XDG_DATA_HOME')
    if xdg:
        return Path(xdg) / 'unified-agent-harness'
    return Path.home() / '.local' / 'share' / 'unified-agent-harness'


def _read_stdin_payload() -> dict:
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return {}
        raw = sys.stdin.read(65_536)
        if not raw or not raw.strip():
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _extract_cwd(payload: dict) -> Path | None:
    raw = payload.get('cwd')
    if not isinstance(raw, str) or not raw.strip():
        wps = payload.get('workspacePaths')
        if isinstance(wps, list) and wps and isinstance(wps[0], str):
            raw = wps[0]
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return Path(raw).expanduser().resolve()
    except OSError:
        return None


def _promote_notice(lessons_text: str) -> str | None:
    ready: list[tuple[int, str]] = []
    rank = 0
    for line in lessons_text.splitlines():
        m = REPEAT_RE.fullmatch(line.strip())
        if not m:
            continue
        rank += 1
        if int(m.group(1)) >= 3:
            ready.append((rank, m.group(2)))
    if not ready:
        return None
    ranks = ', '.join(str(r) for r, _ in ready[:4])
    return (
        f'PROMOTE READY: lesson #{ranks} repeated 3x+. '
        f'Enforce in code via `fleet lessons promote {ready[0][0]} "file: exact check"`.'
    )


def _recent_evolve_notice(state_root: Path) -> str | None:
    log_path = state_root / 'evolve' / 'log.md'
    if not log_path.is_file():
        return None
    try:
        lines = log_path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    for line in reversed(lines[-50:]):
        m = SHIPPED_RE.fullmatch(line.strip())
        if not m:
            continue
        try:
            ts = datetime.strptime(m.group(1), '%Y-%m-%dT%H:%MZ').replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if ts >= cutoff:
            return f'RECENT HARNESS UPDATE ({m.group(1)}): {m.group(2)[:220]}'
        break
    return None


def _hindsight_timeout() -> float:
    raw = os.environ.get('HARNESS_HINDSIGHT_TIMEOUT')
    try:
        val = float(raw) if raw else DEFAULT_HINDSIGHT_TIMEOUT
    except ValueError:
        val = DEFAULT_HINDSIGHT_TIMEOUT
    if not math.isfinite(val):
        val = DEFAULT_HINDSIGHT_TIMEOUT
    return max(0.2, min(val, 10.0))


def _recall_project_memory(cwd: Path | None, *, existing_text: str = '') -> str | None:
    if os.environ.get('HARNESS_NO_HINDSIGHT') == '1':
        return None
    if os.environ.get('HARNESS_LESSONS') and os.environ.get('HARNESS_SESSION_RECALL') != '1':
        return None
    if cwd is None or not cwd.is_dir():
        return None
    home = Path.home().resolve()
    if cwd == home or cwd == Path('/') or not cwd.name:
        return None
    try:
        plugin_root = Path(__file__).resolve().parent.parent
        if str(plugin_root) not in sys.path:
            sys.path.insert(0, str(plugin_root))
        from harness_runtime.core import hindsight_client  # noqa: E402

        client = hindsight_client('default', timeout=_hindsight_timeout())
        key = os.environ.get('HINDSIGHT_API_KEY') or None
        res = client.recall(cwd.name, budget='low', max_tokens=512, api_key=key)
    except Exception:
        return None
    items = res.get('results') if isinstance(res, dict) else None
    if not isinstance(items, list) or not items:
        return None
    raw_bullets: list[str] = []
    for item in items[:6]:
        if not isinstance(item, dict):
            continue
        raw = item.get('text') or item.get('content') or item.get('fact') or ''
        if not isinstance(raw, str):
            continue
        cleaned = ' '.join(raw.split())[:180]
        if cleaned:
            raw_bullets.append(cleaned)
    deduped = dedup_bullets(raw_bullets, existing_text)[:3]
    if not deduped:
        return None
    return f'RECALLED MEMORY ({cwd.name}):\n' + '\n'.join(f'- {b}' for b in deduped)


def _game_preset(cwd: Path | None) -> str | None:
    """Load the one matching game preset, including when cwd is a subdirectory."""
    if cwd is None:
        return None
    projects = Path(os.environ.get('FLEET_PROJECTS_ROOT', str(Path.home() / 'Work' / 'projects'))).expanduser().resolve()
    games = {
        'untitled-anime-card-game-v2': 'untitled-anime-card-game.md',
        'anime-card-legends': 'anime-card-legends.md',
    }
    selected = None
    for folder, preset in games.items():
        root = (projects / folder).resolve()
        if cwd == root or cwd.is_relative_to(root):
            selected = (root, preset)
            break
    if selected is None:
        common = _git_common_dir(cwd)
        if common is not None:
            for folder, preset in games.items():
                root = (projects / folder).resolve()
                if (root / '.git').exists() and common == _git_common_dir(root):
                    selected = (root, preset)
                    break
    if selected:
        root, preset = selected
        path = projects / 'open-ro' / 'playbook' / 'presets' / preset
        try:
            text = path.read_text(encoding='utf-8').strip()
            if text:
                return f'GAME PRODUCTION PRESET ({root}; source {path}; overrides conflicting default and historical recalled art and game guidance):\n\n{text}'
        except OSError:
            pass
        # proposed(mahoraga, 2026-12-10): a missing preset is said out loud, never skipped silently
        return f'GAME PRESET MISSING: {path}. Do not generate or add game content until the preset is restored.'
    return None


def build_vault_context(vault: Path, payload: dict, reserve: int = 0) -> str:
    return _build_vault_context(
        vault,
        payload,
        reserve,
        extract_cwd=_extract_cwd,
        promote_notice=_promote_notice,
        recall_fn=_recall_project_memory,
    )


def build_context(payload: dict | None = None, reserve: int = 0) -> str:
    payload = payload or {}
    vault = _vault_root()
    if vault is not None:
        return build_vault_context(vault, payload, reserve)
    parts: list[str] = []
    lessons_text = ''
    for variable, name, head in SOURCES:
        p = os.path.expanduser(os.environ.get(variable) or str(_default_state_root() / name))
        try:
            text = Path(p).read_text(encoding='utf-8').strip()
        except OSError:
            continue
        if text:
            parts.append(head + ' Source: ' + p + '\n\n' + text)
            if name == 'top-lessons.md':
                lessons_text = text

    if lessons_text:
        promo = _promote_notice(lessons_text)
        if promo:
            parts.append(promo)

    state_root = Path(os.path.expanduser(os.environ['HARNESS_LESSONS'])).parent if os.environ.get('HARNESS_LESSONS') else _default_state_root()
    recent = _recent_evolve_notice(state_root)
    if recent:
        parts.append(recent)

    cwd = _extract_cwd(payload)
    spine = _repo_spine_note(cwd)
    if spine:
        parts.append(spine)

    game_preset = _game_preset(cwd)
    if game_preset:
        parts.append(game_preset)

    recalled = _recall_project_memory(cwd, existing_text='\n\n'.join(parts))
    if recalled:
        parts.append(recalled)

    return '\n\n'.join(parts)


def format_output(context: str, fmt: str) -> str:
    if fmt == 'claude':
        if not context:
            return ''
        return json.dumps({'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': context}})
    if fmt == 'antigravity':
        if not context:
            return '{}'
        return json.dumps({'injectSteps': [{'systemMessage': {'systemMessage': context}}]})
    if fmt == 'opencode':
        if not context:
            return '{}'
        return json.dumps({'context': context + '\n\n' + PANE_NOTE})
    raise ValueError(f'Unsupported format: {fmt}')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--format', choices=('claude', 'antigravity', 'opencode'), default='claude', help='Target host hook output schema')
    args = parser.parse_args(argv)
    payload = _read_stdin_payload()
    context = build_context(payload, reserve=len(PANE_NOTE.encode()) + 2 if args.format == 'opencode' else 0)
    out = format_output(context, args.format)
    if out:
        print(out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
