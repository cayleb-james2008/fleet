"""A sealed room for one agent run: its own home, the internet if it needs it, and nothing else of this computer.

No session bus, no sockets under /run or /tmp, no loopback services (browser bridges, databases, apps), no real home. The harness it
sees is a prepared folder; the case's files lie on top; what the run writes lands in RUN/up. Linux with bubblewrap and pasta."""
import os, shutil, signal, subprocess, time
from pathlib import Path
from ..store import HOME

RESOLV = 'nameserver 169.254.1.1\noptions timeout:3 attempts:3\n'
# what Antigravity's own folder holds about real chats
HIDE = ('antigravity', 'antigravity-freebuff-probe', 'antigravity-cli/brain', 'antigravity-cli/conversations', 'antigravity-cli/implicit', 'antigravity-cli/presence',
        'antigravity-cli/mcp', 'antigravity-cli/log', 'antigravity-cli/plugin_data', 'antigravity-cli/plugin_bin', 'history', 'tmp')
# programs a case may need, readable inside
TOOLS = [p for p in ((Path(os.environ.get('FLEET_BROWSERS') or HOME / '.cache/ms-playwright'), HOME / '.cache/ms-playwright'), *(HOME / '.local/lib').glob('python3.*')) if (p[0] if isinstance(p, tuple) else p).exists()]
MISE = HOME / '.local/share/mise'


def missing(): return [x for x in ('bwrap', 'pasta', 'agy') if not shutil.which(x)]


def room(run, homes, cwd, argv, config=None, agy=True, net=True, ro=(), binds=(), rw=(), env=None):
    """The full command line. `homes`: folders laid over an empty home, bottom to top. `config`: Antigravity's own folder for this run."""
    run = Path(run).resolve(); base, up, wk = run / 'base', run / 'up', run / 'wk'
    for d in ('.gemini', '.cache', '.config', '.local/share', '.local/state', '.local/bin', 'Work', 'Desktop'): (base / d).mkdir(parents=True, exist_ok=True)
    up.mkdir(exist_ok=True); wk.mkdir(exist_ok=True); (run / 'resolv.conf').write_text(RESOLV)
    b = ['bwrap', '--clearenv', '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/tmp', '--dir', '/tmp/opencode', '--tmpfs', '/run', '--tmpfs', '/var/tmp', '--dir', '/run/systemd/resolve',
         '--ro-bind', str(run / 'resolv.conf'), '/run/systemd/resolve/stub-resolv.conf', '--tmpfs', '/mnt']
    for h in (base, *homes): b += ['--overlay-src', str(h)]
    b += ['--overlay', str(up), str(wk), str(HOME)]
    if MISE.is_dir(): b += ['--overlay-src', str(MISE), '--tmp-overlay', str(MISE)]
    if agy:
        g = HOME / '.gemini'; b += ['--overlay-src', str(g), '--tmp-overlay', str(g)]
        for d in HIDE:
            if (g / d).is_dir(): b += ['--tmpfs', str(g / d)]
        if not config: config = run / 'empty'; config.mkdir(exist_ok=True)
        b += ['--overlay-src', str(config), '--tmp-overlay', str(g / 'config')]
    for r in (*TOOLS, *ro): b += ['--ro-bind', *(map(str, r) if isinstance(r, tuple) else (str(r), str(r)))]
    for s, d in binds: b += ['--ro-bind', str(s), str(d)]
    for s, d in rw: b += ['--bind', str(s), str(d)]
    b += ['--unshare-pid', '--unshare-ipc', '--unshare-uts', '--die-with-parent', '--new-session', '--chdir', str(cwd)]
    names = {'HOME': HOME, 'USER': 'user', 'LANG': 'C.UTF-8', 'TERM': 'dumb', 'SHELL': '/bin/bash', 'PATH': f"{HOME}/.jobbin:{HOME}/.local/bin:{os.environ['PATH']}",
             'GIT_CONFIG_COUNT': '1', 'GIT_CONFIG_KEY_0': 'safe.directory', 'GIT_CONFIG_VALUE_0': '*', **(env or {})}
    for k, v in names.items(): b += ['--setenv', k, str(v)]
    if not net: return [b[0], '--unshare-net', *b[1:], *argv]
    return ['pasta', '--config-net', '--no-map-gw', '-t', 'none', '-u', 'none', '-T', 'none', '-U', 'none', '--dns-forward', '169.254.1.1', '--quiet', '--', *b, *argv]  # the internet, no loopback of the host


def end(run):
    """Stop whatever still works in this run's room: a command of a Claude run outlives Claude. Only our own room names this folder."""
    for p in Path('/proc').glob('[0-9]*'):
        try:
            if f'{run}/'.encode() in (p / 'cmdline').read_bytes() and int(p.name) != os.getpid(): os.kill(int(p.name), signal.SIGKILL)
        except OSError: pass


def go(cmd, out, err, timeout, given=None):
    """(exit code or 'timeout', seconds)"""
    t = time.monotonic()
    with open(out, 'w') as o, open(err, 'w') as e:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE if given else subprocess.DEVNULL, stdout=o, stderr=e, start_new_session=True)
        try: p.communicate(given.encode() if given else None, timeout); code = p.returncode
        except subprocess.TimeoutExpired: code = 'timeout'; os.killpg(p.pid, signal.SIGKILL); p.wait(30); end(Path(out).resolve().parent); time.sleep(1)
    return code, round(time.monotonic() - t, 1)


def clear(path):
    """Remove a run's folder, also the overlay's work folders nobody may read."""
    if path.exists(): subprocess.run(['chmod', '-R', 'u+rwX', str(path)], stderr=subprocess.DEVNULL); shutil.rmtree(path, ignore_errors=True)