#!/usr/bin/env python3
"""Improve the harness, inside fixed limits, when someone runs it. Nothing starts it on a schedule.

One run: collect public signals and agents' lessons, let a web scout report findings, let an
offline editor change a candidate copy in its own worktree, then keep the change only if a code
gate, the tests, the golden tasks (for kernel and agent edits) and a cold reviewer all pass.
Anything else is discarded. The workers run headless in OpenCode on the active session model (unless
overridden per session). Workers start with no tools beyond their role's and a plain copy of the folder with no
git, so OpenCode's host tools cannot reach anything. Cold review approves (multi-family when multiple reviewer
models are configured). A busy Fleet checkout
does not stop a run: a passing change is saved, and the next run with a clean checkout judges it
again, in full, on the newest main before it lands.

The evolve scripts, the prompts, the evals, the tests and the installer are outside what a run may edit.
"""
import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import inspect
import json
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves this folder off the path
import evolve_agents  # noqa: E402
from evolve_agents import _LAST_MODEL, agent, prompt, scratch  # noqa: E402
from evolve_evidence import (_session_losses_summary, acknowledge, collect, lessons, pick_areas, recent_archive_summary,  # noqa: E402
                             record_archive, rejected_diff_hashes)
from evolve_gate import CONFIG, REPO, Rejected, changes, editable_bytes, gate, git, plugin_root, run, tidy  # noqa: E402
from evolve_ship import checkout_ready, current_version, ratchet_gate, refresh_apps, review, rollback, run_tests, ship  # noqa: E402
from harness_runtime.core import state_dir  # noqa: E402

FINDINGS_SCHEMA = {'type': 'object', 'required': ['findings'], 'properties': {'findings': {
    'type': 'array', 'maxItems': 8, 'items': {'type': 'object', 'required': ['area', 'claim', 'url', 'suggestion'], 'properties': {
        'area': {'type': 'string', 'maxLength': 60}, 'claim': {'type': 'string', 'maxLength': 600},
        'url': {'type': 'string', 'maxLength': 300}, 'suggestion': {'type': 'string', 'maxLength': 900},
        'commit': {'type': 'string', 'maxLength': 40}, 'license': {'type': 'string', 'maxLength': 40}}}}}}


def propose(work, state, folder):
    """Scout, then editor. Returns (findings, summary, signals, lesson files)."""
    signals = collect(state)
    areas = pick_areas(state['areas'])
    methods = (plugin_root(work) / 'skills' / 'memory-and-improvement' / 'references' / 'methods.md').read_text(encoding='utf-8')
    empty = folder / 'scout'
    empty.mkdir()
    refusals = {'scout': [], 'editor': []}
    scout = agent(prompt('scout') + f'\n\nAreas this run: {", ".join(areas)}\n\n<current-methods>\n{methods}\n</current-methods>\n'
                   f'\n<public-signals>\n{json.dumps(signals)[:30000]}\n</public-signals>\n', empty,
                  role='scout', schema=FINDINGS_SCHEMA, refusals=refusals['scout'])
    findings = [f for f in scout.get('findings', []) if str(f.get('url', '')).startswith('https://')]
    (folder / 'findings.json').write_text(json.dumps(findings, indent=2), encoding='utf-8')
    files, notes = lessons()
    size, cap = editable_bytes(work), CONFIG['size_cap']
    archive_note = recent_archive_summary(state_dir() / 'evolve')
    losses = _session_losses_summary()
    _LAST_MODEL.pop('editor', None)
    summary = agent(prompt('editor') + f'\n\nAreas this run: {", ".join(areas)}\nSize now {size} bytes, cap {cap}.\n'
                     f'\n<archive-lineage>\n{archive_note}\n</archive-lineage>\n'
                     f'\n<session-losses>\n{losses}\n</session-losses>\n'
                     f'\n<findings>\n{json.dumps(findings, indent=1)}\n</findings>\n'
                     f'\n<lessons>\n{json.dumps(notes, indent=1)}\n</lessons>\n', plugin_root(work),
                    role='editor', refusals=refusals['editor'])
    editor_model = _LAST_MODEL.get('editor') or (CONFIG['models']['editor'][0] if CONFIG['models'].get('editor') else None)
    (folder / 'meta.json').write_text(json.dumps({'areas': areas, 'editor_model': editor_model}), encoding='utf-8')
    (folder / 'refusals.json').write_text(json.dumps(refusals), encoding='utf-8')
    if {'Edit', 'Write'} & set(refusals['editor']):
        raise RuntimeError('the editor was refused a write, so its result cannot be trusted')
    now = datetime.now(timezone.utc).isoformat()
    state['areas'].update({area: now for area in areas})
    return findings, summary, signals, files


def _call_review(work, findings, editor_model):
    try:
        sig = inspect.signature(review)
        if 'editor_model' in sig.parameters:
            return review(work, findings, editor_model=editor_model)
    except (TypeError, ValueError):
        pass
    return review(work, findings)


