"""OpenCode's part of the installer: skills, roles, the Fleet plugin, the command, MCP and the agent shell."""
import json

import agent_shell
from install_names import COMMAND, NAME, PLUGIN


def link(journal, where, skills, retire):
    home = where['opencode']
    for name in skills:
        journal.replace(home / 'skills' / name, link=PLUGIN / 'skills' / name)
    for agent in sorted((PLUGIN / 'agents').glob('*.md')):
        journal.replace(home / 'agents' / agent.name, link=agent)
    oc_pkg = PLUGIN / 'opencode-plugin'
    if (oc_pkg / 'package.json').is_file():
        # Package form: server part (src/index.ts re-export) + GUI panel bundle.
        # Retire the legacy single-file plugin so the server part loads once.
        journal.retire(home / 'plugins' / 'fleet.ts')
        journal.replace(home / 'plugins' / 'fleet-opencode', link=oc_pkg)
        oc_configs = [home / n for n in ('opencode.json', 'opencode.jsonc') if (home / n).exists()]
        if oc_configs and not any('fleet-opencode' in p.read_text(encoding='utf-8') for p in oc_configs):
            print(f'MANUAL: add the Fleet GUI package to plugins in {oc_configs[0]} (not edited, so comments and keys stay intact):')
            print(json.dumps({'plugins': [str(home / 'plugins' / 'fleet-opencode')]}, indent=2))
    else:
        oc_hook = PLUGIN / 'hooks' / 'opencode-fleet.ts'
        if oc_hook.is_file():
            journal.replace(home / 'plugins' / 'fleet.ts', link=oc_hook)
    journal.replace(home / 'commands' / f'{NAME}.md', text=COMMAND)
    if retire:
        journal.retire(home / 'commands' / 'pharos.md')
    snippet = {'mcp': {'servers': {NAME: {
        'type': 'local', 'command': ['python3', str(PLUGIN / 'harness.py'), 'mcp']}}}}
    existing = [home / n for n in ('opencode.json', 'opencode.jsonc') if (home / n).exists()]
    if not existing:
        journal.replace(home / 'opencode.json', text=json.dumps(snippet, indent=2) + '\n')
    elif not any(str(PLUGIN / 'harness.py') in path.read_text(encoding='utf-8') for path in existing):
        print(f'MANUAL: add this to {existing[0]} (not edited, so comments and keys stay intact):')
        print(json.dumps(snippet, indent=2))
    agent_shell.install(journal, where['home'], existing)
