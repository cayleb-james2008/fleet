#!/usr/bin/env python3
"""Show whether Fleet is live in each app on this machine. Read-only; exits 1 if anything is missing."""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hindsight_setup  # noqa: E402
import install  # noqa: E402
import install_freebuff  # noqa: E402
import swarm_upstream  # noqa: E402

PLUGIN = install.PLUGIN
sys.path.insert(0, str(PLUGIN))
from harness_runtime.core import state_dir  # noqa: E402
BINARY = {'claude': 'claude', 'codex': 'codex', 'antigravity': 'agy', 'opencode': 'opencode',
          'freebuff': 'freebuff-desktop'}
LABELS = {
    'claude': 'Claude Code',
    'codex': 'Codex',
    'antigravity': 'Antigravity',
    'opencode': 'OpenCode',
    'freebuff': 'Freebuff Desktop',
}


def read(path):
    try:
        return Path(path).read_text(encoding='utf-8')
    except OSError:
        return ''


def version(path):
    try:
        return json.loads(read(path))['version']
    except (ValueError, KeyError, TypeError):
        return None


def live_preview_state():
    """Required piece: the Fleet UI server answers AND swarm ledgers stay fresh.

    Either signal alone is not enough: a UI without fresh ledgers shows stale or
    generic swarms; ledgers without the UI are invisible. The OpenCode plugin
    auto-starts both on setup, so a MISSING here means the plugin has not loaded
    in a running OpenCode yet (or the UI/sync died) — say so plainly."""
    ui_ok = False
    # Loopback-only check: try the default opener (honors no_proxy), then a
    # proxy-bypassing opener, either may be slow while a pane SSE stream is open.
    for _open in (urllib.request.urlopen, urllib.request.build_opener(urllib.request.ProxyHandler({})).open):
        try:
            with _open('http://127.0.0.1:18430/api/health', timeout=5) as resp:
                if resp.status == 200:
                    ui_ok = True
                    break
        except Exception:
            continue
    data_root = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'unified-agent-harness' / 'opencode-swarm'
    sync_ok = False
    try:
        pid = int((data_root / 'sync.pid').read_text(encoding='utf-8').strip())
        os.kill(pid, 0)
        sync_ok = True
    except Exception:
        sync_ok = False
    if not sync_ok:
        try:
            newest = max(
                (p.stat().st_mtime for p in (data_root / 'brain').glob('*/.system_generated/swarm/members.json')),
                default=0,
            )
            sync_ok = bool(newest) and (time.time() - newest) < 120
        except Exception:
            sync_ok = False
    detail = f"UI {'up' if ui_ok else 'DOWN'} at http://127.0.0.1:18430, swarm sync {'live' if sync_ok else 'DOWN'}"
    if not (ui_ok and sync_ok):
        detail += '; required — the plugin auto-starts both on load (or run `fleet ui` + scripts/opencode_swarm_sync.py)'
    return ui_ok and sync_ok, detail


def installed_checkout():
    """The one checkout the live OpenCode skill links point to, when they agree."""
    root = install.locations(Path.home())['opencode'] / 'skills'
    targets = {link.resolve().parent.parent for link in root.glob('*') if link.is_symlink()}
    targets = {t for t in targets if (t / 'plugin.json').is_file()}
    return next(iter(targets)) if len(targets) == 1 else None


BLOCKED = (errno.EPERM, errno.EACCES)
HERE = 'cannot be checked from this sandbox; run `fleet status` in a normal terminal'


