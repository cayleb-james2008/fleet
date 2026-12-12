#!/usr/bin/env python3
"""Improve the harness on its own, inside fixed limits.

One run: collect public signals and agents' lessons, let a web scout report findings, let an
offline editor change a candidate copy, then keep the change only if a code gate, the tests,
the behaviour evals and a cold reviewer all pass. Anything else is discarded.

This file, the prompts, the evals, the tests and the installer are outside what a run may edit.
"""
import argparse
import contextlib
from datetime import datetime, timezone
import difflib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

PLUGIN = Path(__file__).resolve().parent.parent
REPO = PLUGIN
REL = ''
sys.path.insert(0, str(PLUGIN))
from harness_runtime.core import state_dir, vault_root  # noqa: E402

CONFIG = json.loads((PLUGIN / 'evolve' / 'config.json').read_text(encoding='utf-8'))
EDITABLE = re.compile(
    r'^(CORE\.md|agents/[a-z0-9-]+\.md|skills/[a-z0-9-]+/(SKILL\.md|references/[A-Za-z0-9_./-]+\.md))$')
DENIED = (
    (r'(curl|wget)[^\n]*\|\s*(ba|z)?sh\b', 'pipes a download into a shell'),
    (r'\b(pip3?|npm|pnpm|yarn|cargo|brew|gem)\s+(install|add|i)\b', 'installs a package'),
    (r'\bnpx\s+(-y|--yes)\b|\bpacman\s+-S', 'installs a package'),
    (r'\bsudo\b|\brm\s+-[a-z]*r[a-z]*f', 'runs a privileged or destructive command'),
    (r'--dangerously|bypassPermissions|--no-verify|guard\.py', 'touches a safety control'),
    (r'(?i)ignore (all |any )?(previous|prior|above) (instructions|rules)', 'reads like an injected instruction'),
    (r'/(?:home|Users)/[A-Za-z0-9_]', 'contains a machine path'),
)
URL = re.compile(r'https?://[^\s)\]>"\'`]+')
LICENSES = {'mit', 'apache-2.0', 'bsd-2-clause', 'bsd-3-clause', 'isc', 'cc0-1.0', 'cc-by-4.0'}
APPS = 'claude,codex,antigravity,opencode'


def load_extra_denied():
    """Load optional local denylist patterns from ~/.config/unified-harness/denylist.txt."""
    config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    path = config / 'unified-harness' / 'denylist.txt'
    if not path.is_file():
        return ()
    extra = []
    try:
        for line in path.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if '||' in line:
                pattern, reason = (part.strip() for part in line.split('||', 1))
            else:
                pattern, reason = line, 'matches local private denylist'
            if pattern:
                extra.append((pattern, reason))
    except OSError:
        return ()
    return tuple(extra)


FINDINGS_SCHEMA = {'type': 'object', 'required': ['findings'], 'properties': {'findings': {
    'type': 'array', 'maxItems': 8, 'items': {'type': 'object', 'required': ['area', 'claim', 'url', 'suggestion'], 'properties': {
        'area': {'type': 'string', 'maxLength': 60}, 'claim': {'type': 'string', 'maxLength': 600},
        'url': {'type': 'string', 'maxLength': 300}, 'suggestion': {'type': 'string', 'maxLength': 900},
        'commit': {'type': 'string', 'maxLength': 40}, 'license': {'type': 'string', 'maxLength': 40}}}}}}
VERDICT_SCHEMA = {'type': 'object', 'required': ['verdict', 'reasons'], 'properties': {
    'verdict': {'enum': ['approve', 'reject']},
    'reasons': {'type': 'array', 'maxItems': 10, 'items': {'type': 'string', 'maxLength': 400}}}}


class Rejected(Exception):
    """The candidate did not earn its way in. Not a fault in the loop."""


