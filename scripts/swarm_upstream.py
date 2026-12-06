#!/usr/bin/env python3
"""Check Antigravity's built-in Swarm sidecar for upstream changes relative to Fleet's baseline."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASELINE = ROOT / 'sidecars' / 'fleet_pane' / 'swarm_upstream_baseline.json'
TRACKED_EXTS = {'.mjs', '.js', '.css', '.html', '.json', '.md'}
API_ROUTE_RE = re.compile(r"""app\.api\(\s*['"](/[^'"]+)['"]""")
README_HEADING_RE = re.compile(r'^(#{2,3})\s+(.+?)\s*$', re.M)


def default_swarm_dir():
    env_dir = os.environ.get('ANTIGRAVITY_BUILTIN_SWARM_DIR', '').strip()
    if env_dir:
        return Path(env_dir).expanduser()
    return Path.home() / '.gemini' / 'antigravity' / 'builtin' / 'plugins' / 'swarm' / 'sidecars' / 'swarm_board'


def collect_fingerprint(swarm_dir: Path):
    if not swarm_dir.is_dir():
        return None
    files = {}
    for entry in sorted(swarm_dir.iterdir()):
        if not entry.is_file() or entry.is_symlink():
            continue
        if entry.suffix.lower() not in TRACKED_EXTS or entry.name == 'package-lock.json':
            continue
        digest = hashlib.sha256(entry.read_bytes()).hexdigest()
        files[entry.name] = digest

    routes = []
    main_mjs = swarm_dir / 'main.mjs'
    if main_mjs.is_file():
        text = main_mjs.read_text(encoding='utf-8', errors='replace')
        routes = sorted(set(API_ROUTE_RE.findall(text)))

    env_flags = []
    sidecar_json = swarm_dir / 'sidecar.json'
    if sidecar_json.is_file():
        try:
            doc = json.loads(sidecar_json.read_text(encoding='utf-8'))
            env_map = doc.get('env') if isinstance(doc, dict) else None
            if isinstance(env_map, dict):
                env_flags = sorted(f'{k}={v}' for k, v in env_map.items())
        except ValueError:
            pass

    headings = []
    readme = swarm_dir / 'README.md'
    if readme.is_file():
        text = readme.read_text(encoding='utf-8', errors='replace')
        headings = [f'{m.group(1)} {m.group(2)}' for m in README_HEADING_RE.finditer(text)]

    return {
        'schema': 1,
        'files': files,
        'routes': routes,
        'envFlags': env_flags,
        'readmeHeadings': headings,
    }


def compare_fingerprint(baseline: dict, current: dict):
    base_files = baseline.get('files', {})
    cur_files = current.get('files', {})
    changed_files = sorted(name for name in cur_files if name in base_files and cur_files[name] != base_files[name])
    added_files = sorted(name for name in cur_files if name not in base_files)
    removed_files = sorted(name for name in base_files if name not in cur_files)

    base_routes = set(baseline.get('routes', []))
    cur_routes = set(current.get('routes', []))
    new_routes = sorted(cur_routes - base_routes)
    removed_routes = sorted(base_routes - cur_routes)

    base_flags = set(baseline.get('envFlags', []))
    cur_flags = set(current.get('envFlags', []))
    new_flags = sorted(cur_flags - base_flags)

    base_headings = set(baseline.get('readmeHeadings', []))
    cur_headings = set(current.get('readmeHeadings', []))
    new_headings = sorted(cur_headings - base_headings)

    drifted = bool(changed_files or added_files or removed_files or new_routes or removed_routes or new_flags or new_headings)
    if not drifted:
        summary = f'Synced with built-in Swarm ({len(cur_files)} files, {len(cur_routes)} routes)'
    else:
        parts = []
        if changed_files:
            parts.append(f'{len(changed_files)} changed file(s)')
        if added_files:
            parts.append(f'{len(added_files)} new file(s)')
        if removed_files:
            parts.append(f'{len(removed_files)} removed file(s)')
        if new_routes:
            parts.append(f'{len(new_routes)} new route(s)')
        if new_flags:
            parts.append(f'{len(new_flags)} new flag(s)')
        if new_headings:
            parts.append(f'{len(new_headings)} new README section(s)')
        summary = 'Built-in Swarm updated: ' + ', '.join(parts)

    return {
        'ok': True,
        'status': 'drift' if drifted else 'synced',
        'drifted': drifted,
        'changedFiles': changed_files,
        'addedFiles': added_files,
        'removedFiles': removed_files,
        'newRoutes': new_routes,
        'removedRoutes': removed_routes,
        'newFlags': new_flags,
        'newHeadings': new_headings,
        'summary': summary,
        'checkedAt': datetime.now(timezone.utc).isoformat(),
    }


def check(swarm_dir: Path, baseline_path: Path):
    now = datetime.now(timezone.utc).isoformat()
    if not baseline_path.is_file():
        return {
            'ok': False,
            'status': 'unavailable',
            'drifted': False,
            'changedFiles': [],
            'addedFiles': [],
            'removedFiles': [],
            'newRoutes': [],
            'removedRoutes': [],
            'newFlags': [],
            'newHeadings': [],
            'summary': 'Swarm baseline file is missing',
            'checkedAt': now,
        }
    try:
        baseline = json.loads(baseline_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {
            'ok': False,
            'status': 'unavailable',
            'drifted': False,
            'changedFiles': [],
            'addedFiles': [],
            'removedFiles': [],
            'newRoutes': [],
            'removedRoutes': [],
            'newFlags': [],
            'newHeadings': [],
            'summary': 'Swarm baseline file is unreadable',
            'checkedAt': now,
        }
    current = collect_fingerprint(swarm_dir)
    if current is None:
        return {
            'ok': True,
            'status': 'unavailable',
            'drifted': False,
            'changedFiles': [],
            'addedFiles': [],
            'removedFiles': [],
            'newRoutes': [],
            'removedRoutes': [],
            'newFlags': [],
            'newHeadings': [],
            'summary': 'Built-in Swarm sidecar not found on this host',
            'checkedAt': now,
        }
    return compare_fingerprint(baseline, current)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'update-baseline'], nargs='?', default='check')
    parser.add_argument('--swarm-dir', type=Path, help='Path to built-in swarm_board directory')
    parser.add_argument('--baseline', type=Path, default=DEFAULT_BASELINE, help='Path to baseline JSON')
    parser.add_argument('--json', action='store_true', help='Output JSON')
    args = parser.parse_args(argv)

    swarm_dir = (args.swarm_dir or default_swarm_dir()).expanduser()
    baseline_path = args.baseline.expanduser()

    if args.action == 'update-baseline':
        fp = collect_fingerprint(swarm_dir)
        if fp is None:
            msg = 'Built-in Swarm sidecar not found; baseline not updated'
            if args.json:
                print(json.dumps({'ok': False, 'status': 'unavailable', 'summary': msg}, indent=2))
            else:
                print(msg, file=sys.stderr)
            return 1
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(json.dumps(fp, indent=2) + '\n', encoding='utf-8')
        if args.json:
            print(json.dumps({'ok': True, 'status': 'updated', 'files': len(fp['files']), 'routes': len(fp['routes'])}, indent=2))
        else:
            print(f'Updated baseline: {len(fp["files"])} files, {len(fp["routes"])} routes')
        return 0

    report = check(swarm_dir, baseline_path)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f'[{report["status"].upper()}] {report["summary"]}')
        if report['changedFiles']:
            print('  changed files:', ', '.join(report['changedFiles']))
        if report['addedFiles']:
            print('  new files:', ', '.join(report['addedFiles']))
        if report['removedFiles']:
            print('  removed files:', ', '.join(report['removedFiles']))
        if report['newRoutes']:
            print('  new routes:', ', '.join(report['newRoutes']))
        if report['newFlags']:
            print('  new flags:', ', '.join(report['newFlags']))
        if report['newHeadings']:
            print('  new README sections:', '; '.join(report['newHeadings']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
