"""fleet status: is Fleet live in each app, and does what it needs work. One line per app."""
import json, os, re, subprocess, sys
from pathlib import Path
from ..store import HOME, ROOT, read, read_json, short, state_dir, vault_root
from . import apps
from .setup import rules

_NULL = object()
_IGNORE = ('__pycache__', 'node_modules')


def version():
    d = read_json(ROOT / 'plugin.json')
    return d['version'].strip() if isinstance(d, dict) and isinstance(d.get('version'), str) and d['version'].strip() else '?'


def _installed_dirs(app):
    """Installed plugin root folders for this app that match version()."""
    if app == 'antigravity':
        d = apps.AGY / 'plugins/fleet'
        return [d] if d.is_dir() else []
    if app == 'claude' and not apps.claude_installed(): return []
    where = {'claude': apps.CLAUDE / 'plugins/cache/fleet-local/fleet', 'codex': apps.CODEX / 'plugins/cache/fleet-local/fleet'}[app]
    meta = '.codex-plugin' if app == 'codex' else '.claude-plugin'
    out = []
    for p in where.glob(f'*/{meta}/plugin.json'):
        if app == 'claude' and (p.parent.parent / '.orphaned_at').exists(): continue
        d = read_json(p)
        if isinstance(d, dict) and d.get('version') == version(): out.append(p.parent.parent)
    return out


def copies(app):
    """The plugin copies this app runs, with their versions."""
    if app == 'claude' and not apps.claude_installed(): return set()
    where = {'claude': apps.CLAUDE / 'plugins/cache/fleet-local/fleet', 'codex': apps.CODEX / 'plugins/cache/fleet-local/fleet', 'antigravity': apps.AGY / 'plugins/fleet'}[app]
    paths = [where / 'plugin.json'] if app == 'antigravity' else where.glob(f"*/.{'codex' if app == 'codex' else 'claude'}-plugin/plugin.json")
    return {d['version'] for p in paths if not (app == 'claude' and (p.parent.parent / '.orphaned_at').exists()) and isinstance(d := read_json(p), dict) and isinstance(d.get('version'), str)}


def _tree_differs(src, dst):
    """True when two files or directories differ in content or membership."""
    try:
        if src.is_file():
            return not dst.is_file() or src.read_bytes() != dst.read_bytes()
        if not dst.is_dir(): return True
        src_files = {f.relative_to(src) for f in src.rglob('*') if not f.is_dir() and not any(x in f.parts for x in _IGNORE)}
        dst_files = {f.relative_to(dst) for f in dst.rglob('*') if not f.is_dir() and not any(x in f.parts for x in _IGNORE)}
        if src_files != dst_files: return True
        return any((src / rel).read_bytes() != (dst / rel).read_bytes() for rel in src_files)
    except OSError:
        return True


def behind(app):
    """True when the installed plugin copy drifted from this checkout."""
    dirs = _installed_dirs(app)
    skip = {'antigravity': ('hooks', '.claude-plugin', '.codex-plugin'), 'codex': ('plugin.json',), 'claude': ()}[app]
    if not dirs: return False
    for where in dirs:
        for name in apps.BUNDLE:
            if name in skip: continue
            src, dst = ROOT / name, where / name
            if not src.exists(): continue
            if _tree_differs(src, dst): return True
    return False


def _resolve_export(val, top=False):
    if val is None: return _NULL
    if isinstance(val, str):
        if not val.startswith('./') or '..' in val.split('/'): return None
        return val
    if isinstance(val, list):
        for item in val:
            r = _resolve_export(item, top=False)
            if r is _NULL: continue
            if r: return r
        return None
    if isinstance(val, dict):
        has_dot = any(isinstance(k, str) and k.startswith('.') for k in val)
        all_dot = bool(val) and all(isinstance(k, str) and k.startswith('.') for k in val)
        if top and has_dot:
            if not all_dot: return None
            return _resolve_export(val['.'], top=False) if '.' in val else None
        if has_dot: return None
        for k, sub in val.items():
            if k in ('node', 'import', 'default'):
                r = _resolve_export(sub, top=False)
                if r is _NULL: return _NULL
                if r: return r
    return None


def opencode_entry(folder):
    """True when package.json resolves to a readable entry file inside folder."""
    pkg = read_json(folder / 'package.json')
    if not isinstance(pkg, dict): return False
    if 'exports' in pkg and pkg['exports'] is not None:
        raw = _resolve_export(pkg['exports'], top=True)
        target = raw if isinstance(raw, str) else None
    else:
        target = pkg.get('main') if isinstance(pkg.get('main'), str) else None
    if not target: return False
    try:
        if Path(target).is_absolute(): return False
        root = folder.resolve()
        entry = (root / target).resolve()
        return entry.is_file() and entry.is_relative_to(root) and os.access(entry, os.R_OK)
    except (OSError, ValueError):
        return False


def opencode_behind(folder):
    """True when the OpenCode plugin copy differs from this checkout."""
    src = ROOT / 'opencode-plugin'
    try:
        if folder.resolve() == src.resolve(): return False
    except OSError:
        return True
    return _tree_differs(src / 'package.json', folder / 'package.json') or _tree_differs(src / 'src', folder / 'src')