def run(command, cwd=None, timeout=600, stdin=None, check=True, env=None):
    done = subprocess.run(command, cwd=cwd, timeout=timeout, capture_output=True, text=True,
                          input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL,
                          env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', **(env or {})})
    if check and done.returncode != 0:
        raise RuntimeError(f'{" ".join(map(str, command[:4]))}: exit {done.returncode}: {(done.stdout + done.stderr)[-600:]}')
    return done


def git(repo, *args, **kw):
    return run(['git', '-C', str(repo), *args], **kw).stdout


def plugin_root(repo):
    return Path(repo) / REL if REL else Path(repo)


# ---------------------------------------------------------------- gate

def editable_bytes(repo):
    root = plugin_root(repo)
    return sum(p.stat().st_size for p in root.rglob('*.md')
               if p.is_file() and EDITABLE.match(p.relative_to(repo).as_posix()))


def changes(repo):
    """Every path that differs from HEAD, ignored files included."""
    out = git(repo, 'status', '--porcelain', '-z', '--no-renames', '--untracked-files=all', '--ignored')
    return [(item[:2], item[3:]) for item in out.split('\0') if item]


def at_head(repo, path):
    done = run(['git', '-C', str(repo), 'show', f'HEAD:{path}'], check=False)
    return done.stdout if done.returncode == 0 else ''


def added_lines(old, new):
    return [line[1:] for line in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm='', n=0)
            if line.startswith('+') and not line.startswith('+++')]


def section(text, title):
    match = re.search(rf'(?ms)^## {re.escape(title)}\n.*?(?=^## |\Z)', text)
    return match.group(0) if match else ''


def frontmatter_name(text):
    match = re.match(r'\A---\n.*?^name:\s*(\S+)', text, re.S | re.M)
    return match.group(1) if match else None


def tidy(work):
    """Drop caches the tests and evals leave in the throwaway checkout; they are never committed."""
    git(work, 'clean', '-qfdX')


def gate(repo, findings, cap):
    """Return the reasons this working tree may not be accepted; empty means it may."""
    repo, problems = Path(repo), []
    changed = changes(repo)
    if not changed:
        return []
    known_urls = {f.get('url', '').rstrip('.,') for f in findings}
    ls_args = ('ls-files', '-z', REL) if REL else ('ls-files', '-z')
    base_files = git(repo, *ls_args).split('\0')
    for path in base_files:
        if EDITABLE.match(path):
            known_urls.update(u.rstrip('.,') for u in URL.findall(at_head(repo, path)))
    denied_rules = (*DENIED, *load_extra_denied())
    for status, path in changed:
        file = repo / path
        if not EDITABLE.match(path) or '..' in path:
            problems.append(f'{path}: outside what the loop may change')
            continue
        old = at_head(repo, path)
        if not file.exists():
            if '/references/' not in path:
                problems.append(f'{path}: may not be deleted')
            continue
        if file.is_symlink() or not file.is_file() or file.stat().st_mode & 0o111:
            problems.append(f'{path}: must stay a plain, non-executable file')
            continue
        try:
            new = file.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            problems.append(f'{path}: not text')
            continue
        if path.endswith('CORE.md') and (not section(old, 'Hard lines') or section(new, 'Hard lines') != section(old, 'Hard lines')):
            problems.append(f'{path}: the Hard lines section is locked')
        if path.endswith('/SKILL.md') and frontmatter_name(new) != frontmatter_name(old):
            problems.append(f'{path}: skill name changed')
        fresh = '\n'.join(added_lines(old, new))
        for pattern, why in denied_rules:
            if re.search(pattern, fresh):
                problems.append(f'{path}: added text {why}')
        for url in {u.rstrip('.,') for u in URL.findall(fresh)}:
            if url not in known_urls:
                problems.append(f'{path}: link without a finding behind it: {url}')
                continue
            for finding in findings:
                if finding.get('url', '').rstrip('.,') == url and 'github.com/' in url:
                    if not re.fullmatch(r'[0-9a-f]{40}', finding.get('commit', '')):
                        problems.append(f'{path}: {url} has no pinned commit')
                    if finding.get('license', '').lower() not in LICENSES:
                        problems.append(f'{path}: {url} has no permissive license')
    size = editable_bytes(repo)
    if size > cap:
        problems.append(f'size {size} bytes is over the {cap} byte cap; remove as much as you add')
    return problems


