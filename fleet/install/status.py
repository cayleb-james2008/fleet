"""fleet status: is Fleet live in each app, and does what it needs work. One line per app."""
import json, shutil, subprocess, sys
from ..store import HOME, ROOT, read, read_json, short, state_dir, vault_root
from . import apps
from .setup import rules


def version(): return read_json(ROOT / 'plugin.json', {}).get('version', '?')


def copies(app):
    """The plugin copies this app runs, with their versions."""
    where = {'claude': apps.CLAUDE / 'plugins/cache/fleet-local/fleet', 'codex': apps.CODEX / 'plugins/cache/fleet-local/fleet', 'antigravity': apps.AGY / 'plugins/fleet'}[app]
    return {read_json(p, {}).get('version') for p in ([where / 'plugin.json'] if app == 'antigravity' else where.glob(f"*/.{'codex' if app == 'codex' else 'claude'}-plugin/plugin.json"))}


def wrong(app):
    out = []; page = apps.APPS[app]['rules']()
    if read(page) != rules(): out.append(f'{short(page)} is not the current rules page')
    if app in ('claude', 'codex', 'antigravity') and version() not in copies(app): out.append(f'its plugin is not version {version()}')
    if app == 'opencode':
        text = read(apps.OPENCODE / 'opencode.jsonc') or read(apps.OPENCODE / 'opencode.json')
        if 'fleet-opencode' not in text or not (apps.OPENCODE / 'plugins/fleet-opencode/package.json').is_file(): out.append('its plugin is not switched on')
    return out


def hook():
    """The hook answers a request the way an app would ask it."""
    done = subprocess.run([sys.executable, '-I', str(ROOT / 'fleet/hooks.py'), 'prompt', '--format', 'opencode'], input=json.dumps({'sessionID': 'status', 'prompt': 'make the dashboard page nicer', 'cwd': str(HOME), 'helper': True}), capture_output=True, text=True, timeout=20)
    try: return bool(json.loads(done.stdout)['say'])
    except (ValueError, KeyError): return False


def main(argv):
    bad = 0; print(f'Fleet {version()} in {short(ROOT)}, memory in {short(vault_root())}')
    for app, a in apps.APPS.items():
        if not shutil.which(a['program']): continue
        faults = wrong(app); bad += bool(faults); print(f"{app}: {'live' if not faults else '; '.join(faults)}")
    (state_dir() / 'context/status.json').unlink(missing_ok=True); ok = hook(); (state_dir() / 'context/status.json').unlink(missing_ok=True)
    pages = sum(read(p).startswith('when: ') for p in (vault_root() / 'rules').glob('*.md')); print(f"the hook: {'answers' if ok else 'gives nothing'}; {pages} rule pages by kind of work"); bad += not ok
    if bad: print('To mend it: fleet setup')
    return 1 if bad else 0