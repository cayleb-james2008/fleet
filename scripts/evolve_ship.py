"""The judges and the landing: tests, cold review, the golden tasks, then version, merge, app refresh and roll back."""
import json
import os
from pathlib import Path
import re
import shutil
import sys

from evolve_agents import OutOfAllowance, _agent_once, prompt, reviewer_models
from evolve_gate import CONFIG, PLUGIN, REPO, Rejected, changes, git, plugin_root, run

APPS = 'claude,codex,antigravity,opencode'
VERDICT_SCHEMA = {'type': 'object', 'required': ['verdict', 'reasons'], 'properties': {
    'verdict': {'enum': ['approve', 'reject']},
    'reasons': {'type': 'array', 'maxItems': 10, 'items': {'type': 'string', 'maxLength': 400}},
    'merge_danger': {'type': 'object', 'properties': {
        'door_type': {'enum': ['1-way', '2-way']},
        'blast_radius': {'enum': ['small', 'medium', 'large']},
    }},
    'axes': {'type': 'object', 'properties': {
        'spec': {'enum': ['pass', 'fail', 'skip']},
        'standards': {'enum': ['pass', 'fail', 'skip']},
        'security': {'enum': ['pass', 'fail', 'skip']},
    }},
}}
_HIGH_STAKES_SECURITY_RE = re.compile(
    r'\b(?:agent-security|auth|secret|token|credential|password|permissions|sandbox|denylist|guard\w*\.py|install\.py|mcp_server\.py|registry|shell\s*=\s*True)\b',
    re.I,
)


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


def classify_merge_danger(diff_text: str) -> dict:
    """Classify diff Merge Danger (1-way vs 2-way door, blast radius, review depth)."""
    scripts_dir = str(PLUGIN / 'scripts')
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import merge_danger  # noqa: E402
    return merge_danger.classify_merge_danger(diff_text)


def review(repo, findings, editor_model=None):
    """Run cold 2-axis (+ conditional security) review across configured reviewer models."""
    git(repo, 'add', '-A', '-N')
    diff = git(repo, 'diff', 'HEAD')
    if len(diff) > 120000:
        raise Rejected('change is too large to review in one pass')
    danger = classify_merge_danger(diff)
    needs_security = danger.get('door_type') == '1-way' or bool(_HIGH_STAKES_SECURITY_RE.search(diff))
    axes = ['spec', 'standards', 'security'] if needs_security else ['spec', 'standards']
    message = (prompt('reviewer') + '\n\n<merge-danger>\n' + json.dumps(danger, indent=1) +
               '\n</merge-danger>\n\n<review-axes>\n' + ', '.join(axes) +
               '\n</review-axes>\n\n<findings>\n' + json.dumps(findings, indent=1) +
               '\n</findings>\n\n<diff>\n' + diff + '\n</diff>\n')
    models = reviewer_models(editor_model)
    needed = min(2, len(models))
    approvals, missing = [], []
    for model in models:
        label = model or 'session-default'
        try:
            verdict = _agent_once(message, plugin_root(repo), role='reviewer', model=model, schema=VERDICT_SCHEMA, refusals=None)
        except OutOfAllowance:
            missing.append(label)
            continue
        axes_verdicts = verdict.get('axes') if isinstance(verdict.get('axes'), dict) else {}
        failed_axes = [ax for ax in ('spec', 'standards', 'security') if axes_verdicts.get(ax) == 'fail']
        if verdict.get('verdict') != 'approve' or failed_axes:
            detail = '; '.join(verdict.get('reasons', []))
            if failed_axes and verdict.get('verdict') == 'approve':
                detail = f"inconsistent verdict (failed axes: {', '.join(failed_axes)})" + (f": {detail}" if detail else '')
            raise Rejected(f'reviewer {label} rejected: ' + detail[:900])
        approvals.append(label)
        if len(approvals) >= needed:
            break
    if len(approvals) < needed:
        raise Rejected(f'a change needs approval from {needed} reviewer(s); out of allowance: ' + ', '.join(missing))
    return approvals


def ratchet_gate(work, folder, why):
    """Kernel, agent, and skill edits must earn their place on the golden tasks and stay inside the always-on budget."""
    touched = [path for _, path in changes(work)]
    touches_kernel = any(path == 'CORE.md' or path.startswith('agents/') for path in touched)
    touches_skills = any(path.startswith('skills/') for path in touched)
    score_skills = CONFIG.get('score_skills', True)
    if not touches_kernel and not (touches_skills and score_skills):
        return
    sys.path.insert(0, str(PLUGIN / 'scripts'))
    import ratchet  # noqa: E402
    kernel = folder / 'candidate-kernel.md'
    kernel.write_text(ratchet.build_kernel(Path(work) / 'CORE.md', ratchet.vault_root() / 'rules' / 'owner.md'), encoding='utf-8')
    cand_skills = plugin_root(work) / 'skills' if (touches_skills and score_skills and (plugin_root(work) / 'skills').is_dir()) else None
    base_skills = PLUGIN / 'skills' if (cand_skills is not None and (PLUGIN / 'skills').is_dir()) else None
    env_holdout = os.environ.get('FLEET_HOLDOUT_EVALS')
    if env_holdout:
        holdout_cand = Path(env_holdout).expanduser()
        holdout_dir = holdout_cand if holdout_cand.is_dir() else None
    else:
        holdout_cand = ratchet.vault_root() / 'holdout-evals'
        holdout_dir = holdout_cand if holdout_cand.is_dir() else None
    base_kwargs = {'trials': 2, 'skills_dir': base_skills}
    cand_kwargs = {'trials': 2, 'skills_dir': cand_skills}
    if holdout_dir is not None:
        base_kwargs['holdout_dir'] = holdout_dir
        cand_kwargs['holdout_dir'] = holdout_dir
    base = ratchet.run_suite(ratchet.KERNEL, 'vault', folder / 'ratchet-base', **base_kwargs)
    cand = ratchet.run_suite(kernel, 'vault', folder / 'ratchet-cand', **cand_kwargs)
    verdict = ratchet.compare(base, cand)
    what = 'evolve ' + ('CORE.md + skills' if (touches_kernel and touches_skills) else 'skills' if touches_skills else 'CORE.md')
    ratchet.log(verdict, why, what)
    if not verdict['keep']:
        raise Rejected('ratchet: ' + '; '.join(verdict['reasons']))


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


def checkout_ready():
    """The Fleet checkout can take a change now: clean and on main."""
    return not git(REPO, 'status', '--porcelain').strip() and git(REPO, 'branch', '--show-current').strip() == 'main'


def land(branch, version, folder):
    """Fast-forward main to a branch that passed every gate, then refresh the apps; roll back if an app fails to take it."""
    git(REPO, 'merge', '-q', '--ff-only', branch)
    commit = git(REPO, 'rev-parse', 'HEAD').strip()
    try:
        refresh_apps(version, folder)
    except Exception:
        rollback(commit, folder)
        raise
    return commit


def ship(work, branch, message, folder, base):
    """Commit and land a change that passed every gate. When the Fleet checkout is busy or main moved during the run,
    nothing is committed: the caller saves the change, and the next run judges it again, in full, on the newest main."""
    def free():
        return checkout_ready() and git(REPO, 'rev-parse', 'main').strip() == base
    if not free():
        return None, None
    version = bump(work)
    run_tests(work)
    git(work, 'add', '-A')
    git(work, 'commit', '-q', '-m', f'evolve: {message} (v{version})')
    if not free():
        return None, None
    return version, land(branch, version, folder)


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