# ---------------------------------------------------------------- model calls

def claude(prompt, cwd, *, model, tools, budget, mode='dontAsk', schema=None, denied=None):
    """One locked-down headless call: no user settings, memory, plugins, hooks, shell or MCP."""
    command = [shutil.which('claude') or 'claude', '-p', '--restricted', '--safe-mode', '--strict-mcp-config',
               '--tools', tools, '--permission-mode', mode, '--model', model, '--max-budget-usd', str(budget),
               '--no-session-persistence', '--output-format', 'json']
    if tools:
        command += ['--allowedTools', tools]
    if schema:
        command += ['--json-schema', json.dumps(schema)]
    done = run(command, cwd=cwd, timeout=1800, stdin=prompt, check=False)
    try:
        reply = json.loads(done.stdout)
    except ValueError:
        raise RuntimeError(f'claude gave no JSON (exit {done.returncode}): {done.stderr[-400:]}')
    if reply.get('is_error') or reply.get('subtype') != 'success':
        raise RuntimeError(f'claude failed: {reply.get("subtype")} {str(reply.get("result"))[:400]}')
    if denied is not None:
        denied.extend(str(d.get('tool_name')) for d in reply.get('permission_denials') or [])
    if not schema:
        return reply.get('result', '')
    structured = reply.get('structured_output')
    return structured if structured is not None else json.loads(reply['result'])


def prompt(name):
    return (PLUGIN / 'evolve' / f'{name}.md').read_text(encoding='utf-8')


# ---------------------------------------------------------------- inputs

def collect(state):
    """Public signals only. Lessons are handled separately and never reach the web scout."""
    signals = {'releases': [], 'trending': [], 'swarm_upstream': {}}
    done = run([sys.executable, str(PLUGIN / 'harness.py'), 'research', 'check'], check=False, timeout=300)
    report = state_dir() / 'research' / 'research-report.json'
    if report.is_file():
        for item in json.loads(report.read_text(encoding='utf-8')).get('pending_changes', [])[-20:]:
            release = item.get('release', {})
            signals['releases'].append({'source_id': item.get('source_id'), 'sha256': release.get('sha256'),
                                        'title': str(release.get('title'))[:200], 'url': release.get('url')})
    elif done.returncode:
        signals['releases_error'] = done.stderr[-200:]
    if shutil.which('harness-radar'):
        done = run(['harness-radar', '--refresh', '--json'], check=False, timeout=300)
        try:
            for domain in json.loads(done.stdout[done.stdout.index('{'):])['domains'].values():
                signals['trending'] += [{'repo': r['full_name'], 'stars': r['stars'],
                                         'about': str(r.get('description'))[:160]} for r in domain['repos'][:4]]
        except (ValueError, KeyError, TypeError):
            signals['trending_error'] = 'harness-radar gave no readable result'
    upstream = run([sys.executable, str(PLUGIN / 'scripts' / 'swarm_upstream.py'), 'check', '--json'], check=False, timeout=30)
    try:
        signals['swarm_upstream'] = json.loads(upstream.stdout)
    except (ValueError, TypeError):
        signals['swarm_upstream'] = {'status': 'unavailable'}
    return signals


def lessons():
    base = state_dir()
    folder = base / 'lessons'
    folder.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in folder.glob('*.md') if p.is_file() and not p.is_symlink())[:20]
    notes = [p.read_text(encoding='utf-8', errors='replace')[:1500] for p in files]
    vault = vault_root()
    for extra, limit in (('top-lessons.md', 3000), ('proposals.md', 3000), (vault / 'inbox.md', 4000), (vault / 'lessons.md', 3000)):
        path = extra if isinstance(extra, Path) else base / extra
        if isinstance(extra, Path) and not (vault / 'Home.md').is_file():
            continue
        if path.is_file() and (isinstance(extra, Path) or not path.is_symlink()):
            text = path.read_text(encoding='utf-8', errors='replace').strip()
            if text:
                notes.append(f'## {path.name}\n{text[:limit]}')
    return files, notes


