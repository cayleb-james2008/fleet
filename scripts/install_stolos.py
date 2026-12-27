"""Wire Fleet into Stolos (Fleet IDE) using the shared files Stolos already reads.

Stolos reads shared rules from ~/.agents/AGENTS.md, shared skills from ~/.agents/skills,
and connected MCP servers from ~/.agents/mcp.json (plus ~/.config/opencode/opencode.json).
When ~/.local/share/fleet-ide/state.json exists, also trust the `fleet` MCP server (`always`)
reversibly through the install journal.
"""
import json
import os
from pathlib import Path
import sys

import install_freebuff


def data_dir(home):
    """Where Stolos stores state.json and sessions/*.jsonl."""
    raw = os.environ.get('FLEET_IDE_DATA')
    if raw:
        return Path(raw)
    base = Path(os.environ.get('XDG_DATA_HOME') or home / '.local' / 'share')
    return base / 'fleet-ide'


def state_path(home):
    return data_dir(home) / 'state.json'


def mcp_path(home):
    return install_freebuff.mcp_path(home)


def trust_fleet_mcp(journal, home):
    """Ensure Stolos trusts the Fleet MCP server (`tools.fleet = 'always'`) without clobbering state."""
    path = state_path(home)
    if not path.is_file():
        return
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        journal.failures.append(f'{path}: not changed, unreadable: {exc}')
        print('  FAILED ' + journal.failures[-1], file=sys.stderr)
        return
    if not isinstance(doc, dict):
        return
    settings = doc.get('settings')
    if not isinstance(settings, dict):
        settings = doc['settings'] = {}
    tools = settings.get('tools')
    if not isinstance(tools, dict):
        tools = settings['tools'] = {}
    if tools.get('fleet') == 'always':
        return
    tools['fleet'] = 'always'
    journal.replace(path, text=json.dumps(doc, indent=2) + '\n')


def link(journal, where, plugin):
    """Register Fleet MCP in ~/.agents/mcp.json and auto-trust Fleet in Stolos state.json when present."""
    home = where['home']
    install_freebuff.merge_mcp(journal, mcp_path(home), plugin)
    trust_fleet_mcp(journal, home)
