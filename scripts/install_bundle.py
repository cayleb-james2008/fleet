"""Stage copies of the runtime plugin files for the app CLIs that install from a folder."""
import json
from pathlib import Path
import shutil

from install_names import NAME, PLUGIN

BUNDLE_ITEMS = (
    'plugin.json',
    '.claude-plugin',
    '.codex-plugin',
    'CORE.md',
    'INSTALL.md',
    'harness.py',
    'harness_runtime',
    'scripts',
    'skills',
    'agents',
    'rules',
    'assets',
    'agent-shell',
    'hooks.json',
    'hooks',
    'mcp.json',
    '.mcp.json',
    'mcp_config.json',
    'licenses',
    'THIRD-PARTY-NOTICES.md',
)


def stage_plugin_bundle(dest: Path, *, include_marketplace=False, include_sidecar=True):
    """Copy only runtime Fleet plugin files into dest (never .git, frontend/node_modules, or tests)."""
    dest.mkdir(parents=True, exist_ok=True)
    ignore = shutil.ignore_patterns('__pycache__', '*.pyc', 'node_modules', '.git')
    for item in BUNDLE_ITEMS:
        src = PLUGIN / item
        if not src.exists():
            continue
        dst = dest / item
        if src.is_dir():
            shutil.copytree(src, dst, ignore=ignore, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst)

    if include_sidecar:
        sidecar_src = PLUGIN / 'sidecars' / 'fleet_pane'
        if sidecar_src.is_dir():
            sidecar_dst = dest / 'sidecars' / 'fleet_pane'
            shutil.copytree(
                sidecar_src,
                sidecar_dst,
                ignore=shutil.ignore_patterns('__pycache__', '*.pyc', 'node_modules', 'test', '.scratch'),
                dirs_exist_ok=True,
            )

    if include_marketplace and (PLUGIN / '.agents').is_dir():
        shutil.copytree(PLUGIN / '.agents', dest / '.agents', ignore=ignore, dirs_exist_ok=True)


def stage_codex_marketplace(dest: Path):
    """Stage a Codex marketplace pointing to plugins/<NAME> without Antigravity's root plugin.json."""
    plugin_dest = dest / 'plugins' / NAME
    stage_plugin_bundle(plugin_dest, include_marketplace=False, include_sidecar=False)
    (plugin_dest / 'plugin.json').unlink(missing_ok=True)
    market_src = PLUGIN / '.agents' / 'plugins' / 'marketplace.json'
    market_dst = dest / '.agents' / 'plugins' / 'marketplace.json'
    market_dst.parent.mkdir(parents=True, exist_ok=True)
    doc = json.loads(market_src.read_text(encoding='utf-8'))
    for entry in doc.get('plugins', []):
        if isinstance(entry, dict) and entry.get('name') == NAME:
            entry['source'] = {'source': 'local', 'path': f'./plugins/{NAME}'}
    market_dst.write_text(json.dumps(doc, indent=2) + '\n', encoding='utf-8')
