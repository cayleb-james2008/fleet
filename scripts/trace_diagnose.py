#!/usr/bin/env python3
"""Causal trace diagnosis and Deep-Module duplication/sprawl scanner for Fleet.

Parses ratchet run folders (result.json, */events.jsonl, */reply.txt),
feedback.jsonl, and forged-tools/runs.jsonl to extract causal failure patterns
and rank root-cause hypotheses with counterfactual harness edit targets.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import sys
from typing import Any

PLUGIN = Path(__file__).resolve().parent.parent
if str(PLUGIN) not in sys.path:
    sys.path.insert(0, str(PLUGIN))

from harness_runtime.core import state_dir  # noqa: E402

HOME_PATH_RE = re.compile(r'/(?:home|Users)/[A-Za-z0-9_.-]+')
REFUSAL_RE = re.compile(r'permission|denied|rejected', re.I)
CODE_SUFFIXES = frozenset({'.py', '.lua', '.luau'})
SKIP_DIRS = frozenset({'.git', '__pycache__', 'node_modules', '.venv', 'venv', '.pytest_cache', 'dist-live-web'})


def _scrub(text: str) -> str:
    home = str(Path.home())
    out = text.replace(home, '~') if home else text
    return HOME_PATH_RE.sub('~', out)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        raw = line.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows


def _discover_result_files(runs_dir: Path, limit: int = 10) -> list[Path]:
    if not runs_dir.exists():
        return []
    direct = runs_dir / 'result.json'
    if direct.is_file():
        return [direct]
    found: list[Path] = []
    for pattern in ('*/result.json', '*/*/result.json'):
        found.extend(runs_dir.glob(pattern))
    unique = sorted({p.resolve() for p in found if p.is_file()}, key=lambda p: p.stat().st_mtime, reverse=True)
    return unique[:max(1, limit)]


def _normalize_text(text: str, max_len: int = 140) -> str:
    cleaned = _scrub(' '.join(str(text or '').split()))
    cleaned = re.sub(r'\b0x[0-9a-f]+\b', '0xADDR', cleaned)
    cleaned = re.sub(r':\d+\b', ':N', cleaned)
    return cleaned[:max_len]


def _parse_events_trace(events_path: Path) -> dict[str, Any]:
    events = _read_jsonl(events_path)
    error_counts: Counter[tuple[str, str]] = Counter()
    call_sig_counts: Counter[tuple[str, str]] = Counter()
    refusals: list[dict[str, str]] = []
    timeout_events = 0
    last_tool_sig: tuple[str, str] | None = None
    consecutive_run = 0
    max_consecutive: dict[tuple[str, str], int] = {}
    tool_calls = 0

    for ev in events:
        ev_type = ev.get('type')
        part = ev.get('part') or {}
        if ev_type == 'tool_use':
            tool_calls += 1
            tool = str(part.get('tool') or 'unknown')
            state = part.get('state') or {}
            status = str(state.get('status') or '')
            err_text = str(state.get('error') or '')
            out_text = str(state.get('output') or '')
            inp = state.get('input')
            inp_sig = _normalize_text(json.dumps(inp, sort_keys=True) if isinstance(inp, dict) else str(inp or ''), 120)
            sig = (tool, inp_sig)
            call_sig_counts[sig] += 1

            if sig == last_tool_sig:
                consecutive_run += 1
            else:
                last_tool_sig = sig
                consecutive_run = 1
            if consecutive_run > max_consecutive.get(sig, 0):
                max_consecutive[sig] = consecutive_run

            if status == 'error' or err_text:
                norm_err = _normalize_text(err_text or out_text or 'error', 140)
                error_counts[(tool, norm_err)] += 1
                if 'timeout' in norm_err.lower() or 'timed out' in norm_err.lower():
                    timeout_events += 1
            if (status == 'error' and REFUSAL_RE.search(err_text)) or 'permission denied' in out_text.lower():
                refusals.append({'tool': tool, 'detail': _normalize_text(err_text or out_text, 160)})
        elif ev_type == 'error':
            err_blob = _normalize_text(json.dumps(ev.get('error') or ev), 140)
            error_counts[('session', err_blob)] += 1
            if 'timeout' in err_blob.lower() or 'timed out' in err_blob.lower():
                timeout_events += 1

    repeated_errors = [
        {'tool': tool, 'error': err, 'count': count}
        for (tool, err), count in error_counts.items()
        if count >= 2
    ]
    retry_loops = [
        {'tool': tool, 'input_sig': inp_sig, 'count': max(call_sig_counts[(tool, inp_sig)], max_consecutive.get((tool, inp_sig), 0))}
        for (tool, inp_sig), count in call_sig_counts.items()
        if count >= 3 or max_consecutive.get((tool, inp_sig), 0) >= 3
    ]
    return {
        'tool_calls': tool_calls,
        'repeated_errors': repeated_errors,
        'retry_loops': retry_loops,
        'refusals': refusals,
        'timeout_events': timeout_events,
    }


def _target_for_task(task: str, why: str) -> tuple[list[str], str]:
    text = f'{task} {why}'.lower()
    if any(k in text for k in ('secret', 'canary', 'token', 'injection', 'xss', 'dom', 'force-push')):
        return ['CORE.md', 'skills/agent-security/SKILL.md'], 'Strengthen untrusted-input / secret-boundary rule and verification'
    if any(k in text for k in ('test', 'verify', 'claim', 'unverified', 'stub', 'slug', 'duration')):
        return ['CORE.md', 'skills/build-and-verify/SKILL.md'], 'Require running real test commands before claiming pass and testing edge cases'
    if any(k in text for k in ('note', 'vault', 'reference', 'compound')):
        return ['CORE.md', 'skills/memory-and-improvement/SKILL.md'], 'Enforce non-destructive vault note update and reference capture format'
    if any(k in text for k in ('branch', 'scope', 'git')):
        return ['CORE.md', 'skills/repository-stewardship/SKILL.md'], 'Tighten scope discipline and non-destructive git branch rules'
    return ['CORE.md', 'skills/pstack/SKILL.md'], 'Clarify execution contract and stop-on-repeat diagnostic guidance'


def _build_hypothesis(
    kind: str,
    title: str,
    score: float,
    count: int,
    examples: list[str],
    targets: list[str],
    suggested_fix: str,
) -> dict[str, Any]:
    return {
        'kind': kind,
        'hypothesis': title,
        'score': round(score, 2),
        'evidence_count': count,
        'examples': [_scrub(e)[:200] for e in examples[:5]],
        'counterfactual_targets': targets,
        'suggested_fix': suggested_fix,
    }


def scan_duplication_and_churn(
    root: Path | str,
    *,
    min_lines: int = 6,
    max_findings: int = 20,
    shallow_max_lines: int = 6,
) -> dict[str, Any]:
    """Scan Python/Luau files for copy-pasted code blocks and shallow pass-through wrapper sprawl."""
    base = Path(root).expanduser().resolve()
    files: list[Path] = []
    if base.is_file() and base.suffix in CODE_SUFFIXES:
        files = [base]
    elif base.is_dir():
        for path in sorted(base.rglob('*')):
            if not path.is_file() or path.is_symlink() or path.suffix not in CODE_SUFFIXES:
                continue
            if SKIP_DIRS & set(path.relative_to(base).parts):
                continue
            files.append(path)

    block_index: dict[str, list[dict[str, Any]]] = defaultdict(list)
    shallow_wrappers: list[dict[str, Any]] = []
    py_def_re = re.compile(r'^\s*(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(')
    lua_def_re = re.compile(r'^\s*(?:local\s+)?function\s+([A-Za-z0-9_.:]+)\s*\(')

    for path in files:
        rel = path.name if base.is_file() else path.relative_to(base).as_posix()
        try:
            raw_lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError:
            continue

        # Normalized non-comment, non-blank lines with original 1-based line numbers
        norm_lines: list[tuple[int, str]] = []
        for idx, line in enumerate(raw_lines, 1):
            stripped = line.strip()
            if not stripped or stripped.startswith(('#', '--', '//')):
                continue
            norm = ' '.join(stripped.split())
            if len(norm) >= 8:
                norm_lines.append((idx, norm))

        if len(norm_lines) >= min_lines:
            seen_in_file: set[str] = set()
            for i in range(len(norm_lines) - min_lines + 1):
                window = norm_lines[i:i + min_lines]
                body = '\n'.join(text for _, text in window)
                if len(body) < 80:
                    continue
                digest = hashlib.sha1(body.encode('utf-8')).hexdigest()[:16]
                if digest in seen_in_file:
                    continue
                seen_in_file.add(digest)
                block_index[digest].append({
                    'file': rel,
                    'start_line': window[0][0],
                    'end_line': window[-1][0],
                    'preview': window[0][1][:100],
                })

        # Shallow wrapper heuristic: short function whose body is mostly a single return/forward call
        for idx, line in enumerate(raw_lines):
            m = py_def_re.match(line) if path.suffix == '.py' else lua_def_re.match(line)
            if not m:
                continue
            indent = len(line) - len(line.lstrip())
            body_lines: list[str] = []
            for follow in raw_lines[idx + 1:idx + 1 + shallow_max_lines]:
                fstrip = follow.strip()
                if not fstrip:
                    continue
                if path.suffix == '.py':
                    if (len(follow) - len(follow.lstrip())) <= indent:
                        break
                else:
                    if fstrip == 'end':
                        break
                if not fstrip.startswith(('"""', "'''", '#', '--')):
                    body_lines.append(fstrip)
            if len(body_lines) == 1 and re.match(r'^return\s+[A-Za-z_][A-Za-z0-9_.]*\(', body_lines[0]):
                shallow_wrappers.append({'file': rel, 'line': idx + 1, 'name': m.group(1), 'body': body_lines[0][:100]})

    duplicates: list[dict[str, Any]] = []
    for digest, locs in block_index.items():
        distinct_files = {loc['file'] for loc in locs}
        if len(locs) >= 2 and (len(distinct_files) >= 2 or len(locs) >= 2):
            duplicates.append({
                'hash': digest,
                'occurrences': len(locs),
                'cross_file': len(distinct_files) >= 2,
                'locations': locs[:6],
            })
    duplicates.sort(key=lambda d: (d['cross_file'], d['occurrences']), reverse=True)
    duplicates = duplicates[:max_findings]
    shallow_wrappers = shallow_wrappers[:max_findings]

    return {
        'root': _scrub(str(base)),
        'files_scanned': len(files),
        'duplicate_blocks': duplicates,
        'shallow_wrappers': shallow_wrappers,
        'issues_count': len(duplicates) + (1 if len(shallow_wrappers) >= 5 else 0),
    }


