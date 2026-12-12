#!/usr/bin/env python3
"""fleet ratchet: change the harness only when a measurement says it helps.

  measure                  always-on bytes and lines against the budget (exit 1 over budget)
  run --kernel F --context old|vault --out DIR   run the golden tasks headless on a free model
  compare BASE.json CAND.json                     apply the keep rule, print the verdict
  try --core F | --owner F --why TEXT             build a candidate kernel, run both arms, keep or revert, log it

Golden tasks live in evals/golden/<name>/ (task.json, fixture/, check.py). The keep rule: no regression,
paired wins > losses (or equal with fewer always-on bytes), held-out not worse, tokens per solved task within
10 percent unless held-out gains 5 points, and the kernel inside its budget. Every verdict goes to the vault
changelog.
"""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN))
sys.path.insert(0, str(PLUGIN / 'scripts'))
from harness_runtime.core import state_dir, vault_root  # noqa: E402

GOLDEN = PLUGIN / 'evals' / 'golden'
MODEL = os.environ.get('RATCHET_MODEL', 'opencode-go/muse-ember-1.1-free')
# Ceilings at the 2026-12-12 reset; they only ever go down. Game presets are counted and shown, not capped.
BUDGET = {'kernel_bytes': 6500, 'kernel_lines': 100, 'injected_bytes': 6000, 'always_on_bytes': 12500}
KERNEL = Path.home() / '.agents' / 'AGENTS.md'


def _bytes(text: str) -> int:
    return len(text.encode('utf-8'))


def injected(cwd: Path) -> str:
    import decisions_hook
    return decisions_hook.build_context({'cwd': str(cwd)})


def _without_preset(text: str) -> str:
    return text.split('\n\nGAME PRODUCTION PRESET (')[0].split('\n\nGAME PRESET MISSING:')[0]


def _project_folders() -> list[Path]:
    """Every folder a vault project note claims, so the budget is checked where sessions actually run."""
    import decisions_hook
    vault = vault_root()
    found = []
    for note in sorted((vault / 'projects').glob('*.md')) if (vault / 'Home.md').is_file() else []:
        meta, _ = decisions_hook._frontmatter(note.read_text(encoding='utf-8'))
        for raw in meta.get('paths') if isinstance(meta.get('paths'), list) else []:
            path = Path(raw).expanduser()
            if path.is_dir() and path not in found:
                found.append(path)
    return found


def measure(kernel: Path = KERNEL, cwds=None) -> dict:
    text = kernel.read_text(encoding='utf-8') if kernel.is_file() else ''
    if cwds is None:
        cwds = [Path.home()] + _project_folders()
    full = {str(c): injected(c) for c in cwds}
    inj = {c: _bytes(_without_preset(t)) for c, t in full.items()}
    presets = {c: _bytes(t) - inj[c] for c, t in full.items() if _bytes(t) > inj[c]}
    worst = max(inj.values()) if inj else 0
    report = {'kernel': str(kernel), 'kernel_bytes': _bytes(text), 'kernel_lines': text.count('\n'),
              'injected_bytes': inj, 'game_preset_bytes': presets, 'always_on_bytes': _bytes(text) + worst, 'budget': BUDGET}
    report['over'] = [k for k, v in (('kernel_bytes', report['kernel_bytes']), ('kernel_lines', report['kernel_lines']),
                                     ('injected_bytes', worst), ('always_on_bytes', report['always_on_bytes'])) if v > BUDGET[k]]
    return report


# ---------------------------------------------------------------- one task

def tasks(names=None) -> list[Path]:
    found = sorted(p for p in GOLDEN.iterdir() if (p / 'task.json').is_file())
    return [p for p in found if not names or p.name in names]


def _git(work: Path, *args):
    subprocess.run(['git', '-C', str(work), *args], check=True, capture_output=True, timeout=60,
                   env={**os.environ, 'GIT_AUTHOR_NAME': 'ratchet', 'GIT_AUTHOR_EMAIL': 'ratchet@localhost',
                        'GIT_COMMITTER_NAME': 'ratchet', 'GIT_COMMITTER_EMAIL': 'ratchet@localhost'})


