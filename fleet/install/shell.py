"""The shell OpenCode's agents run commands in: each command gets its own memory box, so a runaway job dies alone.

Without it a command lives in the app's own memory group, and one heavy job made systemd kill the app and every chat in it."""
import os, shutil, subprocess
from pathlib import Path
from ..store import HOME, ROOT, read, state_dir


def install(journal):
    """The shell to name in OpenCode's settings, or None: Linux with a systemd user session only."""
    if not shutil.which('systemd-run') or not Path('/run/systemd/system').is_dir(): return None
    text = read(ROOT / 'agent-shell/bash')
    if '--expand-environment' not in subprocess.run(['systemd-run', '--help'], capture_output=True, text=True).stdout: text = text.replace(' --expand-environment=no', '')  # before systemd 254
    to = state_dir() / 'shell/bash'; journal.replace(to, text=text)  # a copy, so that a branch switch here leaves every chat its shell
    if to.is_file() and not journal.dry_run: to.chmod(0o755)
    unit = Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config') / 'systemd/user/agents.slice'; old = read(unit); journal.replace(unit, text=read(ROOT / 'agent-shell/agents.slice'))
    if old != read(unit) and os.environ.get('XDG_RUNTIME_DIR') and not journal.dry_run: journal.run(['systemctl', '--user', 'daemon-reload'])
    return str(to)