def timer_active(unit='harness-evolve.timer'):
    """True or False, or None when this process may not ask systemd (a sandbox)."""
    try:
        done = subprocess.run(['systemctl', '--user', 'is-active', unit],
                              capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    word = done.stdout.strip()
    return None if not word else word == 'active'


def memory_up(url):
    """True or False, or None when this process may not open sockets (a sandbox)."""
    if hindsight_setup.healthy(url):
        return True
    parts = urlparse(url)
    try:
        socket.create_connection((parts.hostname, parts.port or 80), 2).close()
    except OSError as exc:
        return None if exc.errno in BLOCKED else False
    return False


def checks():
    """Yield (name, ok, detail); ok None means the app is not installed here."""
    home = Path.home()
    where = install.locations(home)
    want = version(PLUGIN / 'plugin.json')
    src = PLUGIN
    if not (PLUGIN / '.git').exists():
        checkout = installed_checkout()
        if checkout is not None and version(checkout / 'plugin.json') == want:
            src = checkout
    core = read(PLUGIN / 'CORE.md').rstrip('\n')
    skills = sorted(p.name for p in (PLUGIN / 'skills').iterdir() if (p / 'SKILL.md').is_file())
    present = {app: bool(shutil.which(BINARY[app]) or where[app].is_dir()) for app in install.APPS}

    stale = [app for app in install.APPS if present[app]
             and core not in read(install.rules_target(home, where, app))]
    yield 'rules', not stale and core in read(where['shared']), \
        'the core rules are in every app\'s instruction file' if not stale else 'not in: ' + ', '.join(stale)

    if not present['claude']:
        yield 'claude', None, 'not installed'
    else:
        enabled = json.loads(read(where['claude'] / 'settings.json') or '{}').get('enabledPlugins', {})
        yield 'claude', bool(enabled.get(install.PLUGIN_ID)), f'plugin enabled, reads {want} from the source' \
            if enabled.get(install.PLUGIN_ID) else f'{install.PLUGIN_ID} is not enabled'
    if not present['codex']:
        yield 'codex', None, 'not installed'
    else:
        found = (where['codex'] / 'plugins' / 'cache' / install.MARKET / install.NAME / (want or '-')).is_dir()
        yield 'codex', found, f'copy {want}' if found else f'no copy of {want}'
    if not present['antigravity']:
        yield 'antigravity', None, 'not installed'
    else:
        have = version(where['antigravity'] / 'plugins' / install.NAME / 'plugin.json')
        yield 'antigravity', have == want, f'copy {have}' if have == want else f'copy is {have}, source is {want}'
    if not present['opencode']:
        yield 'opencode', None, 'not installed'
    else:
        links = [where['opencode'] / 'skills' / name for name in skills]
        linked = all(link.resolve() == (src / 'skills' / link.name).resolve() for link in links)
        elsewhere = sorted({str(link.resolve().parent.parent) for link in links
                            if link.is_symlink() and link.resolve() != (src / 'skills' / link.name).resolve()})
        agents_ok = all((where['opencode'] / 'agents' / a.name).resolve() == a.resolve()
                        for a in sorted((src / 'agents').glob('*.md')))
        plugin_ok = (where['opencode'] / 'plugins' / 'fleet-opencode').resolve() == (src / 'opencode-plugin').resolve() or \
            (where['opencode'] / 'plugins' / 'fleet.ts').resolve() == (src / 'hooks' / 'opencode-fleet.ts').resolve()
        server = str(src / 'harness.py') in ''.join(read(where['opencode'] / n) for n in ('opencode.json', 'opencode.jsonc'))
        oc_ok = linked and agents_ok and plugin_ok and server
        oc_detail = (
            f'{len(skills)} skills, 2 agents, hooks + memory server set' if oc_ok else
            'skill links missing' if not all(link.is_symlink() for link in links) else
            f'skill links point to {", ".join(elsewhere)}' if elsewhere else
            'agent links missing' if not agents_ok else
            'fleet plugin missing' if not plugin_ok else
            'memory server missing from opencode.json'
        )
        yield 'opencode', oc_ok, oc_detail
    if not present['freebuff']:
        yield 'freebuff', None, 'not installed'
    else:
        rules = install_freebuff.rules_path(home)
        rules_ok = rules.is_symlink() and rules.resolve() == where['shared'].resolve()
        shared_links = [name for name in skills
                        if install.exists(where['shared_skills'] / name)
                        and (where['shared_skills'] / name).resolve() == (src / 'skills' / name).resolve()]
        try:
            servers = json.loads(read(install_freebuff.mcp_path(home)) or '{}').get('mcpServers')
        except (ValueError, AttributeError):
            servers = None
        entry = servers.get(install.NAME) if isinstance(servers, dict) else None
        args = entry.get('args') if isinstance(entry, dict) else None
        mcp_ok = isinstance(args, list) and bool(args) and Path(str(args[0])).is_file()
        fb_ok = rules_ok and len(shared_links) == len(skills) and mcp_ok
        yield 'freebuff', fb_ok, (
            f'rules + {len(shared_links)} shared skills + memory tools set (restart the app after updates)' if fb_ok else
            f'rules file at ~/.AGENTS.md is not a link to {where["shared"]}' if not rules_ok else
            f'{len(shared_links)} of {len(skills)} Fleet skills linked in {where["shared_skills"]}' if len(shared_links) != len(skills) else
            'memory server not set in ~/.agents/mcp.json'
        )
    shared_dir = where['shared_skills']
    shared_names = sorted(p.name for p in shared_dir.iterdir() if (p / 'SKILL.md').is_file() and p.name not in skills) \
        if shared_dir.is_dir() else []

    def switched_off(app):
        if app != 'antigravity':
            return set()
        try:
            return set(json.loads(read(where[app] / 'skills.json') or '{}').get('exclude', []))
        except (ValueError, AttributeError):
            return set()

    def digest(folder):
        """Every file in the skill folder (references, scripts, assets), so a stale file beside SKILL.md is caught."""
        h = hashlib.sha256()
        try:
            for path in sorted(folder.rglob('*')):
                rel = path.relative_to(folder)
                if not path.is_file() or {'__pycache__', '.git', 'node_modules'} & set(rel.parts) or path.name == '.DS_Store':
                    continue
                h.update(rel.as_posix().encode() + b'\0' + path.read_bytes() + b'\0')
        except OSError:
            return None
        return h.hexdigest()

    # Claude and Antigravity get a link per shared skill; OpenCode and Codex read the shared folder itself.
    missing, drifted = {}, {}
    for app in ('claude', 'antigravity'):
        if not present[app]:
            continue
        for name in shared_names:
            if name in switched_off(app):
                continue
            entry = where[app] / 'skills' / name
            if not (entry / 'SKILL.md').is_file():
                missing.setdefault(app, []).append(name)
            elif digest(entry) != digest(shared_dir / name):
                drifted.setdefault(app, []).append(name)
    problems = [f'{app} lacks {", ".join(names[:4])}' + (' ...' if len(names) > 4 else '') for app, names in missing.items()]
    problems += [f'{app} has a different copy of {", ".join(names[:4])}' + (' ...' if len(names) > 4 else '')
                 for app, names in drifted.items()]
    yield 'skills', not problems, (
        f'{len(skills)} Fleet skills through each app\'s plugin; {len(shared_names)} shared skills from {shared_dir}, '
        'the same files in every app' if not problems else '; '.join(problems))
    vault = install.vault_root() if hasattr(install, 'vault_root') else None
    if vault is not None:
        yield 'vault', (vault / 'Home.md').is_file(), f'memory at {vault}' if (vault / 'Home.md').is_file() else \
            f'no vault at {vault} (sessions fall back to the old decisions file)'
    desktop = install.desktop_config(home)
    if not desktop.parent.is_dir():
        yield 'desktop', None, 'not installed'
    else:
        entry = (json.loads(read(desktop) or '{}').get('mcpServers') or {}).get(install.NAME)
        yield 'desktop', bool(entry), 'memory and library tools set (restart the app after updates)' if entry else 'tools not set'

    hook_missing, hook_wired = [], []
    if present['antigravity']:
        if (where['antigravity'] / 'plugins' / install.NAME / 'hooks.json').is_file():
            hook_wired.append('antigravity')
        else:
            hook_missing.append('antigravity')
    if present['claude']:
        enabled = json.loads(read(where['claude'] / 'settings.json') or '{}').get('enabledPlugins', {})
        if (src / 'hooks' / 'hooks.json').is_file() and enabled.get(install.PLUGIN_ID):
            hook_wired.append('claude')
        else:
            hook_missing.append('claude')
    if present['opencode']:
        oc_plugins = where['opencode'] / 'plugins'
        if (oc_plugins / 'fleet-opencode').resolve() == (src / 'opencode-plugin').resolve() or \
           (oc_plugins / 'fleet.ts').resolve() == (src / 'hooks' / 'opencode-fleet.ts').resolve():
            hook_wired.append('opencode')
        else:
            hook_missing.append('opencode')
    if not hook_wired and not hook_missing:
        yield 'hooks', None, 'no hook-capable apps installed'
    else:
        yield 'hooks', not hook_missing, (
            'SessionStart + Stop wired in ' + ', '.join(hook_wired) if not hook_missing
            else 'missing in: ' + ', '.join(hook_missing)
        )

    config = hindsight_setup.load_config(hindsight_setup.paths())
    up = memory_up(config['url'])
    llm = (config.get('llm') or {}).get('model')
    yield 'memory', up, HERE if up is None else f'{config["url"]}, bank {config["bank"]}, ' + (f'reflect on {llm}' if llm else 'recall and retain only') \
        if up else f'not answering at {config["url"]}'

    state = json.loads(read(state_dir() / 'evolve' / 'state.json') or '{}')
    last = max(state.get('areas', {}).values(), default=None)
    ticking = timer_active()
    yield 'updates', ticking, HERE if ticking is None else ('self-update every 3 days, last run ' + (last[:10] if last else 'not yet')) if ticking \
        else 'the 3-day update timer is not active'

    guard = json.loads(read(state_dir() / 'guard' / 'last.json') or '{}')
    guard_timer = timer_active('fleet-guard.timer')
    if guard_timer is None:
        yield 'guard', None, HERE
    elif not guard_timer:
        yield 'guard', False, 'the daily guard timer is not active'
    elif not guard:
        yield 'guard', None, 'daily check that every app still loads the harness; not run yet'
    else:
        yield 'guard', bool(guard.get('ok')), (
            f"daily check of every app, last run {guard.get('time', '')[:10]}: all passed" if guard.get('ok')
            else f"last run {guard.get('time', '')[:10]}: " + '; '.join(guard.get('problems', []))[:160])

    preview_ok, preview_detail = live_preview_state()
    yield 'live_preview', preview_ok, preview_detail

    upstream = swarm_upstream.check(swarm_upstream.default_swarm_dir(), swarm_upstream.DEFAULT_BASELINE)
    up_ok = None if upstream['status'] == 'unavailable' else upstream['status'] == 'synced'
    yield 'swarm_upstream', up_ok, upstream['summary']

    yield 'command', bool(shutil.which('fleet')), '`fleet status` and `fleet setup` are on PATH' if shutil.which('fleet') \
        else 'the `fleet` command is not on PATH'


def build_json_report():
    rows = []
    missing = 0
    for name, ok, detail in checks():
        if ok is False:
            missing += 1
        rows.append({'name': name, 'ok': ok, 'status': 'skip' if ok is None else ('ok' if ok else 'missing'), 'detail': detail})
    by_name = {r['name']: r for r in rows}
    harnesses = []
    for app_id in ('antigravity', 'claude', 'codex', 'opencode', 'freebuff'):
        row = by_name.get(app_id, {'ok': None, 'detail': 'not installed'})
        rules_ok = bool(by_name.get('rules', {}).get('ok'))
        synced = bool(row['ok'] is True and rules_ok)
        harnesses.append({
            'id': app_id,
            'label': LABELS[app_id],
            'installed': row['ok'] is not None,
            'synced': synced,
            'detail': row['detail'],
        })
    return {
        'ok': missing == 0,
        'version': version(PLUGIN / 'plugin.json'),
        'checks': rows,
        'harnesses': harnesses,
        'memory': by_name.get('memory'),
        'hooks': by_name.get('hooks'),
        'updates': by_name.get('updates'),
        'swarmUpstream': by_name.get('swarm_upstream'),
    }


# Checks that `fleet setup` cannot fix get their own advice.
ADVICE = {
    'guard': 'The daily harness guard found an app whose sessions do not load the harness: `fleet guard status` shows '
             'which and why, and `fleet guard run` checks again (`fleet guard install-timer` if its timer is off).',
    'swarm_upstream': 'Antigravity updated its built-in Swarm board: `fleet swarm-diff` lists what changed; once read, '
                      '`fleet swarm-diff --update-baseline` records it.',
}


def advice(failed, elsewhere=None):
    lines = [ADVICE[name].format(plugin=PLUGIN) for name in failed if name in ADVICE]
    if any(name not in ADVICE for name in failed):
        if elsewhere is not None and elsewhere != PLUGIN:
            lines += [f'This checkout is not installed: the live links point to {elsewhere}.',
                      'Run `fleet setup` only from the checkout you want installed.']
        else:
            lines.append('Run `fleet setup` to fix what is missing.')
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true', help='Emit machine-readable status JSON')
    args = parser.parse_args(argv)
    if args.json:
        report = build_json_report()
        print(json.dumps(report, indent=2))
        return 0 if report['ok'] else 1
    print(f'Fleet {version(PLUGIN / "plugin.json")}')
    failed = []
    for name, ok, detail in checks():
        mark = 'skip   ' if ok is None else 'ok     ' if ok else 'MISSING'
        if ok is False:
            failed.append(name)
        print(f'  {name:<15}{mark}  {detail}')
    if failed:
        lines = advice(failed, installed_checkout())
        print('\n' + lines[0])
        for line in lines[1:]:
            print(line)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
