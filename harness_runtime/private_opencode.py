"""A private OpenCode server, for runs that need their own setup: golden tasks, the evolve workers, ideas on trial.

It must never open the owner's live database. Two servers on one database lock each other out, and a few test runs at
once have stopped every session that was at work. Runs that need the owner's real setup leave `--standalone` out and go
through the server that is already running.
"""
from __future__ import annotations

from pathlib import Path

_LIMIT = {'limit': {'context': 200_000, 'output': 32_000}}
# No sign-in is copied for the Claude plan: its provider starts the `claude` program, which has its own.
PROVIDERS = {'claude-agent': {'package': 'aisdk:@opencode/claude-agent', 'models': {name: _LIMIT for name in ('haiku', 'sonnet', 'opus')}}}


def private_env(folder: Path) -> dict[str, str]:
    """What `opencode run --standalone` needs to stay off the live database: its own, in the run's folder."""
    return {'OPENCODE_DB': str(Path(folder) / 'opencode.db'), 'OPENCODE_DISABLE_AUTOUPDATE': '1'}


def drop_database(folder: Path) -> None:
    for path in Path(folder).glob('opencode.db*'):
        path.unlink(missing_ok=True)