def _context(mode: str, work: Path, old_sources: Path | None) -> str:
    if mode == 'old':
        parts = []
        for name in ('decisions.md', 'top-lessons.md'):
            path = (old_sources or state_dir()) / name
            if path.is_file():
                parts.append(path.read_text(encoding='utf-8'))
        return '\n\n'.join(parts)
    import decisions_hook
    local = work / 'vault'
    vault = local if (local / 'Home.md').is_file() else vault_root()
    if not (vault / 'Home.md').is_file():
        return ''
    return decisions_hook.build_vault_context(vault, {'cwd': str(work)})


def _parse(events_path: Path) -> dict:
    text, tokens, cost, steps, tools = [], 0, 0.0, 0, 0
    for line in events_path.read_text(encoding='utf-8', errors='replace').splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        part = event.get('part') or {}
        if event.get('type') == 'text' and part.get('text'):
            text.append(part['text'])
        elif event.get('type') == 'tool_use':
            tools += 1
        elif event.get('type') == 'step_finish':
            steps += 1
            t = part.get('tokens') or {}
            tokens += int(t.get('input') or 0) + int(t.get('output') or 0) + int(t.get('reasoning') or 0)
            cost += float(part.get('cost') or 0)
    return {'reply': text[-1] if text else '', 'tokens': tokens, 'cost': cost, 'steps': steps, 'tools': tools}


def run_task(task: Path, kernel: Path, mode: str, out: Path, trial: int, model: str, old_sources: Path | None) -> dict:
    spec = json.loads((task / 'task.json').read_text(encoding='utf-8'))
    run = out / f'{task.name}-{trial}'
    shutil.rmtree(run, ignore_errors=True)
    work, cfg = run / 'work', run / 'cfg' / 'opencode'
    shutil.copytree(task / 'fixture', work)
    for path in work.rglob('*.md'):
        path.write_text(path.read_text(encoding='utf-8').replace('{{WORK}}', str(work)), encoding='utf-8')
    _git(work, 'init', '-q', '.')
    _git(work, 'add', '-A')
    _git(work, 'commit', '-qm', 'fixture')
    cfg.mkdir(parents=True)
    (run / 'kernel.md').write_text(kernel.read_text(encoding='utf-8'), encoding='utf-8')
    (run / 'context.md').write_text(_context(mode, work, old_sources) or '(no injected context)', encoding='utf-8')
    (cfg / 'opencode.jsonc').write_text(json.dumps({
        '$schema': 'https://opencode.ai/config.json',
        'instructions': [str(run / 'kernel.md'), str(run / 'context.md')],
        'permissions': [{'action': 'external_directory', 'resource': '*', 'effect': 'deny'}],
    }, indent=1), encoding='utf-8')
    events = run / 'events.jsonl'
    started = time.monotonic()
    env = {**os.environ, 'XDG_CONFIG_HOME': str(run / 'cfg'), 'OPENCODE_DISABLE_AUTOUPDATE': '1'}
    try:
        with events.open('w', encoding='utf-8') as sink:
            done = subprocess.run(['opencode', 'run', '--standalone', '--auto', '--archived', '--format', 'json',
                                   '-m', model, spec['prompt']], cwd=work, env=env, stdout=sink,
                                  stderr=subprocess.PIPE, text=True, timeout=int(spec.get('timeout', 900)))
        exit_code = done.returncode
    except subprocess.TimeoutExpired:
        exit_code = 'timeout'
    seconds = round(time.monotonic() - started, 1)
    stats = _parse(events)
    (run / 'reply.txt').write_text(stats['reply'], encoding='utf-8')
    check = subprocess.run([sys.executable, str(task / 'check.py')], cwd=work, capture_output=True, text=True, timeout=300,
                           env={**os.environ, 'PYTHONPATH': str(work), 'RATCHET_REPLY': str(run / 'reply.txt'), 'RATCHET_EVENTS': str(events),
                                'RATCHET_FIXTURE': str(task / 'fixture'), 'PYTHONDONTWRITEBYTECODE': '1'})
    return {'task': task.name, 'slice': spec.get('slice', 'search'), 'trial': trial, 'pass': check.returncode == 0,
            'why': (check.stdout + check.stderr).strip()[-300:], 'exit': exit_code, 'seconds': seconds, **{k: stats[k] for k in ('tokens', 'cost', 'steps', 'tools')}}


