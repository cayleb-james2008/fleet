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

root = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--no-hindsight', action='store_true', help='Skip live Hindsight reachability check')
args = parser.parse_args()

errors = []
if sys.version_info < (3, 10):
    errors.append('Python 3.10 or later is required')
version = json.loads((root / 'plugin.json').read_text())['version']
for manifest in ('plugin.json', '.codex-plugin/plugin.json', '.claude-plugin/plugin.json'):
    try:
        doc = json.loads((root / manifest).read_text())
        assert doc['name'] == 'fleet' and doc['version'] == version
        print('OK', manifest)
    except (OSError, ValueError, KeyError, AssertionError) as exc:
        errors.append(f'{manifest}: {exc}')
for skill in sorted((root / 'skills').iterdir()):
    if not skill.is_dir():
        continue
    try:
        content = (skill / 'SKILL.md').read_text()
        header = re.match(r'^---\nname: ' + re.escape(skill.name) + r'\ndescription: .+\n---\n', content)
        assert header, 'frontmatter'
        # Antigravity loads only the first 24000 bytes of a skill body.
        assert len(content[header.end():].encode()) <= 24000, 'body over 24000 bytes'
        print('OK', skill.name)
    except (OSError, AssertionError) as exc:
        errors.append(f'{skill.name}: {exc}')
required_paths = (
    'CORE.md',
    'INSTALL.md',
    'harness.py',
    'harness_runtime/research.py',
    'harness_runtime/registry.py',
    'harness_runtime/hindsight.py',
    'harness_runtime/mcp_server.py',
    'harness_runtime/registry_http.py',
    'harness_runtime/maintenance.py',
    'scripts/install.py',
    'scripts/status.py',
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
for host in ('claude', 'codex', 'agy', 'opencode'):
    print(host + ':', 'available' if shutil.which(host) else 'not found')
# Optional tools some skill checks call. Missing ones are reported, never a failure.
for tool in ('node', 'npx', 'gh', 'gh-hygiene', 'gitleaks', 'actionlint', 'graphify', 'harness-radar'):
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
sys.exit(bool(errors))
