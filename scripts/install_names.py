"""Names and fixed lists the installer modules share."""
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
MARKET_ROOT = PLUGIN
NAME = 'fleet'
# Preserve the shared per-user state folder name so memory, lessons, and forged tools carry over.
LEGACY = 'unified-agent-harness'
MARKET = 'fleet-local'
PLUGIN_ID = f'{NAME}@{MARKET}'
LEGACY_IDS = ('pharos@unified-harness-local', 'unified-agent-harness@unified-harness-local')
LEGACY_AGY_PLUGINS = ('pharos', 'unified-agent-harness')
APPS = ('claude', 'codex', 'antigravity', 'opencode', 'freebuff', 'stolos')
REPLACED_SKILLS = ('100x', 'codeguard', 'cold-scale-security-audit', 'github-hygiene', 'harness-squared',
                   'house-frontend', 'hyper-rsi-engine', 'omni-loop', 'pharos', 'sota-radar',
                   'swarm-ship-protocol', 'ultra-design', 'ultra-loop')
REPLACED_AGENTS = ('architect.md', 'verifier.md')
REPLACED_AGY_PLUGINS = ('autonomy-core',)
COMMAND = ('---\ndescription: Check Fleet is live in this app, or run a goal the Fleet way\n---\n'
           f'Load the `{NAME}` skill and follow it. Arguments: $ARGUMENTS\n')