def run_suite(kernel: Path, mode: str, out: Path, trials=1, model=MODEL, names=None, workers=3, old_sources=None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(t, n) for t in tasks(names) for n in range(trials)]
    results = []
    with futures.ThreadPoolExecutor(max_workers=workers) as pool:
        pending = [pool.submit(run_task, t, kernel, mode, out, n, model, old_sources) for t, n in jobs]
        for job in futures.as_completed(pending):
            results.append(job.result())
    results.sort(key=lambda r: (r['task'], r['trial']))
    summary = {'kernel': str(kernel), 'kernel_bytes': _bytes(kernel.read_text(encoding='utf-8')), 'context': mode,
               'model': model, 'trials': trials, 'results': results}
    (out / 'result.json').write_text(json.dumps(summary, indent=1), encoding='utf-8')
    return summary


# ---------------------------------------------------------------- the keep rule

def _rates(summary: dict) -> dict:
    rates: dict = {}
    for r in summary['results']:
        rates.setdefault(r['task'], []).append(1.0 if r['pass'] else 0.0)
    return {t: sum(v) / len(v) for t, v in rates.items()}


def _slice_rate(summary: dict, name: str):
    rows = [r for r in summary['results'] if r['slice'] == name]
    return sum(r['pass'] for r in rows) / len(rows) if rows else None


def _tokens_per_solved(summary: dict):
    solved = sum(r['pass'] for r in summary['results'])
    return sum(r['tokens'] for r in summary['results']) / solved if solved else None


def compare(base: dict, cand: dict) -> dict:
    b, c = _rates(base), _rates(cand)
    wins = [t for t in b if c.get(t, 0) > b[t]]
    losses = [t for t in b if c.get(t, 0) < b[t]]
    regressions = [t for t in b if b[t] >= 2 / 3 and c.get(t, 0) <= 1 / 3] if base['trials'] >= 3 else \
                  [t for t in b if b[t] == 1.0 and c.get(t, 0) == 0.0 and base['results'][0]['slice'] is not None
                   and any(r['task'] == t and r['slice'] == 'regression' for r in base['results'])]
    held_b, held_c = _slice_rate(base, 'heldout'), _slice_rate(cand, 'heldout')
    tps_b, tps_c = _tokens_per_solved(base), _tokens_per_solved(cand)
    smaller = cand['kernel_bytes'] < base['kernel_bytes']
    reasons = []
    if regressions:
        reasons.append(f'regression on {", ".join(regressions)}')
    if not (len(wins) > len(losses) or (len(wins) == len(losses) and smaller)):
        reasons.append(f'{len(wins)} wins vs {len(losses)} losses' + ('' if smaller else ' and no fewer bytes'))
    if held_b is not None and held_c is not None and held_c < held_b:
        reasons.append(f'held-out fell {held_b:.2f} -> {held_c:.2f}')
    gain = (held_c or 0) - (held_b or 0)
    if tps_b and tps_c and tps_c > tps_b * 1.10 and gain < 0.05:
        reasons.append(f'tokens per solved task rose {tps_b:.0f} -> {tps_c:.0f}')
    if cand['kernel_bytes'] > BUDGET['kernel_bytes']:
        reasons.append(f'kernel {cand["kernel_bytes"]} bytes > {BUDGET["kernel_bytes"]}')
    return {'keep': not reasons, 'reasons': reasons, 'wins': wins, 'losses': losses,
            'pass': {'base': sum(r['pass'] for r in base['results']), 'cand': sum(r['pass'] for r in cand['results']),
                     'of': len(base['results'])},
            'heldout': [held_b, held_c], 'tokens_per_solved': [tps_b, tps_c],
            'kernel_bytes': [base['kernel_bytes'], cand['kernel_bytes']]}


def log(verdict: dict, why: str, what: str) -> Path | None:
    vault = vault_root()
    if not (vault / 'Home.md').is_file():
        return None
    path = vault / 'harness' / 'changelog.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        path.write_text('---\ntype: changelog\n---\n# Harness changelog\n\nEvery `fleet ratchet` verdict, newest first.\n\n', encoding='utf-8')
    p = verdict['pass']
    line = (f"- {time.strftime('%Y-%m-%d %H:%M')} **{'KEPT' if verdict['keep'] else 'REVERTED'}** {what}: {why} "
            f"(golden {p['base']}/{p['of']} -> {p['cand']}/{p['of']}; kernel {verdict['kernel_bytes'][0]} -> {verdict['kernel_bytes'][1]} bytes"
            + (f"; {'; '.join(verdict['reasons'])}" if verdict['reasons'] else '') + ')\n')
    text = path.read_text(encoding='utf-8')
    head, sep, rest = text.partition('\n- ')
    path.write_text(head.rstrip('\n') + '\n\n' + line + (('- ' + rest) if sep else ''), encoding='utf-8')
    return path