def evolve(candidate=None, why=None):
    home = state_dir() / 'evolve'
    with locked(home):
        state = load(home)
        state.setdefault('pending', [])
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
        folder = home / 'runs' / stamp
        folder.mkdir(parents=True)
        work, branch = scratch() / stamp, f'evolve/{stamp}'
        outcome, detail, waiting = 'FAILED', 'stopped before finishing', None
        base, diff_sha, bytes_delta, areas, editor_model, reviewers = '', '', 0, [], None, []
        summary, had_changes = '', False
        try:
            # A busy checkout (another session's work in progress) does not stop a run: it works in its own worktree.
            # A change that passes while the checkout is busy is saved, and the next run with a clean checkout judges
            # it again, in full, on the newest main before it lands.
            ready = checkout_ready()
            if ready:
                refresh_apps(current_version(), folder)
                if candidate is None and state['pending']:
                    waiting = state['pending'].pop(0)
                    candidate, why = waiting['diff'], waiting['summary']
            base = git(REPO, 'rev-parse', 'main').strip()
            work.parent.mkdir(parents=True, exist_ok=True)
            git(REPO, 'worktree', 'add', '-q', '-b', branch, str(work), base or 'main')
            base_bytes = editable_bytes(work)
            findings, signals, files = [], {}, []
            if candidate:
                applied = run(['git', '-C', str(work), 'apply', str(Path(candidate).resolve())], check=False)
                if applied.returncode:
                    raise Rejected('the change no longer applies to main: ' + applied.stderr.strip()[-200:])
                summary = why or f'candidate patch {Path(candidate).name}'
                if waiting:
                    findings = waiting.get('findings') or []
                    areas = waiting.get('areas') or []
                    editor_model = waiting.get('editor_model')
                elif why:
                    findings = [{'area': 'candidate', 'claim': why, 'url': '', 'suggestion': 'see diff'}]
            else:
                findings, summary, signals, files = propose(work, state, folder)
                meta_file = folder / 'meta.json'
                if meta_file.is_file():
                    try:
                        meta = json.loads(meta_file.read_text(encoding='utf-8'))
                        areas = meta.get('areas') or []
                        editor_model = meta.get('editor_model')
                    except ValueError:
                        pass
            if not changes(work):
                outcome, detail = 'NO CHANGE', f'{len(findings)} findings. {summary}'
            else:
                had_changes = True
                bytes_delta = editable_bytes(work) - base_bytes
                run(['git', '-C', str(work), 'add', '-A', '-N'], check=False)
                diff_text = run(['git', '-C', str(work), 'diff', 'HEAD'], check=False).stdout
                diff_sha = hashlib.sha256(diff_text.encode('utf-8')).hexdigest() if diff_text.strip() else ''
                if diff_sha and diff_sha in rejected_diff_hashes(home):
                    # proposed(antigravity, 2026-12-17): reject duplicate variant already recorded as REJECTED in DGM archive
                    raise Rejected(f'duplicate rejected variant {diff_sha[:12]} already in archive')
                problems = gate(work, findings, CONFIG['size_cap'])
                if problems:
                    raise Rejected('gate: ' + '; '.join(problems))
                run_tests(work)
                ratchet_gate(work, folder, why or summary)
                reviewers = _call_review(work, findings, editor_model) or []
                tidy(work)
                problems = gate(work, findings, CONFIG['size_cap'])
                if problems:
                    raise Rejected('gate after review: ' + '; '.join(problems))
                git(work, 'reset', '-q')
                run(['git', '-C', str(work), 'add', '-A', '-N'], check=False)
                saved = folder / 'ready.diff'
                saved_text = git(work, 'diff', 'HEAD')
                saved.write_text(saved_text, encoding='utf-8')
                if saved_text.strip():
                    diff_sha = hashlib.sha256(saved_text.encode('utf-8')).hexdigest()
                git(work, 'reset', '-q')
                text = ' '.join(summary.split())
                version, commit = ship(work, branch, text[:70] or 'update', folder, base)
                if commit:
                    state['shipped'] = (state['shipped'] + [commit])[-20:]
                    outcome, detail = 'SHIPPED', f'v{version} {commit[:8]}: {summary}' + (' (it had waited for a clean checkout)' if waiting else '')
                else:
                    state['pending'].append({
                        'diff': str(saved), 'summary': text[:600], 'findings': findings,
                        'since': stamp, 'areas': areas, 'editor_model': editor_model,
                    })
                    while len(state['pending']) > 5:
                        dropped = state['pending'].pop(0)
                        note(home, 'DROPPED', 'five newer saved changes queued behind it: ' + str(dropped.get('summary', ''))[:300])
                    outcome, detail = 'READY', f'passed every check and waits for a clean Fleet checkout; the next run judges it again on the newest main: {summary}'
            if not ready:
                detail += ' (the Fleet checkout was busy, so the app refresh waits for the next run)'
            acknowledge(signals)
            done = state_dir() / 'lessons' / 'read'
            for file in files:
                done.mkdir(exist_ok=True)
                file.replace(done / f'{stamp}-{file.name}')
        except Rejected as reason:
            outcome, detail = 'REJECTED', str(reason)
        except Exception as error:
            outcome, detail = 'FAILED', f'{type(error).__name__}: {error}'
            if waiting:
                state['pending'].insert(0, waiting)  # a crash is not a verdict: the saved change waits for the next run
        finally:
            if work.exists():
                run(['git', '-C', str(work), 'add', '-A', '-N'], check=False)
                diff = run(['git', '-C', str(work), 'diff', 'HEAD'], check=False).stdout
                if diff:
                    (folder / 'candidate.diff').write_text(diff, encoding='utf-8')
                    if not diff_sha and diff.strip():
                        diff_sha = hashlib.sha256(diff.encode('utf-8')).hexdigest()
                run(['git', '-C', str(REPO), 'worktree', 'remove', '--force', str(work)], check=False)
            run(['git', '-C', str(REPO), 'branch', '-D', branch], check=False)
            if had_changes or outcome in ('SHIPPED', 'READY', 'REJECTED'):
                record_archive(home, {
                    'variant_id': f'{stamp}-{diff_sha[:8]}' if diff_sha else stamp,
                    'ts': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),
                    'parent_commit': base,
                    'areas': areas,
                    'diff_sha256': diff_sha,
                    'summary': ' '.join(str(summary or why or '').split())[:300],
                    'outcome': outcome,
                    'reject_reason': detail[:300] if outcome == 'REJECTED' else '',
                    'bytes_delta': bytes_delta,
                    'editor_model': editor_model or '',
                    'reviewers': list(reviewers),
                })
            record(home, state, outcome, detail)
        return 1 if outcome == 'FAILED' else 0