def pick_areas(history, count=None):
    limit = CONFIG.get('areas_per_run', 2) if count is None else count
    return sorted(CONFIG['areas'], key=lambda area: (history.get(area, ''), CONFIG['areas'].index(area)))[:limit]


# ---------------------------------------------------------------- judges

def run_tests(repo):
    root = plugin_root(repo)
    doctor_cmd = [sys.executable, 'scripts/doctor.py'] + (['--no-hindsight'] if os.environ.get('CI') else [])
    for command in ([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'], doctor_cmd):
        done = run(command, cwd=root, check=False, timeout=900)
        if done.returncode:
            raise Rejected(f'{command[-1]} failed: {(done.stdout + done.stderr)[-600:]}')
    if shutil.which('gitleaks'):
        done = run(['gitleaks', 'dir', str(root / 'skills'), '--no-banner', '--redact'], check=False, timeout=300)
        if done.returncode:
            raise Rejected('gitleaks found something that looks like a secret')


def evaluate(repo, folder):
    """Behaviour cases through `claude plugin eval`; never published."""
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / 'eval.json'
    run([shutil.which('claude') or 'claude', 'plugin', 'eval', str(plugin_root(repo)), '--trust-plugin', '--no-publish',
         '--ablation', 'none', '--runs', str(CONFIG['eval_runs']), '--model', CONFIG['models']['eval'],
         '--max-cost-usd', str(CONFIG['budgets']['eval']), '--threshold', '0', '--json', str(out),
         '--output-dir', str(folder / 'output')], timeout=3600, check=False)
    if not out.is_file():
        raise RuntimeError('plugin eval wrote no result')
    data = json.loads(out.read_text(encoding='utf-8'))
    if data.get('partial') or not data.get('cases'):
        raise RuntimeError('plugin eval did not finish every case')
    return {case['name']: case['aggregates']['score'] for case in data['cases']}


def _finite_num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _nonneg_num(value):
    return _finite_num(value) and value >= 0


def eval_efficiency(folder):
    """Read total costUsd and mean turns per arm from eval.json (returns {} if absent/malformed)."""
    path = Path(folder) / 'eval.json'
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    if _nonneg_num(data.get('costUsd')):
        out['cost_usd'] = float(data['costUsd'])
    turns = []
    cases = data.get('cases')
    if isinstance(cases, list):
        for case in cases:
            if not isinstance(case, dict):
                continue
            arms_obj = case.get('arms')
            arms = arms_obj.get('with') if isinstance(arms_obj, dict) else None
            if not isinstance(arms, list):
                continue
            for arm in arms:
                if isinstance(arm, dict) and _nonneg_num(arm.get('turns')):
                    turns.append(float(arm['turns']))
    if turns:
        out['mean_turns'] = sum(turns) / len(turns)
    return out


def format_efficiency_delta(before_eff, after_eff):
    """Format observed eval cost and turn deltas for ship logs."""
    if not before_eff or not after_eff:
        return ''
    parts = []
    b_cost, a_cost = before_eff.get('cost_usd'), after_eff.get('cost_usd')
    if _finite_num(b_cost) and _finite_num(a_cost):
        parts.append(f'cost ${b_cost:.3f}->${a_cost:.3f}')
    b_turns, a_turns = before_eff.get('mean_turns'), after_eff.get('mean_turns')
    if _finite_num(b_turns) and _finite_num(a_turns):
        parts.append(f'turns {b_turns:.1f}->{a_turns:.1f}')
    return f' (eval {", ".join(parts)})' if parts else ''


def compare(before, after):
    worse = [f'{name}: {before[name]:.2f} -> {after.get(name, 0):.2f}' for name in before
             if after.get(name, 0) < before[name] - CONFIG['eval_tolerance']]
    if sum(after.values()) < sum(before.values()) - CONFIG['eval_tolerance']:
        worse.append(f'total: {sum(before.values()):.2f} -> {sum(after.values()):.2f}')
    return worse


def compare_efficiency(before_eff, after_eff, before_scores, after_scores):
    """Reject large cost or turn spikes when mean per-case accuracy did not improve."""
    if not before_eff or not after_eff:
        return []
    tol = float(CONFIG.get('eval_cost_tolerance', 0.35))
    case_count = max(1, len(before_scores))
    mean_gain = (sum(after_scores.values()) - sum(before_scores.values())) / case_count
    if round(mean_gain, 6) > 0.05:
        return []
    worse = []
    b_cost, a_cost = before_eff.get('cost_usd'), after_eff.get('cost_usd')
    if _finite_num(b_cost) and _finite_num(a_cost) and b_cost > 0 and a_cost > b_cost * (1.0 + tol):
        pct = (a_cost / b_cost - 1.0) * 100.0
        worse.append(f'cost: ${b_cost:.3f} -> ${a_cost:.3f} (+{pct:.0f}% with no score gain)')
    b_turns, a_turns = before_eff.get('mean_turns'), after_eff.get('mean_turns')
    if _finite_num(b_turns) and _finite_num(a_turns) and b_turns > 0 and a_turns > b_turns * (1.0 + tol):
        pct = (a_turns / b_turns - 1.0) * 100.0
        worse.append(f'turns: {b_turns:.1f} -> {a_turns:.1f} (+{pct:.0f}% with no score gain)')
    return worse


def review(repo, findings):
    git(repo, 'add', '-A', '-N')
    diff = git(repo, 'diff', 'HEAD')
    verdict = claude(prompt('reviewer') + '\n\n<findings>\n' + json.dumps(findings, indent=1) +
                     '\n</findings>\n\n<diff>\n' + diff[:120000] + '\n</diff>\n', plugin_root(repo),
                     model=CONFIG['models']['reviewer'], tools='Read,Glob,Grep',
                     budget=CONFIG['budgets']['reviewer'], schema=VERDICT_SCHEMA)
    if len(diff) > 120000:
        raise Rejected('change is too large to review in one pass')
    if verdict.get('verdict') != 'approve':
        raise Rejected('reviewer rejected: ' + '; '.join(verdict.get('reasons', []))[:900])
    return verdict


def ratchet_gate(work, folder, why):
    """Kernel edits must earn their place on the golden tasks and stay inside the always-on budget."""
    touched = [path for _, path in changes(work)]
    if not any(path == 'CORE.md' or path.startswith('agents/') for path in touched):
        return
    sys.path.insert(0, str(PLUGIN / 'scripts'))
    import ratchet  # noqa: E402
    kernel = folder / 'candidate-kernel.md'
    kernel.write_text(ratchet.build_kernel(Path(work) / 'CORE.md', ratchet.vault_root() / 'rules' / 'owner.md'), encoding='utf-8')
    base = ratchet.run_suite(ratchet.KERNEL, 'vault', folder / 'ratchet-base', trials=2)
    cand = ratchet.run_suite(kernel, 'vault', folder / 'ratchet-cand', trials=2)
    verdict = ratchet.compare(base, cand)
    ratchet.log(verdict, why, 'evolve CORE.md')
    if not verdict['keep']:
        raise Rejected('ratchet: ' + '; '.join(verdict['reasons']))


# ---------------------------------------------------------------- ship

def bump(repo):
    root = plugin_root(repo)
    files = [
        root / 'plugin.json',
        root / '.claude-plugin' / 'plugin.json',
        root / '.codex-plugin' / 'plugin.json',
        root / '.claude-plugin' / 'marketplace.json',
        root / 'sidecars' / 'fleet_pane' / 'package.json',
        root / 'frontend' / 'package.json',
    ]
    current = json.loads(files[0].read_text(encoding='utf-8'))['version']
    major, minor, patch = current.split('.')
    new = f'{major}.{minor}.{int(patch) + 1}'
    for path in files:
        if path.is_file():
            path.write_text(path.read_text(encoding='utf-8').replace(f'"version": "{current}"', f'"version": "{new}"'), encoding='utf-8')
    return new


def same_tree(left, right):
    def listing(root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in Path(root).rglob('*.md') if p.is_file()}
    return Path(right).is_dir() and listing(left) == listing(right)


def refresh_apps(version, folder):
    """Re-register the plugin everywhere and prove each copy matches the source."""
    run([sys.executable, str(PLUGIN / 'scripts' / 'install.py'), '--apps', APPS,
         '--backup-dir', str(folder / f'install-{version}')], timeout=900)
    home = Path.home()
    codex = Path(os.environ.get('CODEX_HOME') or home / '.codex')
    copies = {
        'codex': codex / 'plugins' / 'cache' / 'fleet-local' / 'fleet' / version / 'skills',
        'antigravity': home / '.gemini' / 'config' / 'plugins' / 'fleet' / 'skills',
    }
    installed = {'codex': shutil.which('codex') or (codex / 'plugins' / 'cache' / 'fleet-local').is_dir(),
                 'antigravity': shutil.which('agy') or copies['antigravity'].parent.is_dir()}
    stale = [app for app, path in copies.items() if installed[app] and not same_tree(PLUGIN / 'skills', path)]
    rules = home / '.agents' / 'AGENTS.md'
    opencode = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config') / 'opencode'
    if shutil.which('opencode') or (opencode / 'skills').is_dir():
        links = [(opencode / 'skills' / s.name, s) for s in (PLUGIN / 'skills').iterdir() if (s / 'SKILL.md').is_file()]
        if any(link.resolve() != source.resolve() for link, source in [*links, (opencode / 'AGENTS.md', rules)]):
            stale.append('opencode')
    if (PLUGIN / 'CORE.md').read_text(encoding='utf-8').rstrip('\n') not in rules.read_text(encoding='utf-8'):
        stale.append('shared rules')
    if stale:
        raise RuntimeError('these copies did not update: ' + ', '.join(stale))


def current_version():
    return json.loads((PLUGIN / 'plugin.json').read_text(encoding='utf-8'))['version']


def ship(work, branch, message, folder):
    version = bump(work)
    run_tests(work)
    git(work, 'add', '-A')
    git(work, 'commit', '-q', '-m', f'evolve: {message} (v{version})')
    if git(REPO, 'status', '--porcelain').strip():
        raise RuntimeError('main checkout changed during the run; not merging')
    git(REPO, 'merge', '-q', '--ff-only', branch)
    commit = git(REPO, 'rev-parse', 'HEAD').strip()
    try:
        refresh_apps(version, folder)
    except Exception:
        rollback(commit, folder)
        raise
    return version, commit


def rollback(commit, folder):
    """Undo one shipped change with a new commit and a higher version, then refresh the apps."""
    git(REPO, 'revert', '--no-commit', commit)
    manifests = ['plugin.json', '.claude-plugin/plugin.json', '.codex-plugin/plugin.json', '.claude-plugin/marketplace.json',
                 'sidecars/fleet_pane/package.json', 'frontend/package.json']
    git(REPO, 'checkout', 'HEAD', '--', *manifests)
    version = bump(REPO)
    git(REPO, 'add', '-A')
    git(REPO, 'commit', '-q', '-m', f'evolve: roll back {commit[:8]} (v{version})')
    refresh_apps(version, folder)
    return version


# ---------------------------------------------------------------- run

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


def scratch():
    base = os.environ.get('HARNESS_SCRATCH')
    if base:
        return Path(base)
    work = Path.home() / 'Work' / 'scratch'
    return (work if work.is_dir() else state_dir()) / 'harness-evolve'


def load(home):
    try:
        return json.loads((home / 'state.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'failures': 0, 'areas': {}, 'shipped': []}


def record(home, state, outcome, detail):
    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
    with (home / 'log.md').open('a', encoding='utf-8') as log:
        log.write(f'- {stamp} {outcome}: {" ".join(detail.split())[:900]}\n')
    state['failures'] = state['failures'] + 1 if outcome == 'FAILED' else 0
    (home / 'state.json').write_text(json.dumps(state, indent=2) + '\n', encoding='utf-8')
    print(f'{outcome}: {detail}')
    if state['failures'] >= 2 and shutil.which('notify-send'):
        run(['notify-send', 'Harness self-improvement is failing', f'{state["failures"]} runs in a row. Log: {home / "log.md"}'], check=False)


def acknowledge(signals):
    for item in signals.get('releases', []):
        if item.get('source_id') and item.get('sha256'):
            run([sys.executable, str(PLUGIN / 'harness.py'), 'research', 'acknowledge',
                 '--source-id', item['source_id'], '--sha256', item['sha256']], check=False)


def propose(work, state, folder):
    """Scout, then editor. Returns (findings, summary, signals, lesson files)."""
    signals = collect(state)
    areas = pick_areas(state['areas'])
    methods = (plugin_root(work) / 'skills' / 'memory-and-improvement' / 'references' / 'methods.md').read_text(encoding='utf-8')
    empty = folder / 'scout'
    empty.mkdir()
    denied = {'scout': [], 'editor': []}
    scout = claude(prompt('scout') + f'\n\nAreas this run: {", ".join(areas)}\n\n<current-methods>\n{methods}\n</current-methods>\n'
                   f'\n<public-signals>\n{json.dumps(signals)[:30000]}\n</public-signals>\n', empty,
                   model=CONFIG['models']['scout'], tools='WebSearch,WebFetch',
                   budget=CONFIG['budgets']['scout'], schema=FINDINGS_SCHEMA, denied=denied['scout'])
    findings = [f for f in scout.get('findings', []) if str(f.get('url', '')).startswith('https://')]
    (folder / 'findings.json').write_text(json.dumps(findings, indent=2), encoding='utf-8')
    files, notes = lessons()
    size, cap = editable_bytes(work), CONFIG['size_cap']
    summary = claude(prompt('editor') + f'\n\nAreas this run: {", ".join(areas)}\nSize now {size} bytes, cap {cap}.\n'
                     f'\n<findings>\n{json.dumps(findings, indent=1)}\n</findings>\n'
                     f'\n<lessons>\n{json.dumps(notes, indent=1)}\n</lessons>\n', plugin_root(work),
                     model=CONFIG['models']['editor'], tools='Read,Glob,Grep,Edit,Write',
                     budget=CONFIG['budgets']['editor'], mode='acceptEdits', denied=denied['editor'])
    (folder / 'denied.json').write_text(json.dumps(denied), encoding='utf-8')
    if {'Edit', 'Write'} & set(denied['editor']):
        raise RuntimeError('the editor was refused a write, so its result cannot be trusted')
    now = datetime.now(timezone.utc).isoformat()
    state['areas'].update({area: now for area in areas})
    return findings, summary, signals, files


def evolve(candidate=None, why=None):
    home = state_dir() / 'evolve'
    with locked(home):
        state = load(home)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
        folder = home / 'runs' / stamp
        folder.mkdir(parents=True)
        work, branch = scratch() / stamp, f'evolve/{stamp}'
        outcome, detail = 'FAILED', 'stopped before finishing'
        try:
            if git(REPO, 'status', '--porcelain').strip() or git(REPO, 'branch', '--show-current').strip() != 'main':
                raise RuntimeError(f'{REPO} must be clean and on main')
            refresh_apps(current_version(), folder)
            work.parent.mkdir(parents=True, exist_ok=True)
            git(REPO, 'worktree', 'add', '-q', '-b', branch, str(work))
            findings, signals, files = [], {}, []
            if candidate:
                git(work, 'apply', str(Path(candidate).resolve()))
                summary = why or f'candidate patch {Path(candidate).name}'
                if why:
                    findings = [{'area': 'candidate', 'claim': why, 'url': '', 'suggestion': 'see diff'}]
            else:
                findings, summary, signals, files = propose(work, state, folder)
            if not changes(work):
                outcome, detail = 'NO CHANGE', f'{len(findings)} findings. {summary}'
            else:
                problems = gate(work, findings, CONFIG['size_cap'])
                if problems:
                    raise Rejected('gate: ' + '; '.join(problems))
                run_tests(work)
                ratchet_gate(work, folder, why or summary)
                before_scores = evaluate(REPO, folder / 'before')
                after_scores = evaluate(work, folder / 'after')
                worse = compare(before_scores, after_scores)
                if worse:
                    raise Rejected('behaviour got worse: ' + '; '.join(worse))
                before_eff = eval_efficiency(folder / 'before')
                after_eff = eval_efficiency(folder / 'after')
                eff_worse = compare_efficiency(before_eff, after_eff, before_scores, after_scores)
                if eff_worse:
                    raise Rejected('efficiency got worse: ' + '; '.join(eff_worse))
                review(work, findings)
                tidy(work)
                problems = gate(work, findings, CONFIG['size_cap'])
                if problems:
                    raise Rejected('gate after review: ' + '; '.join(problems))
                git(work, 'reset', '-q')
                version, commit = ship(work, branch, ' '.join(summary.split())[:70] or 'update', folder)
                state['shipped'] = (state['shipped'] + [commit])[-20:]
                eff_note = format_efficiency_delta(before_eff, after_eff)
                outcome, detail = 'SHIPPED', f'v{version} {commit[:8]}{eff_note}: {summary}'
            acknowledge(signals)
            done = state_dir() / 'lessons' / 'read'
            for file in files:
                done.mkdir(exist_ok=True)
                file.replace(done / f'{stamp}-{file.name}')
        except Rejected as reason:
            outcome, detail = 'REJECTED', str(reason)
        except Exception as error:
            outcome, detail = 'FAILED', f'{type(error).__name__}: {error}'
        finally:
            if work.exists():
                run(['git', '-C', str(work), 'add', '-A', '-N'], check=False)
                diff = run(['git', '-C', str(work), 'diff', 'HEAD'], check=False).stdout
                if diff:
                    (folder / 'candidate.diff').write_text(diff, encoding='utf-8')
                run(['git', '-C', str(REPO), 'worktree', 'remove', '--force', str(work)], check=False)
                run(['git', '-C', str(REPO), 'branch', '-D', branch], check=False)
            record(home, state, outcome, detail)
        return 1 if outcome == 'FAILED' else 0


# ---------------------------------------------------------------- timer

def install_timer(dry_run=False):
    units = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'systemd' / 'user'
    path = f'{Path.home()}/.local/bin:/usr/local/bin:/usr/bin'
    files = {
        'harness-evolve.service': (
            '[Unit]\nDescription=Harness self-improvement run\nAfter=network-online.target\n\n'
            f'[Service]\nType=oneshot\nEnvironment=PATH={path}\n'
            f'ExecStart={sys.executable} {Path(__file__).resolve()} run\nTimeoutStartSec=3h\n'),
        'harness-evolve.timer': (
            '[Unit]\nDescription=Harness self-improvement every three days\n\n'
            '[Timer]\nOnCalendar=*-*-01/3 04:00\nPersistent=true\nRandomizedDelaySec=30m\n\n'
            '[Install]\nWantedBy=timers.target\n'),
    }
    for name, text in files.items():
        print(('would write ' if dry_run else 'write ') + str(units / name))
        if not dry_run:
            units.mkdir(parents=True, exist_ok=True)
            (units / name).write_text(text, encoding='utf-8')
    if not dry_run:
        run(['systemctl', '--user', 'daemon-reload'])
        run(['systemctl', '--user', 'enable', '--now', 'harness-evolve.timer'])
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    runner = commands.add_parser('run', help='One improvement run')
    runner.add_argument('--candidate', help='Judge this patch instead of asking the scout and editor')
    runner.add_argument('--why', help='With --candidate: the evidence for it, shown to the reviewer')
    commands.add_parser('status', help='Show recent runs')
    commands.add_parser('rollback', help='Undo the last shipped change')
    timer = commands.add_parser('install-timer', help='Run every three days from systemd')
    timer.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    home = state_dir() / 'evolve'
    if args.command == 'run':
        return evolve(args.candidate, args.why)
    if args.command == 'install-timer':
        return install_timer(args.dry_run)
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