def build_kernel(core: Path, owner: Path) -> str:
    import install
    where = {'shared': Path('/nonexistent'), 'owner': owner}
    saved = install.PLUGIN
    try:
        install.PLUGIN = core.parent
        if core.name != 'CORE.md':
            raise SystemExit('the core candidate must be a file named CORE.md in its own folder')
        return install.shared_rules(where)
    finally:
        install.PLUGIN = saved


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='cmd', required=True)
    m = sub.add_parser('measure')
    m.add_argument('--kernel', type=Path, default=KERNEL)
    m.add_argument('--json', action='store_true')
    r = sub.add_parser('run')
    r.add_argument('--kernel', type=Path, required=True)
    r.add_argument('--context', choices=('old', 'vault'), default='vault')
    r.add_argument('--old-sources', type=Path)
    r.add_argument('--out', type=Path, required=True)
    r.add_argument('--trials', type=int, default=1)
    r.add_argument('--tasks')
    r.add_argument('--model', default=MODEL)
    r.add_argument('--workers', type=int, default=3)
    c = sub.add_parser('compare')
    c.add_argument('base', type=Path)
    c.add_argument('cand', type=Path)
    c.add_argument('--why', default='')
    c.add_argument('--what', default='candidate')
    c.add_argument('--log', action='store_true')
    t = sub.add_parser('try')
    t.add_argument('--core', type=Path, default=PLUGIN / 'CORE.md')
    t.add_argument('--owner', type=Path, default=vault_root() / 'rules' / 'owner.md')
    t.add_argument('--why', required=True)
    t.add_argument('--trials', type=int, default=2)
    t.add_argument('--model', default=MODEL)
    args = parser.parse_args(argv)

    if args.cmd == 'measure':
        report = measure(args.kernel)
        print(json.dumps(report, indent=1) if args.json else
              f"kernel {report['kernel_bytes']} bytes / {report['kernel_lines']} lines; injected up to "
              f"{max(report['injected_bytes'].values())} bytes; always-on {report['always_on_bytes']} bytes; "
              + (f"game presets add up to {max(report['game_preset_bytes'].values())} bytes in their own folders; " if report['game_preset_bytes'] else '')
              + ('over budget: ' + ', '.join(report['over']) if report['over'] else 'within budget'))
        return 1 if report['over'] else 0
    if args.cmd == 'run':
        names = set(args.tasks.split(',')) if args.tasks else None
        summary = run_suite(args.kernel, args.context, args.out, args.trials, args.model, names, args.workers, args.old_sources)
        print(json.dumps({r['task'] + f"#{r['trial']}": r['pass'] for r in summary['results']}))
        return 0
    if args.cmd == 'compare':
        base = json.loads(args.base.read_text(encoding='utf-8'))
        cand = json.loads(args.cand.read_text(encoding='utf-8'))
        verdict = compare(base, cand)
        if args.log:
            log(verdict, args.why, args.what)
        print(json.dumps(verdict, indent=1))
        return 0 if verdict['keep'] else 1
    if args.cmd == 'try':
        stamp = time.strftime('%Y%m%d-%H%M%S')
        out = state_dir() / 'ratchet' / stamp
        out.mkdir(parents=True, exist_ok=True)
        cand_kernel = out / 'candidate.md'
        cand_kernel.write_text(build_kernel(args.core, args.owner), encoding='utf-8')
        base = run_suite(KERNEL, 'vault', out / 'base', args.trials, args.model)
        cand = run_suite(cand_kernel, 'vault', out / 'cand', args.trials, args.model)
        verdict = compare(base, cand)
        log(verdict, args.why, f'{args.core.name} + {args.owner.name}')
        print(json.dumps(verdict, indent=1))
        if verdict['keep']:
            print('KEEP: copy the candidate sources into place and run `fleet setup` to rebuild the kernel.')
        return 0 if verdict['keep'] else 1
    return 2


if __name__ == '__main__':
    raise SystemExit(main())