@contextlib.contextmanager
def locked(home):
    import fcntl
    home.mkdir(parents=True, exist_ok=True)
    with (home / 'lock').open('w') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit('another evolve run is active')
        yield


def load(home):
    try:
        return json.loads((home / 'state.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'failures': 0, 'areas': {}, 'shipped': []}


def note(home, outcome, detail):
    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
    with (home / 'log.md').open('a', encoding='utf-8') as log:
        log.write(f'- {stamp} {outcome}: {" ".join(detail.split())[:900]}\n')


def record(home, state, outcome, detail):
    note(home, outcome, detail)
    state['failures'] = state['failures'] + 1 if outcome == 'FAILED' else 0
    (home / 'state.json').write_text(json.dumps(state, indent=2) + '\n', encoding='utf-8')
    print(f'{outcome}: {detail}')
    if state['failures'] >= 2 and shutil.which('notify-send'):
        run(['notify-send', 'Harness self-improvement is failing', f'{state["failures"]} runs in a row. Log: {home / "log.md"}'], check=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    runner = commands.add_parser('run', help='One improvement run')
    runner.add_argument('--candidate', help='Judge this patch instead of asking the scout and editor')
    runner.add_argument('--why', help='With --candidate: the evidence for it, shown to the reviewer')
    runner.add_argument('--model', default=None, help='Optional OpenCode model override for this run (omit to use active session model)')
    runner.add_argument('--reviewer-model', default=None, help='Optional OpenCode reviewer model override for this run')
    commands.add_parser('status', help='Show recent runs')
    commands.add_parser('rollback', help='Undo the last shipped change')
    args = parser.parse_args(argv)
    home = state_dir() / 'evolve'
    if args.command == 'run':
        prev_model, prev_rev = evolve_agents._RUNTIME_MODEL_OVERRIDE, evolve_agents._RUNTIME_REVIEWER_OVERRIDE
        evolve_agents._RUNTIME_MODEL_OVERRIDE = (args.model or '').strip() or None
        evolve_agents._RUNTIME_REVIEWER_OVERRIDE = (args.reviewer_model or '').strip() or None
        try:
            return evolve(args.candidate, args.why)
        finally:
            evolve_agents._RUNTIME_MODEL_OVERRIDE, evolve_agents._RUNTIME_REVIEWER_OVERRIDE = prev_model, prev_rev
    if args.command == 'status':
        log = home / 'log.md'
        text = log.read_text(encoding='utf-8') if log.is_file() else ''
        if not text:
            print('no runs yet')
            return 0
        tail = text[-4000:]
        if len(text) > len(tail) and '\n' in tail:
            tail = tail.split('\n', 1)[1]  # start at a whole entry, never mid-line
        print(tail, end='' if tail.endswith('\n') else '\n')
        return 0
    with locked(home):
        state = load(home)
        if not state['shipped']:
            print('nothing shipped by the loop to roll back')
            return 1
        commit = state['shipped'].pop()
        folder = Path(tempfile.mkdtemp(prefix='rollback-', dir=home))
        record(home, state, 'ROLLED BACK', f'{commit[:8]} as v{rollback(commit, folder)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
