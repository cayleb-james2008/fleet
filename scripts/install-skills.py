#!/usr/bin/env python3
"""Install a self-contained project copy without replacing existing files."""
import argparse
import json
from pathlib import Path
import shutil
import sys

root = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--project', required=True, type=Path, help='Existing project directory')
parser.add_argument('--dry-run', action='store_true')
parser.add_argument('--opencode', action='store_true', help='Create project-level OpenCode configuration if absent')
args = parser.parse_args()
project = args.project.resolve()
if not project.is_dir():
    parser.error('project must be an existing directory')
agents = project / '.agents'
base = agents / 'skills'
runtime = agents / 'fleet'
config_dir = project / '.opencode'
config = config_dir / 'opencode.json'
for directory in (agents, base, config_dir if args.opencode else agents):
    if directory.is_symlink():
        parser.error('refusing a symlinked installation directory')
skills = sorted(path for path in (root / 'skills').iterdir() if path.is_dir() and (path / 'SKILL.md').is_file())
targets = [runtime, *(base / item.name for item in skills)]
if args.opencode:
    # Do not mask or merge an existing host configuration without a deliberate decision.
    targets.extend([project / 'opencode.json', project / 'opencode.jsonc', config, config_dir / 'opencode.jsonc'])
conflicts = [item for item in targets if item.exists() or item.is_symlink()]
if conflicts:
    print('No changes made; existing paths:', file=sys.stderr)
    for path in conflicts:
        print(path, file=sys.stderr)
    sys.exit(1)
for item in targets[:1 + len(skills)]:
    print(('Would install ' if args.dry_run else 'Installing ') + str(item))
if args.opencode:
    print(('Would configure ' if args.dry_run else 'Configuring ') + str(config))
if args.dry_run:
    raise SystemExit(0)
installed = []
try:
    agents.mkdir(parents=True, exist_ok=True)
    base.mkdir(parents=True, exist_ok=True)
    runtime.mkdir()  # Exclusive creation; a failed copy is ours to remove.
    installed.append(runtime)
    shutil.copytree(
        root,
        runtime,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.git', 'node_modules', 'frontend', 'docs', 'dist-live-web'),
    )
    for skill in skills:
        dest = base / skill.name
        dest.mkdir()
        installed.append(dest)
        shutil.copytree(skill, dest, symlinks=False, dirs_exist_ok=True)
    if args.opencode:
        config_dir.mkdir(parents=True, exist_ok=True)
        document = {'$schema': 'https://opencode.ai/config.json', 'mcp': {'servers': {
            'fleet': {'type': 'local', 'command': [sys.executable, str(runtime / 'harness.py'), 'mcp']}
        }}}
        # Exclusive creation also protects against another process creating the config.
        with config.open('x', encoding='utf-8') as stream:
            installed.append(config)
            json.dump(document, stream, indent=2)
            stream.write('\n')
except Exception:
    for path in reversed(installed):
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    raise
