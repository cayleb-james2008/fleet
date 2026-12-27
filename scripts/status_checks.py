"""Per-app and service health probes used by `scripts/status.py` (kept <= 300L per file)."""
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
import urllib.request
from urllib.parse import urlparse

import hindsight_setup
import install
import install_freebuff
import install_stolos

BLOCKED = (errno.EPERM, errno.EACCES)
HERE = 'cannot be checked from this sandbox; run `fleet status` in a normal terminal'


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


def installed_checkout():
    """The one checkout the live OpenCode skill links point to, when they agree."""
    root = install.locations(Path.home())['opencode'] / 'skills'
    targets = {link.resolve().parent.parent for link in root.glob('*') if link.is_symlink()}
    targets = {t for t in targets if (t / 'plugin.json').is_file()}
    return next(iter(targets)) if len(targets) == 1 else None


def _loopback_get(url, timeout=3):
    for _open in (urllib.request.urlopen, urllib.request.build_opener(urllib.request.ProxyHandler({})).open):
        try:
            with _open(url, timeout=timeout) as resp:
                return resp.status, resp.read().decode('utf-8', errors='replace')
        except OSError as exc:
            if getattr(exc, 'errno', None) in BLOCKED:
                return None, 'blocked'
            continue
        except Exception:
            continue
    return 0, ''


def live_preview_state():
    """Required piece: the Fleet UI server answers AND swarm ledgers stay fresh."""
    status_code, _ = _loopback_get('http://127.0.0.1:18430/api/health', timeout=5)
    ui_ok = status_code == 200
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


def stolos_health(url=None):
    """Check Stolos loopback health endpoint and user systemd unit. Returns (up, detail)."""
    port = os.environ.get('FLEET_IDE_PORT', '4780')
    target = url or f'http://127.0.0.1:{port}/api/health'
    code, body = _loopback_get(target, timeout=2)
    unit = 'unknown'
    if shutil.which('systemctl'):
        try:
            res = subprocess.run(['systemctl', '--user', 'is-active', 'fleet-ide.service'],
                                 capture_output=True, text=True, timeout=3)
            unit = res.stdout.strip() or ('active' if res.returncode == 0 else 'inactive')
        except Exception:
            unit = 'unknown'
    if code is None:
        return None, HERE
    if code == 200:
        try:
            ver = json.loads(body).get('version') or '?'
        except ValueError:
            ver = '?'
        return True, f'up v{ver} at {target} (service: {unit})'
    return False, f'not answering at {target} (service: {unit})'


def check_opencode(where, src, skills):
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
    return oc_ok, oc_detail


def check_freebuff(home, where, src, skills):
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
    detail = (
        f'rules + {len(shared_links)} shared skills + memory tools set (restart the app after updates)' if fb_ok else
        f'rules file at ~/.AGENTS.md is not a link to {where["shared"]}' if not rules_ok else
        f'{len(shared_links)} of {len(skills)} Fleet skills linked in {where["shared_skills"]}' if len(shared_links) != len(skills) else
        'memory server not set in ~/.agents/mcp.json'
    )
    return fb_ok, detail


def check_stolos(home, where, src, skills):
    shared_links = [name for name in skills
                    if install.exists(where['shared_skills'] / name)
                    and (where['shared_skills'] / name).resolve() == (src / 'skills' / name).resolve()]
    try:
        servers = json.loads(read(install_stolos.mcp_path(home)) or '{}').get('mcpServers')
    except (ValueError, AttributeError):
        servers = None
    entry = servers.get(install.NAME) if isinstance(servers, dict) else None
    args = entry.get('args') if isinstance(entry, dict) else None
    mcp_ok = (isinstance(args, list) and bool(args) and Path(str(args[0])).is_file()) or (
        str(src / 'harness.py') in ''.join(read(where['opencode'] / n) for n in ('opencode.json', 'opencode.jsonc'))
    )
    rules_ok = where['shared'].is_file()
    up, health = stolos_health()
    wired = rules_ok and len(shared_links) == len(skills) and mcp_ok
    if not wired:
        detail = (
            'shared rules file missing' if not rules_ok else
            f'{len(shared_links)} of {len(skills)} Fleet skills linked' if len(shared_links) != len(skills) else
            'fleet MCP not configured in ~/.agents/mcp.json'
        )
        return False, f'{detail}; daemon {health}'
    return True, f'{len(shared_links)} skills + fleet MCP wired; daemon {health}'


def check_shared_skills(where, present, skills):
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
    return not problems, (
        f'{len(skills)} Fleet skills through each app\'s plugin; {len(shared_names)} shared skills from {shared_dir}, '
        'the same files in every app' if not problems else '; '.join(problems)
    )


def check_hooks(where, src, present):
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
        return None, 'no hook-capable apps installed'
    return not hook_missing, (
        'SessionStart + Stop wired in ' + ', '.join(hook_wired) if not hook_missing
        else 'missing in: ' + ', '.join(hook_missing)
    )