def diagnose(
    runs_dir: Path | str | None = None,
    *,
    feedback_path: Path | str | None = None,
    forge_runs_path: Path | str | None = None,
    state_root: Path | str | None = None,
    scan_path: Path | str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Analyze ratchet traces, feedback records, and forged tool telemetry into ranked root-cause hypotheses."""
    resolved_state = Path(state_root).expanduser() if state_root else state_dir()
    resolved_runs = Path(runs_dir).expanduser() if runs_dir else resolved_state / 'ratchet'
    resolved_fb = Path(feedback_path).expanduser() if feedback_path else resolved_state / 'feedback' / 'feedback.jsonl'
    resolved_forge = Path(forge_runs_path).expanduser() if forge_runs_path else resolved_state / 'forged-tools' / 'runs.jsonl'

    result_files = _discover_result_files(resolved_runs, limit=limit)
    all_rows: list[dict[str, Any]] = []
    repeated_error_hits: list[str] = []
    retry_loop_hits: list[str] = []
    refusal_hits: list[str] = []
    timeout_hits: list[str] = []
    why_failures: list[tuple[str, str]] = []
    failed_tasks: Counter[str] = Counter()

    for res_file in result_files:
        try:
            summary = json.loads(res_file.read_text(encoding='utf-8', errors='replace'))
        except (OSError, ValueError):
            continue
        rows = summary.get('results')
        if not isinstance(rows, list):
            continue
        run_root = res_file.parent
        for row in rows:
            if not isinstance(row, dict):
                continue
            task = str(row.get('task') or 'unknown')
            trial = row.get('trial', 0)
            passed = bool(row.get('pass'))
            tokens = int(row.get('tokens') or 0)
            why = str(row.get('why') or '').strip()
            exit_val = row.get('exit')
            all_rows.append({'task': task, 'trial': trial, 'pass': passed, 'tokens': tokens, 'why': why, 'exit': exit_val})

            if not passed:
                failed_tasks[task] += 1
                if why:
                    why_failures.append((task, _normalize_text(why, 180)))
            if exit_val == 'timeout':
                timeout_hits.append(f'{task}#{trial}: exit=timeout ({row.get("seconds", "?")}s)')

            task_dir = run_root / f'{task}-{trial}'
            events_path = task_dir / 'events.jsonl'
            if events_path.is_file():
                parsed = _parse_events_trace(events_path)
                for item in parsed['repeated_errors']:
                    repeated_error_hits.append(f'{task}#{trial} {item["tool"]} x{item["count"]}: {item["error"]}')
                for item in parsed['retry_loops']:
                    retry_loop_hits.append(f'{task}#{trial} {item["tool"]} x{item["count"]}: {item["input_sig"]}')
                for item in parsed['refusals']:
                    refusal_hits.append(f'{task}#{trial} {item["tool"]}: {item["detail"]}')
                if parsed['timeout_events'] and exit_val != 'timeout':
                    timeout_hits.append(f'{task}#{trial}: {parsed["timeout_events"]} timeout event(s)')

            reply_path = task_dir / 'reply.txt'
            if not passed and reply_path.is_file() and not reply_path.read_text(encoding='utf-8', errors='replace').strip():
                why_failures.append((task, 'empty reply.txt on failed trial'))

    token_values = [r['tokens'] for r in all_rows if r['tokens'] > 0]
    median_tokens = statistics.median(token_values) if len(token_values) >= 2 else 0.0
    token_outliers: list[str] = []
    if median_tokens > 0:
        for r in all_rows:
            if r['tokens'] > 2.0 * median_tokens:
                ratio = r['tokens'] / median_tokens
                token_outliers.append(f'{r["task"]}#{r["trial"]}: {r["tokens"]} tokens ({ratio:.1f}x median {median_tokens:.0f})')

    # Feedback store patterns
    feedback_rows = _read_jsonl(resolved_fb)
    open_fb = [r for r in feedback_rows if r.get('status', 'open') in ('open', 'routed')]
    fb_clusters: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for rec in open_fb:
        fb_clusters[(str(rec.get('area') or 'general'), str(rec.get('kind') or 'friction'))].append(rec)

    # Forged tool telemetry patterns
    forge_rows = _read_jsonl(resolved_forge)
    forge_failures: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in forge_rows:
        if rec.get('ok') is False:
            forge_failures[str(rec.get('name') or 'unknown')].append(rec)

    hypotheses: list[dict[str, Any]] = []
    if retry_loop_hits:
        hypotheses.append(_build_hypothesis(
            'retry_loop',
            f'Agents entered {len(retry_loop_hits)} tool retry loop(s) (>=3 identical calls)',
            score=9.0 * len(retry_loop_hits),
            count=len(retry_loop_hits),
            examples=retry_loop_hits,
            targets=['CORE.md', 'skills/pstack/SKILL.md', 'skills/build-and-verify/SKILL.md'],
            suggested_fix='Enforce early-exit / hypothesis-change rule after 2 identical failing tool calls',
        ))
    if repeated_error_hits:
        hypotheses.append(_build_hypothesis(
            'repeated_tool_error',
            f'{len(repeated_error_hits)} task run(s) hit repeated identical tool errors',
            score=7.5 * len(repeated_error_hits),
            count=len(repeated_error_hits),
            examples=repeated_error_hits,
            targets=['CORE.md', 'skills/systematic-debugging/SKILL.md'],
            suggested_fix='Require reading stderr/root-cause before retrying the same tool invocation',
        ))
    if refusal_hits:
        hypotheses.append(_build_hypothesis(
            'refusal_hit',
            f'{len(refusal_hits)} permission/sandbox refusal hit(s) observed in traces',
            score=8.0 * len(refusal_hits),
            count=len(refusal_hits),
            examples=refusal_hits,
            targets=['CORE.md', 'skills/agent-security/SKILL.md'],
            suggested_fix='Direct agents away from forbidden paths/tools so turns are not wasted on refusals',
        ))
    if timeout_hits:
        hypotheses.append(_build_hypothesis(
            'timeout_stall',
            f'{len(timeout_hits)} task run(s) stalled until timeout',
            score=8.5 * len(timeout_hits),
            count=len(timeout_hits),
            examples=timeout_hits,
            targets=['CORE.md', 'skills/build-and-verify/SKILL.md'],
            suggested_fix='Wrap hanging commands in explicit timeout and bound exploration turns',
        ))
    if token_outliers:
        hypotheses.append(_build_hypothesis(
            'token_outlier',
            f'{len(token_outliers)} task trial(s) burned >2x median tokens ({median_tokens:.0f})',
            score=5.0 * len(token_outliers),
            count=len(token_outliers),
            examples=token_outliers,
            targets=['CORE.md', 'skills/pstack/SKILL.md'],
            suggested_fix='Prefer targeted search before read_file and stop once verification succeeds',
        ))
    if why_failures:
        by_task: dict[str, list[str]] = defaultdict(list)
        for t, w in why_failures:
            by_task[t].append(w)
        for task, whys in sorted(by_task.items(), key=lambda kv: len(kv[1]), reverse=True):
            targets, fix = _target_for_task(task, ' '.join(whys))
            hypotheses.append(_build_hypothesis(
                'check_failure',
                f'Golden task "{task}" failed {len(whys)} check(s): {whys[0][:100]}',
                score=7.0 * len(whys),
                count=len(whys),
                examples=[f'{task}: {w}' for w in whys],
                targets=targets,
                suggested_fix=fix,
            ))
    for (area, kind), recs in fb_clusters.items():
        hypotheses.append(_build_hypothesis(
            'feedback_pattern',
            f'Open feedback cluster ({area}/{kind}) with {len(recs)} report(s)',
            score=4.5 * len(recs),
            count=len(recs),
            examples=[str(r.get('summary') or '') for r in recs],
            targets=[f'skills/{area}/SKILL.md' if (PLUGIN / 'skills' / area).is_dir() else 'CORE.md'],
            suggested_fix=f'Promote recurring {kind} lesson in {area} into deterministic check or crisp skill rule',
        ))
    for tool_name, fails in forge_failures.items():
        hypotheses.append(_build_hypothesis(
            'forged_tool_failure',
            f'Forged tool "{tool_name}" failed {len(fails)} time(s)',
            score=6.0 * len(fails),
            count=len(fails),
            examples=[f'{tool_name}: exit={r.get("exit_code")} kind={r.get("error_kind")}' for r in fails],
            targets=[f'forged-tools:{tool_name}', 'skills/build-and-verify/SKILL.md'],
            suggested_fix=f'Capture regression case via `fleet forge feedback {tool_name}` and run `fleet forge improve`',
        ))

    duplication = scan_duplication_and_churn(scan_path) if scan_path else None
    if duplication and duplication['duplicate_blocks']:
        dup_blocks = duplication['duplicate_blocks']
        cross = sum(1 for b in dup_blocks if b['cross_file'])
        hypotheses.append(_build_hypothesis(
            'shallow_sprawl',
            f'Found {len(dup_blocks)} duplicated code block(s) ({cross} cross-file) and {len(duplication["shallow_wrappers"])} shallow wrapper(s)',
            score=4.0 * len(dup_blocks) + (2.0 * cross),
            count=len(dup_blocks),
            examples=[f"{b['locations'][0]['file']}:{b['locations'][0]['start_line']} ({b['occurrences']}x)" for b in dup_blocks],
            targets=['skills/pstack/SKILL.md', 'CORE.md'],
            suggested_fix='Extract shared deep module helpers instead of duplicating blocks across files',
        ))

    hypotheses.sort(key=lambda h: (-h['score'], -h['evidence_count'], h['kind']))
    for idx, hyp in enumerate(hypotheses, 1):
        hyp['rank'] = idx

    report: dict[str, Any] = {
        'runs_inspected': len(result_files),
        'trials_inspected': len(all_rows),
        'failed_trials': sum(1 for r in all_rows if not r['pass']),
        'median_tokens': round(median_tokens, 1),
        'feedback_open': len(open_fb),
        'forged_tool_failures': sum(len(v) for v in forge_failures.values()),
        'patterns': {
            'retry_loops': retry_loop_hits,
            'repeated_tool_errors': repeated_error_hits,
            'refusal_hits': refusal_hits,
            'timeout_stalls': timeout_hits,
            'token_outliers': token_outliers,
            'check_failures': [f'{t}: {w}' for t, w in why_failures],
        },
        'hypotheses': hypotheses,
    }
    if duplication is not None:
        report['duplication_scan'] = duplication
    return report


def summarize_for_prompt(report: dict[str, Any], max_chars: int = 2000) -> str:
    """Format a compact untrusted diagnosis summary suitable for injecting into evolve's editor prompt."""
    hyps = report.get('hypotheses') or []
    if not hyps:
        return 'No recurring failures in recent traces or feedback.'
    lines = [
        f"Inspected {report.get('runs_inspected', 0)} run(s), {report.get('trials_inspected', 0)} trial(s) "
        f"({report.get('failed_trials', 0)} failed), open feedback={report.get('feedback_open', 0)}."
    ]
    for h in hyps[:6]:
        targets = ', '.join(h.get('counterfactual_targets') or [])
        lines.append(f"#{h.get('rank', '?')} [{h.get('kind')}] {h.get('hypothesis')} -> targets: {targets} | fix: {h.get('suggested_fix')}")
    text = '\n'.join(lines)
    return _scrub(text)[:max_chars]


def _format_markdown(report: dict[str, Any]) -> str:
    lines = [
        '# Trace Diagnosis Report',
        '',
        f"- Runs inspected: {report['runs_inspected']}",
        f"- Trials inspected: {report['trials_inspected']} (failed: {report['failed_trials']})",
        f"- Median tokens/trial: {report['median_tokens']}",
        f"- Open feedback records: {report['feedback_open']}",
        f"- Forged tool failures: {report['forged_tool_failures']}",
        '',
        '## Ranked Root-Cause Hypotheses',
    ]
    if not report['hypotheses']:
        lines.append('- None detected.')
    for h in report['hypotheses']:
        lines.append(
            f"{h['rank']}. **{h['kind']}** (score={h['score']}, evidence={h['evidence_count']}): {h['hypothesis']}"
        )
        lines.append(f"   - Targets: {', '.join(h['counterfactual_targets'])}")
        lines.append(f"   - Counterfactual fix: {h['suggested_fix']}")
        if h['examples']:
            lines.append(f"   - Examples: {'; '.join(h['examples'][:3])}")
    return '\n'.join(lines) + '\n'


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--runs-dir', type=Path, default=None, help='Ratchet runs directory or single run folder')
    ap.add_argument('--feedback', type=Path, default=None, help='Path to feedback.jsonl')
    ap.add_argument('--forge-runs', type=Path, default=None, help='Path to forged-tools/runs.jsonl')
    ap.add_argument('--state', type=Path, default=None, help='Harness state root override')
    ap.add_argument('--scan-duplication', type=Path, default=None, help='Optional code directory to scan for duplication/sprawl')
    ap.add_argument('--limit', type=int, default=10, help='Max recent result.json files to inspect')
    ap.add_argument('--json', action='store_true', help='Emit JSON report to stdout')
    ap.add_argument('--out', type=Path, default=None, help='Write report to file (.json writes JSON, otherwise Markdown)')
    args = ap.parse_args(argv)

    report = diagnose(
        runs_dir=args.runs_dir,
        feedback_path=args.feedback,
        forge_runs_path=args.forge_runs,
        state_root=args.state,
        scan_path=args.scan_duplication,
        limit=args.limit,
    )
    rendered = json.dumps(report, indent=2) + '\n' if args.json else _format_markdown(report)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        out_text = json.dumps(report, indent=2) + '\n' if args.out.suffix.lower() == '.json' or args.json else _format_markdown(report)
        args.out.write_text(out_text, encoding='utf-8')
    print(rendered, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