def _opencode_enabled(cfg, plug):
    plugins = cfg.get('plugins') if isinstance(cfg, dict) else None
    if not isinstance(plugins, list): return False
    try: plug_real = plug.resolve() if plug.exists() else None
    except OSError: plug_real = None
    for item in plugins:
        if not isinstance(item, str) or not item: continue
        p = Path(item).expanduser()
        if p == plug: return True
        try:
            if plug_real and p.exists() and p.resolve() == plug_real: return True
        except OSError: continue
    return False


def wrong(app, want_rules=None):
    out = []; page = apps.APPS[app]['rules']()
    if want_rules is None:
        try: want_rules = rules()
        except OSError: want_rules = None
    if want_rules is not None and read(page) != want_rules: out.append(f'{short(page)} is not the current rules page')
    ver = version()
    if app in ('claude', 'codex', 'antigravity') and ver != '?':
        if ver not in copies(app): out.append(f'its plugin is not version {ver}')
        else:
            if (app == 'claude' and not apps.claude_enabled()) or (app == 'antigravity' and not apps.agy_enabled()): out.append('its plugin is disabled')
            if behind(app): out.append('its plugin is behind this checkout')
    if app == 'opencode':
        cfg_file = next((apps.OPENCODE / n for n in ('opencode.jsonc', 'opencode.json') if (apps.OPENCODE / n).is_file()), None)
        plug = apps.OPENCODE / 'plugins/fleet-opencode'
        if cfg_file is None: out.append('its plugin is not switched on')
        else:
            try: raw = cfg_file.read_text(encoding='utf-8')
            except (OSError, UnicodeDecodeError): raw = None
            try: cfg = apps.plain(raw) if raw and raw.strip() else None
            except ValueError: cfg = None
            if not isinstance(cfg, dict): out.append('its settings file cannot be read')
            elif not _opencode_enabled(cfg, plug) or not (plug / 'package.json').is_file(): out.append('its plugin is not switched on')
            elif not opencode_entry(plug): out.append('its plugin entry is missing')
            elif opencode_behind(plug): out.append('its plugin is behind this checkout')
    return out


def _probe_prompt(rule_texts):
    for text in rule_texts:
        m = re.match(r'when:\s*(.*?)(?:\s*\|\s*.*)?\n', text)
        if not m: continue
        for tok in re.split(r'\|', m[1]):
            word = re.sub(r'[\?\*\+]', '', tok).strip()
            if re.fullmatch(r'[A-Za-z][A-Za-z0-9 -]{1,24}', word): return f'work on {word}', True
    return 'make the dashboard page nicer', False


def hook(prompt='make the dashboard page nicer', expect_say=True, session='status'):
    """The hook answers a request the way an app would ask it."""
    done = subprocess.run([sys.executable, '-I', str(ROOT / 'fleet/hooks.py'), 'prompt', '--format', 'opencode'], input=json.dumps({'sessionID': session, 'prompt': prompt, 'cwd': str(HOME), 'helper': True}), capture_output=True, text=True, timeout=20)
    if done.returncode != 0: return False
    try: data = json.loads(done.stdout)
    except ValueError: return False
    if not isinstance(data, dict) or 'say' not in data: return False
    return bool(data['say']) if expect_say else isinstance(data['say'], str)


def _clear_status(session='status'):
    try: (state_dir() / 'context' / f'{session}.json').unlink(missing_ok=True); return True
    except OSError: return False


def _read_rules():
    vroot = vault_root()
    try: list(vroot.iterdir())
    except FileNotFoundError: return [], None
    except OSError as e: return None, str(e)
    folder = vroot / 'rules'
    try: entries = sorted(folder.iterdir())
    except FileNotFoundError: return [], None
    except OSError as e: return None, str(e)
    try: return [p.read_text(encoding='utf-8', errors='replace') for p in entries if p.suffix == '.md' and p.is_file()], None
    except OSError as e: return None, str(e)


def main(argv):
    bad = 0; ver = version()
    if ver == '?':
        print(f'Fleet (could not read {short(ROOT / "plugin.json")}) in {short(ROOT)}, memory in {short(vault_root())}'); bad += 1
    else:
        print(f'Fleet {ver} in {short(ROOT)}, memory in {short(vault_root())}')
    try: want_rules = rules()
    except OSError: want_rules = None
    for app in apps.APPS:
        if not apps.here(app): continue
        faults = wrong(app, want_rules); bad += bool(faults); print(f"{app}: {'live' if not faults else '; '.join(faults)}")
    texts, err = _read_rules()
    topic_texts = [t for t in (texts or ()) if t.startswith('when: ')]
    probe, expect = _probe_prompt(topic_texts)
    sid = 'status' if _clear_status('status') else f'status-probe-{os.getpid()}'
    ok = hook(probe, expect_say=expect, session=sid); _clear_status(sid)
    rules_note = f'could not read {short(vault_root() / "rules")}: {err}' if err else f'{len(topic_texts)} rule pages by kind of work'
    print(f"the hook: {'answers' if ok else 'gives nothing'}; {rules_note}"); bad += (not ok) + bool(err)
    if bad: print('To mend it: fleet setup')
    return 1 if bad else 0
