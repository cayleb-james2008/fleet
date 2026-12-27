#!/usr/bin/env python3
"""Inspect this package and report available host commands without changing them."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

PLUGIN = Path(__file__).resolve().parent.parent
if str(PLUGIN) not in sys.path:
    sys.path.insert(0, str(PLUGIN))
from harness_runtime.core import CORE_LIMIT, EDITABLE_RE  # noqa: E402

BODY_LIMIT = 24000
# Every session reads every description, matched or not.
DESCRIPTION_LIMIT = 500


def skill_problem(skill: Path) -> str:
    """What is wrong with one Fleet skill folder's SKILL.md, or ''."""
    try:
        content = (skill / 'SKILL.md').read_text(encoding='utf-8')
        header = re.match(r'^---\nname: ' + re.escape(skill.name) + r'\ndescription: (.+)\n---\n', content)
        assert header, 'frontmatter'
        assert len(header.group(1)) <= DESCRIPTION_LIMIT, f'description over {DESCRIPTION_LIMIT} characters'
        # Antigravity loads only the first 24000 bytes of a skill body.
        assert len(content[header.end():].encode()) <= BODY_LIMIT, f'body over {BODY_LIMIT} bytes'
    except (OSError, AssertionError) as exc:
        return str(exc)
    return ''


def check_budgets(root: Path) -> list[str]:
    """Check always-on CORE.md and editable prose budgets with actionable fix diagnostics."""
    errs = []
    core = root / 'CORE.md'
    if core.is_file():
        size = core.stat().st_size
        if size > CORE_LIMIT:
            errs.append(
                f'CORE.md: {size} bytes > {CORE_LIMIT} limit — move detail into an on-demand skill or encode rules in checks'
            )
    cfg_path = root / 'evolve' / 'config.json'
    if cfg_path.is_file():
        try:
            doc = json.loads(cfg_path.read_text(encoding='utf-8'))
            raw_cap = doc.get('size_cap', 0) if isinstance(doc, dict) else 0
            cap = int(raw_cap) if isinstance(raw_cap, (int, float)) and not isinstance(raw_cap, bool) else 0
        except (OSError, ValueError, TypeError, AttributeError):
            cap = 0
        if cap > 0:
            total = sum(
                p.stat().st_size
                for p in root.rglob('*.md')
                if p.is_file() and EDITABLE_RE.match(p.relative_to(root).as_posix())
            )
            if total > cap:
                errs.append(
                    f'editable prose: {total} bytes exceeds evolve size_cap ({cap}) — prune stale/enforceable prose or update evolve/config.json'
                )
    return errs


def main(argv=None) -> int:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-hindsight', action='store_true', help='Skip live Hindsight reachability check')
    args = parser.parse_args(argv)

    errors = []
    if sys.version_info < (3, 10):
        errors.append('Python 3.10 or later is required')
    version = json.loads((root / 'plugin.json').read_text(encoding='utf-8'))['version']
    for manifest in ('plugin.json', '.codex-plugin/plugin.json', '.claude-plugin/plugin.json'):
        try:
            doc = json.loads((root / manifest).read_text(encoding='utf-8'))
            assert doc['name'] == 'fleet' and doc['version'] == version
            print('OK', manifest)
        except (OSError, ValueError, KeyError, AssertionError) as exc:
            errors.append(f'{manifest}: {exc}')
    for skill in sorted((root / 'skills').iterdir()):
        if not skill.is_dir():
            continue
        problem = skill_problem(skill)
        if problem:
            errors.append(f'{skill.name}: {problem}')
        else:
            print('OK', skill.name)
    required_paths = (
        'CORE.md',
        'INSTALL.md',
        'harness.py',
        'harness_runtime/research.py',
        'harness_runtime/registry.py',
        'harness_runtime/hindsight.py',
        'harness_runtime/mcp_server.py',
        'harness_runtime/maintenance.py',
        'scripts/install.py',
        'scripts/install_stolos.py',
        'scripts/status.py',
        'scripts/status_checks.py',
        'scripts/env_audit.py',
        'scripts/swarm_upstream.py',
        'scripts/research-reviewer.py',
        'scripts/decisions_hook.py',
        'scripts/stop_gate.py',
        'hooks.json',
        'hooks/hooks.json',
        'hooks/opencode-fleet.ts',
        'sidecars/fleet_pane/main.mjs',
        'sidecars/fleet_pane/swarm_upstream_baseline.json',
        'agents/architect.md',
        'agents/verifier.md',
        'mcp.json',
        'mcp_config.json',
        '.mcp.json',
    )
    for path in required_paths:
        if not (root / path).is_file():
            errors.append(f'{path}: missing')
        else:
            print('OK', path)
    budget_errors = check_budgets(root)
    if budget_errors:
        errors.extend(budget_errors)
    else:
        print('OK prose budgets')
    for host in ('claude', 'codex', 'agy', 'opencode'):
        print(host + ':', 'available' if shutil.which(host) else 'not found')
    # Optional tools some skill checks call. Missing ones are reported, never a failure.
    for tool in ('node', 'npx', 'gh', 'gh-hygiene', 'gitleaks', 'actionlint', 'graphify', 'harness-radar', 'fleet-ide'):
        print('optional ' + tool + ':', 'available' if shutil.which(tool) else 'not found (report that gate as not run)')
    packs = Path(os.environ.get('HARNESS_PACKS') or Path.home() / '.skill-library')
    print('optional packs:', 'available' if packs.is_dir() else 'not found (report pack gates as not run)')
    if args.no_hindsight or os.environ.get('CI') == 'true':
        print('Hindsight: skipped (--no-hindsight / CI)')
    else:
        setup = subprocess.run([sys.executable, str(root / 'scripts' / 'hindsight_setup.py'), '--check'], capture_output=True, text=True)
        print(setup.stdout.strip() or 'Hindsight: not checked')
        if setup.returncode:
            errors.append('Hindsight: not reachable; run scripts/hindsight_setup.py')
    for error in errors:
        print('ERROR', error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
