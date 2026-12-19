"""Wire Fleet into Freebuff Desktop from the shared files it already reads.

Freebuff Desktop (0.0.212) reads skills from ~/.agents/skills, home rules from ~/.AGENTS.md,
project rules from AGENTS.md/CLAUDE.md in the project tree, and MCP servers from
~/.agents/mcp.json. Its hooks get no user prompt and only return pass or block, so Fleet
adds no Freebuff hook.
"""
import json
import sys
from pathlib import Path


def rules_path(home):
    """The home rules file Freebuff reads (hidden AGENTS.md, before hidden CLAUDE.md)."""
    return home / '.AGENTS.md'


def mcp_path(home):
    """The MCP config Freebuff imports as Connectors."""
    return home / '.agents' / 'mcp.json'


def mcp_entry(plugin):
    python = '/usr/bin/python3' if Path('/usr/bin/python3').is_file() else 'python3'
    return {'command': python, 'args': [str(plugin / 'harness.py'), 'mcp']}


def merge_mcp(journal, path, plugin):
    """Add or refresh the fleet server; keep every other server and key as it is."""
    try:
        doc = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    except (OSError, ValueError) as exc:
        journal.failures.append(f'{path}: not changed, unreadable: {exc}')
        print('  FAILED ' + journal.failures[-1], file=sys.stderr)
        return
    if not isinstance(doc, dict):
        doc = {}
    servers = doc.get('mcpServers')
    if not isinstance(servers, dict):
        servers = doc['mcpServers'] = {}
    entry = mcp_entry(plugin)
    if servers.get('fleet') == entry:
        return
    servers['fleet'] = entry
    journal.replace(path, text=json.dumps(doc, indent=2) + '\n')
