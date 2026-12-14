#!/usr/bin/env python3
"""Closed-loop correction, friction, and tool-failure feedback store with Trust Pyramid routing.

Usage:
  fleet feedback record --kind KIND --area AREA --summary TEXT [--evidence TEXT] [--tool-name NAME] [--source SRC] [--json]
  fleet feedback summary [--days 30] [--json]
  fleet feedback list [--status STATUS] [--kind KIND] [--limit 50] [--json]
  fleet feedback resolve ID [--status resolved|retired|open|routed] [--json]
  fleet feedback mine-sessions [--paths PATH...] [--limit 20] [--json]
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

try:
    import fcntl
except ImportError:
    fcntl = None

PLUGIN = Path(__file__).resolve().parent.parent
if str(PLUGIN) not in sys.path:
    sys.path.insert(0, str(PLUGIN))
if str(PLUGIN / 'scripts') not in sys.path:
    sys.path.insert(0, str(PLUGIN / 'scripts'))

from harness_runtime.core import state_dir, vault_root  # noqa: E402

KINDS = ('correction', 'friction', 'tool_failure', 'missed_skill', 'regression')
SOURCES = ('agent', 'hook', 'user', 'doctor')
STATUSES = ('open', 'routed', 'resolved', 'retired')
PYRAMID_TARGETS = ('architecture', 'static', 'verification', 'forge-tool', 'hook', 'skill')

MAX_SUMMARY = 240
MAX_EVIDENCE = 1000
MAX_SCAN_FILES = 60
MAX_SCAN_BYTES = 512 * 1024

HOME_PATH_RE = re.compile(r'/(?:home|Users)/[A-Za-z0-9_.-]+')
WORKAROUND_PIPE_RE = re.compile(r'\|\s*(head|tail|grep|rg|awk|sed)\b')
PYTHON_INLINE_RE = re.compile(r'\bpython3?\s+-c\b')
PUSHBACK_RE = re.compile(
    r"\b(?:no,?\s+(?:don't|do not|stop|actually|that's wrong|not like that)"
    r"|stop doing|i told you|you forgot|why did you|you didn't|wrong file"
    r"|don't do that|never do that)\b",
    re.I,
)


def _scrub_home(text: str) -> str:
    home = str(Path.home())
    out = text.replace(home, '~') if home else text
    return HOME_PATH_RE.sub('~', out)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso_utc(dt: datetime | None = None) -> str:
    return (dt or _utc_now()).strftime('%Y-%m-%dT%H:%M:%SZ')


def _parse_iso(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        norm = ts[:-1] + '+00:00' if ts.endswith('Z') else ts
        dt = datetime.fromisoformat(norm)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _resolve_feedback_path(feedback_path: Path | str | None = None, state_root: Path | str | None = None) -> Path:
    if feedback_path is not None:
        return Path(feedback_path).expanduser()
    env_path = os.environ.get('HARNESS_FEEDBACK')
    if env_path:
        return Path(env_path).expanduser()
    if state_root is not None:
        return Path(state_root).expanduser() / 'feedback' / 'feedback.jsonl'
    return state_dir() / 'feedback' / 'feedback.jsonl'


def _resolve_state_root(feedback_path: Path | str | None = None, state_root: Path | str | None = None) -> Path:
    if state_root is not None:
        return Path(state_root).expanduser()
    if feedback_path is not None:
        fb = Path(feedback_path).expanduser()
        return fb.parent.parent if fb.parent.name == 'feedback' else fb.parent
    return state_dir()


@contextmanager
def _locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + '.lock')
    with lock_path.open('a+', encoding='utf-8') as handle:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_UN)


def _read_records(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        raw = line.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if isinstance(obj, dict):
            records.append(obj)
    return records


def _write_records(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + '.part')
    body = ''.join(json.dumps(rec, ensure_ascii=False) + '\n' for rec in records)
    part.write_text(body, encoding='utf-8')
    part.replace(path)


def _signature(kind: str, area: str, tool_name: str, summary: str) -> str:
    norm = ' '.join(summary.lower().split())
    payload = f'{kind}|{area}|{tool_name}|{norm}'.encode('utf-8')
    return hashlib.sha1(payload).hexdigest()[:12]


def _default_pyramid_target(kind: str, tool_name: str) -> str:
    if kind == 'tool_failure' and tool_name:
        return 'forge-tool'
    if kind == 'missed_skill':
        return 'skill'
    if kind == 'regression':
        return 'verification'
    if kind == 'friction':
        return 'static'
    return 'verification'


def _route_forge(tool_name: str, summary: str, state_root: Path | None) -> bool:
    try:
        from harness_runtime import forge
    except ImportError:
        return False
    try:
        tools = forge.list_tools(include_drafts=True, state_root=state_root)
        names = {t.get('name') for t in tools if isinstance(t, dict)}
        if tool_name not in names:
            return False
        forge.add_feedback(
            tool_name,
            {'kind': 'negative', 'note': summary, 'args': [], 'expect_exit': 0},
            state_root=state_root,
        )
        return True
    except Exception:
        return False


def _route_lesson(area: str, summary: str, resolved_state: Path) -> None:
    import lessons
    lessons_path = None if os.environ.get('HARNESS_LESSONS') else (resolved_state / 'top-lessons.md')
    text = f'[{area}] {summary}'[:lessons.LONGEST].rstrip()
    lessons.record_lesson(text, lessons_path=lessons_path)


def _route_proposal(rec: dict[str, Any], resolved_state: Path, today: str) -> None:
    proposals_env = os.environ.get('HARNESS_PROPOSALS')
    proposals_path = Path(proposals_env).expanduser() if proposals_env else (resolved_state / 'proposals.md')
    proposals_path.parent.mkdir(parents=True, exist_ok=True)
    block = (
        f"\n## Trust Pyramid escalation for repeated feedback ({today})\n\n"
        f"- signature: `{rec['signature']}` (seen {rec['count']} times)\n"
        f"- kind / area: {rec['kind']} / {rec['area']}\n"
        f"- pyramid_target: {rec['pyramid_target']} "
        "(prefer architecture > static > verification > forge-tool > hook > skill)\n"
        f"- summary: \"{rec['summary']}\"\n"
        "- planted-violation proof: confirm the new check fails on a real past violation before trusting it\n"
    )
    with proposals_path.open('a', encoding='utf-8') as out:
        out.write(block)

    vault = vault_root()
    if (vault / 'Home.md').is_file():
        inbox = vault / 'inbox.md'
        inbox_line = (
            f"- {today}, feedback [{rec['signature']}] ({rec['count']}x, {rec['area']} -> "
            f"{rec['pyramid_target']}): {rec['summary']} (see {proposals_path.name})\n"
        )
        with inbox.open('a', encoding='utf-8') as out:
            out.write(inbox_line)


def record_feedback(
    kind: str,
    area: str,
    summary: str,
    *,
    evidence: str = '',
    tool_name: str = '',
    source: str = 'agent',
    feedback_path: Path | str | None = None,
    state_root: Path | str | None = None,
) -> dict[str, Any]:
    if kind not in KINDS:
        raise ValueError(f'invalid kind {kind!r}; expected one of {", ".join(KINDS)}')
    if source not in SOURCES:
        raise ValueError(f'invalid source {source!r}; expected one of {", ".join(SOURCES)}')
    clean_area = ' '.join(str(area or '').split())[:80]
    if not clean_area:
        raise ValueError('area must be non-empty')
    clean_summary = ' '.join(_scrub_home(str(summary or '')).split())[:MAX_SUMMARY].strip()
    if not clean_summary:
        raise ValueError('summary must be non-empty')
    clean_evidence = _scrub_home(str(evidence or '')).strip()[:MAX_EVIDENCE]
    clean_tool = str(tool_name or '').strip()[:80]

    fb_path = _resolve_feedback_path(feedback_path, state_root)
    resolved_state = _resolve_state_root(fb_path, state_root)
    forge_state = Path(state_root).expanduser() if state_root is not None else None
    now_dt = _utc_now()
    now_iso = _iso_utc(now_dt)
    today = now_dt.strftime('%Y-%m-%d')
    sig = _signature(kind, clean_area, clean_tool, clean_summary)

    with _locked(fb_path):
        records = _read_records(fb_path)
        existing = next(
            (r for r in records if r.get('signature') == sig and r.get('status') in ('open', 'routed')),
            None,
        )
        if existing is not None:
            existing['count'] = int(existing.get('count') or 1) + 1
            existing['last_seen'] = now_iso
            if clean_evidence:
                existing['evidence'] = clean_evidence
            if clean_tool and not existing.get('tool_name'):
                existing['tool_name'] = clean_tool
            rec = existing
        else:
            used_ids = {r.get('id') for r in records}
            rec_id = f'fb_{sig}'
            if rec_id in used_ids:
                suffix = hashlib.sha1(f'{sig}|{now_iso}|{len(records)}'.encode('utf-8')).hexdigest()[:12]
                rec_id = f'fb_{suffix}'
            rec = {
                'id': rec_id,
                'ts': now_iso,
                'last_seen': now_iso,
                'kind': kind,
                'source': source,
                'area': clean_area,
                'summary': clean_summary,
                'evidence': clean_evidence,
                'tool_name': clean_tool,
                'signature': sig,
                'count': 1,
                'pyramid_target': _default_pyramid_target(kind, clean_tool),
                'status': 'open',
                'routed_to': 'none',
            }
            records.append(rec)

        # Rule A: forged tool regression appends negative case on first routing
        if kind == 'tool_failure' and clean_tool and rec.get('routed_to') == 'none':
            if _route_forge(clean_tool, clean_summary, forge_state):
                rec['routed_to'] = 'forge_feedback'
                rec['pyramid_target'] = 'forge-tool'
                rec['status'] = 'routed'

        # Rule B: count >= 2 -> lessons.py (which writes auto-repeated note at 2x lesson count)
        if int(rec['count']) >= 2:
            _route_lesson(clean_area, clean_summary, resolved_state)
            if rec.get('routed_to') != 'proposal':
                rec['routed_to'] = 'lesson'
            rec['status'] = 'routed'

        # Rule C: count >= 3 -> Trust Pyramid escalation proposal + vault inbox
        if int(rec['count']) >= 3 and rec.get('routed_to') != 'proposal':
            _route_proposal(rec, resolved_state, today)
            rec['routed_to'] = 'proposal'
            rec['status'] = 'routed'

        _write_records(fb_path, records)
        return dict(rec)


def list_feedback(
    *,
    status: str | None = None,
    kind: str | None = None,
    feedback_path: Path | str | None = None,
    state_root: Path | str | None = None,
) -> list[dict[str, Any]]:
    if status is not None and status not in STATUSES:
        raise ValueError(f'invalid status {status!r}; expected one of {", ".join(STATUSES)}')
    if kind is not None and kind not in KINDS:
        raise ValueError(f'invalid kind {kind!r}; expected one of {", ".join(KINDS)}')
    fb_path = _resolve_feedback_path(feedback_path, state_root)
    records = _read_records(fb_path)
    out = [
        r for r in records
        if (status is None or r.get('status') == status)
        and (kind is None or r.get('kind') == kind)
    ]
    out.sort(key=lambda r: (int(r.get('count') or 1), str(r.get('last_seen') or r.get('ts') or '')), reverse=True)
    return out


def feedback_summary(
    *,
    days: int = 30,
    feedback_path: Path | str | None = None,
    state_root: Path | str | None = None,
) -> dict[str, Any]:
    fb_path = _resolve_feedback_path(feedback_path, state_root)
    records = _read_records(fb_path)
    cutoff = _utc_now() - timedelta(days=days) if days and days > 0 else None

    filtered: list[dict[str, Any]] = []
    for rec in records:
        if cutoff is not None:
            dt = _parse_iso(str(rec.get('last_seen') or rec.get('ts') or ''))
            if dt is not None and dt < cutoff:
                continue
        filtered.append(rec)

    by_kind: dict[str, int] = {}
    by_area: dict[str, int] = {}
    open_n = routed_n = resolved_n = 0
    for rec in filtered:
        st = rec.get('status')
        if st == 'open':
            open_n += 1
        elif st == 'routed':
            routed_n += 1
        elif st == 'resolved':
            resolved_n += 1
        k = str(rec.get('kind') or 'unknown')
        a = str(rec.get('area') or 'unknown')
        by_kind[k] = by_kind.get(k, 0) + 1
        by_area[a] = by_area.get(a, 0) + 1

    repeats = sorted(
        filtered,
        key=lambda r: (int(r.get('count') or 1), str(r.get('last_seen') or '')),
        reverse=True,
    )[:10]
    top_repeats = [
        {
            'id': r.get('id'),
            'signature': r.get('signature'),
            'kind': r.get('kind'),
            'area': r.get('area'),
            'summary': r.get('summary'),
            'count': int(r.get('count') or 1),
            'status': r.get('status'),
            'routed_to': r.get('routed_to'),
            'pyramid_target': r.get('pyramid_target'),
        }
        for r in repeats
    ]
    return {
        'total': len(filtered),
        'open': open_n,
        'routed': routed_n,
        'resolved': resolved_n,
        'by_kind': by_kind,
        'by_area': by_area,
        'top_repeats': top_repeats,
    }


def resolve_feedback(
    feedback_id: str,
    *,
    status: str = 'resolved',
    feedback_path: Path | str | None = None,
    state_root: Path | str | None = None,
) -> dict[str, Any]:
    if status not in STATUSES:
        raise ValueError(f'invalid status {status!r}; expected one of {", ".join(STATUSES)}')
    fb_path = _resolve_feedback_path(feedback_path, state_root)
    with _locked(fb_path):
        records = _read_records(fb_path)
        target = next(
            (r for r in records if r.get('id') == feedback_id or r.get('signature') == feedback_id),
            None,
        )
        if target is None:
            raise KeyError(f'feedback not found: {feedback_id}')
        target['status'] = status
        target['last_seen'] = _iso_utc()
        _write_records(fb_path, records)
        return dict(target)


def _discover_transcripts() -> list[Path]:
    home = Path.home()
    roots = (
        home / '.claude' / 'projects',
        home / '.codex' / 'sessions',
        home / '.local' / 'share' / 'opencode' / 'storage',
        home / '.gemini' / 'antigravity' / 'brain',
    )
    found: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for p in root.rglob('*.jsonl'):
            if p.is_file() and not p.is_symlink():
                found.append(p)
    found.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0.0, reverse=True)
    return found[:MAX_SCAN_FILES]


def _iter_scan_files(paths) -> list[Path]:
    if paths is None:
        return _discover_transcripts()
    out: list[Path] = []
    for raw in paths:
        p = Path(raw).expanduser()
        if p.is_file() and not p.is_symlink():
            out.append(p)
        elif p.is_dir() and not p.is_symlink():
            for child in sorted(p.rglob('*.jsonl')):
                if child.is_file() and not child.is_symlink():
                    out.append(child)
    return out[:MAX_SCAN_FILES]


def _extract_commands_and_user_texts(obj: dict[str, Any]) -> tuple[list[str], list[str]]:
    commands: list[str] = []
    user_texts: list[str] = []

    etype = str(obj.get('type') or '').lower()
    part = obj.get('part') if isinstance(obj.get('part'), dict) else {}

    # OpenCode / Antigravity tool_use shape
    if etype == 'tool_use':
        state = part.get('state') if isinstance(part.get('state'), dict) else {}
        inp = state.get('input') if isinstance(state.get('input'), dict) else {}
        for key in ('command', 'cmd', 'code'):
            if isinstance(inp.get(key), str):
                commands.append(inp[key])

    # Direct command / tool input shapes
    for key in ('command', 'cmd'):
        if isinstance(obj.get(key), str):
            commands.append(obj[key])
    if isinstance(obj.get('input'), dict):
        for key in ('command', 'cmd', 'code'):
            if isinstance(obj['input'].get(key), str):
                commands.append(obj['input'][key])

    # Antigravity USER_INPUT
    if etype == 'user_input' and isinstance(obj.get('content'), str):
        text = obj['content']
        m = re.search(r'<USER_REQUEST>(.*?)</USER_REQUEST>', text, re.S)
        user_texts.append((m.group(1) if m else text).strip())

    # Claude / Codex / OpenCode message shapes
    role = str(obj.get('role') or '').lower()
    msg = obj.get('message') if isinstance(obj.get('message'), dict) else None
    if msg:
        role = str(msg.get('role') or role).lower()
        content = msg.get('content')
    else:
        content = obj.get('content') if role == 'user' or etype == 'user' else None

    if isinstance(content, str) and (role == 'user' or etype == 'user'):
        user_texts.append(content)
    elif isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = str(block.get('type') or '').lower()
            if btype == 'tool_use' and isinstance(block.get('input'), dict):
                for key in ('command', 'cmd', 'code'):
                    if isinstance(block['input'].get(key), str):
                        commands.append(block['input'][key])
            elif (role == 'user' or etype == 'user') and isinstance(block.get('text'), str):
                user_texts.append(block['text'])

    return commands, user_texts


def mine_sessions(*, paths=None, limit: int = 20) -> list[dict[str, Any]]:
    """Read-only scanner over local session transcripts for CLI workarounds and user pushback."""
    files = _iter_scan_files(paths)
    findings: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    for file in files:
        if len(findings) >= limit:
            break
        try:
            with file.open('rb') as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                handle.seek(max(0, size - MAX_SCAN_BYTES))
                raw_text = handle.read().decode('utf-8', 'replace')
        except OSError:
            continue

        file_label = _scrub_home(str(file))
        for line in raw_text.splitlines():
            if len(findings) >= limit:
                break
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue

            commands, user_texts = _extract_commands_and_user_texts(obj)
            for cmd in commands:
                if len(findings) >= limit:
                    break
                one_line = ' '.join(_scrub_home(cmd).split())
                pipe_match = WORKAROUND_PIPE_RE.search(one_line)
                py_match = PYTHON_INLINE_RE.search(one_line)
                if pipe_match or py_match:
                    pattern = f'pipe_{pipe_match.group(1)}' if pipe_match else 'python_inline'
                    summary = f'CLI workaround ({pattern}): {one_line[:180]}'[:MAX_SUMMARY]
                    key = ('friction', summary.lower())
                    if key not in seen_keys:
                        seen_keys.add(key)
                        findings.append({
                            'kind': 'friction',
                            'area': 'cli-ergonomics',
                            'summary': summary,
                            'evidence': one_line[:MAX_EVIDENCE],
                            'source': 'session-miner',
                            'file': file_label,
                            'pattern': pattern,
                        })

            for utext in user_texts:
                if len(findings) >= limit:
                    break
                clean_u = re.sub(r'<(?:SYSTEM_MESSAGE|user_rules)>.*?</(?:SYSTEM_MESSAGE|user_rules)>', ' ', utext, flags=re.S)
                for uline in clean_u.splitlines():
                    u_one = ' '.join(_scrub_home(uline).split())
                    if not u_one or len(u_one) < 8:
                        continue
                    if PUSHBACK_RE.search(u_one):
                        summary = f'User pushback: {u_one[:210]}'[:MAX_SUMMARY]
                        key = ('correction', summary.lower())
                        if key not in seen_keys:
                            seen_keys.add(key)
                            findings.append({
                                'kind': 'correction',
                                'area': 'workflow',
                                'summary': summary,
                                'evidence': u_one[:MAX_EVIDENCE],
                                'source': 'session-miner',
                                'file': file_label,
                                'pattern': 'user_pushback',
                            })
                        break

    return findings[:limit]


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--state', type=Path, default=None, help='Override state directory')
    common.add_argument('--json', action='store_true', help='Emit JSON output')

    sub_common = argparse.ArgumentParser(add_help=False)
    sub_common.add_argument('--state', type=Path, default=argparse.SUPPRESS, help='Override state directory')
    sub_common.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='Emit JSON output')

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], parents=[common])
    sub = parser.add_subparsers(dest='cmd', required=True)

    rec_p = sub.add_parser('record', parents=[sub_common], help='Record feedback and auto-route')
    rec_p.add_argument('--kind', required=True, choices=KINDS)
    rec_p.add_argument('--area', required=True)
    rec_p.add_argument('--summary', required=True)
    rec_p.add_argument('--evidence', default='')
    rec_p.add_argument('--tool-name', default='')
    rec_p.add_argument('--source', default='agent', choices=SOURCES)

    sum_p = sub.add_parser('summary', parents=[sub_common], help='Summarize feedback trends')
    sum_p.add_argument('--days', type=int, default=30)

    list_p = sub.add_parser('list', parents=[sub_common], help='List feedback entries')
    list_p.add_argument('--status', choices=STATUSES)
    list_p.add_argument('--kind', choices=KINDS)
    list_p.add_argument('--limit', type=int, default=50)

    res_p = sub.add_parser('resolve', parents=[sub_common], help='Update status of a feedback record')
    res_p.add_argument('feedback_id')
    res_p.add_argument('--status', default='resolved', choices=STATUSES)

    mine_p = sub.add_parser('mine-sessions', parents=[sub_common], help='Scan transcripts read-only for friction/corrections')
    mine_p.add_argument('--paths', nargs='*')
    mine_p.add_argument('--limit', type=int, default=20)

    args = parser.parse_args(argv)
    state_root = args.state.expanduser().resolve() if args.state else None

    try:
        if args.cmd == 'record':
            out = record_feedback(
                args.kind,
                args.area,
                args.summary,
                evidence=args.evidence,
                tool_name=args.tool_name,
                source=args.source,
                state_root=state_root,
            )
            if args.json:
                print(json.dumps(out, indent=2))
            else:
                print(f"{out['id']} [{out['count']}x, {out['status']}, routed={out['routed_to']}] {out['summary']}")
            return 0
        if args.cmd == 'summary':
            out = feedback_summary(days=args.days, state_root=state_root)
            if args.json:
                print(json.dumps(out, indent=2))
            else:
                print(f"feedback: total={out['total']} open={out['open']} routed={out['routed']} resolved={out['resolved']}")
                for r in out['top_repeats'][:5]:
                    print(f"  - [{r['count']}x {r['status']}] {r['id']} ({r['area']}): {r['summary']}")
            return 0
        if args.cmd == 'list':
            items = list_feedback(status=args.status, kind=args.kind, state_root=state_root)[:args.limit]
            if args.json:
                print(json.dumps(items, indent=2))
            else:
                for r in items:
                    print(f"{r['id']} [{r['count']}x {r['status']}->{r['routed_to']}] ({r['kind']}/{r['area']}) {r['summary']}")
                if not items:
                    print('No feedback records.')
            return 0
        if args.cmd == 'resolve':
            out = resolve_feedback(args.feedback_id, status=args.status, state_root=state_root)
            if args.json:
                print(json.dumps(out, indent=2))
            else:
                print(f"{out['id']} -> {out['status']}")
            return 0
        if args.cmd == 'mine-sessions':
            items = mine_sessions(paths=args.paths, limit=args.limit)
            if args.json:
                print(json.dumps(items, indent=2))
            else:
                for item in items:
                    print(f"[{item['kind']}/{item['pattern']}] {item['summary']}")
                if not items:
                    print('No candidate findings.')
            return 0
    except (ValueError, KeyError, OSError) as exc:
        print(f'ERROR: {exc} | FIX: check arguments or feedback store path', file=sys.stderr)
        return 1
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
