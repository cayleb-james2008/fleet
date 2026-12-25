"""The shell agents run commands in: every command gets its own memory box, so a runaway job dies alone.

Before this, commands lived in the OpenCode app's memory group. Three times in two days one heavy job made
systemd-oomd kill the whole app and every session in it.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent.parent / 'agent-shell'


def installed(home: Path) -> Path:
    """A copy, never a link into the checkout: a branch switch there must not take every session's shell away."""
    data = Path(os.environ.get('XDG_DATA_HOME') or home / '.local' / 'share')
    return data / 'unified-agent-harness' / 'shell' / 'bash'


def install(journal, home: Path, configs: list[Path]) -> None:
    """Linux with a systemd user session only; elsewhere OpenCode keeps its normal shell."""
    if not shutil.which('systemd-run') or not Path('/run/systemd/system').is_dir():
        return
    shell = installed(home)
    text = (HERE / 'bash').read_text(encoding='utf-8')
    if '--expand-environment' not in subprocess.run(['systemd-run', '--help'], capture_output=True, text=True).stdout:
        text = text.replace(' --expand-environment=no', '')  # before systemd 254, which filled in nothing for a scope
    journal.replace(shell, text=text)
    if shell.is_file() and not journal.dry_run:
        shell.chmod(0o755)
    unit = home / '.config' / 'systemd' / 'user' / 'agents.slice'
    text = (HERE / 'agents.slice').read_text(encoding='utf-8')
    if not unit.is_file() or unit.read_text(encoding='utf-8') != text:
        journal.replace(unit, text=text)
        if home == Path.home() and os.environ.get('XDG_RUNTIME_DIR'):  # a user session is there to tell
            journal.run(['systemctl', '--user', 'daemon-reload'])
    if configs and not any(str(shell) in path.read_text(encoding='utf-8') for path in configs):
        print(f'MANUAL: give every agent command its own memory box, in {configs[0]} (not edited, so comments and keys stay intact):')
        print(json.dumps({'shell': str(shell)}, indent=2))