"""How each app is told: its plugin, its links, its settings. Every change goes through the journal."""
import json, os, re, shutil, tempfile
from pathlib import Path
from ..store import HOME, ROOT, read, read_json
from . import shell

env = lambda name, default: Path(os.environ.get(name) or default)
CONFIG = env('XDG_CONFIG_HOME', HOME / '.config'); CLAUDE = env('CLAUDE_CONFIG_DIR', HOME / '.claude'); CODEX = env('CODEX_HOME', HOME / '.codex'); AGY = HOME / '.gemini/config'; OPENCODE = CONFIG / 'opencode'
APPS = {'claude': {'program': 'claude', 'home': CLAUDE, 'rules': lambda: CLAUDE / 'CLAUDE.md'}, 'codex': {'program': 'codex', 'home': CODEX, 'rules': lambda: CODEX / 'AGENTS.md'},
        'antigravity': {'program': 'agy', 'home': AGY, 'rules': lambda: AGY / 'AGENTS.md'}, 'opencode': {'program': 'opencode', 'home': OPENCODE, 'rules': lambda: OPENCODE / 'AGENTS.md'},
        'freebuff': {'program': 'freebuff-desktop', 'home': CONFIG / 'freebuff-desktop', 'rules': lambda: HOME / '.AGENTS.md'}}
SHARED = HOME / '.agents'
BUNDLE = ('plugin.json', '.claude-plugin', '.codex-plugin', 'hooks.json', 'hooks', 'harness.py', 'fleet', 'agents', 'skills', 'CORE.md', 'LICENSE')
MARKET, PLUGIN = 'fleet-local', 'fleet@fleet-local'


def here(app):
    """Is this app on the computer? OpenCode's desktop app has no program on the PATH, only its settings folder."""
    return bool(shutil.which(APPS[app]['program'])) or app == 'opencode' and OPENCODE.is_dir()


def bundle(dest, without=()):
    """The plugin as the apps install it: only what runs."""
    dest.mkdir(parents=True, exist_ok=True)
    for name in BUNDLE:
        src = ROOT / name
        if name in without or not src.exists(): continue
        if src.is_dir(): shutil.copytree(src, dest / name, ignore=shutil.ignore_patterns('__pycache__', 'node_modules'), dirs_exist_ok=True)
        else: shutil.copy2(src, dest / name)


def sweep(journal, app):
    """Links of ours whose target is gone (a skill, role or plugin of an older version), and the old tool server."""
    home = APPS[app]['home'] if app else SHARED
    for folder in ('skills', 'agents', 'commands', 'plugins'):
        for p in sorted((home / folder).glob('*')) if (home / folder).is_dir() else ():
            if p.is_symlink() and not p.exists() and (str(ROOT) in os.readlink(p) or str(SHARED / 'skills') in os.readlink(p)): journal.retire(p)
    f = {None: SHARED / 'mcp.json', 'antigravity': AGY / 'mcp_config.json'}.get(app); doc = read_json(f, {}) if f else {}
    if isinstance(doc, dict) and isinstance(doc.get('mcpServers'), dict) and 'harness.py' in json.dumps(doc['mcpServers'].get('fleet', '')):
        doc['mcpServers'].pop('fleet'); journal.replace(f, text=json.dumps(doc, indent=2) + '\n')


def skill_links(journal, home):
    """One link per skill for Claude and Antigravity, which have a folder of their own. Fleet's own skills come with its plugin."""
    own = {p.name for p in (ROOT / 'skills').glob('*')}
    for d in sorted((SHARED / 'skills').glob('*')):
        to = home / 'skills' / d.name
        if (d / 'SKILL.md').is_file() and d.name not in own and (not to.exists() or to.is_symlink()): journal.replace(to, link=d)


_TOK = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*[\s\S]*?\*/')


def _mask(text): return _TOK.sub(lambda m: m[1] or re.sub(r'[^\n]', ' ', m[0]), text)


def _same_plugin(item, target):
    if not isinstance(item, str) or not item: return False
    p, t = Path(item).expanduser(), Path(target).expanduser()
    if p == t: return True
    try: return p.exists() and t.exists() and p.resolve() == t.resolve()
    except OSError: return False


def claude_installed():
    """True when Claude actually records Fleet as installed (not an orphaned cache)."""
    reg = CLAUDE / 'plugins/installed_plugins.json'
    if reg.is_file():
        d = read_json(reg)
        return isinstance(d, dict) and isinstance(d.get('plugins'), dict) and bool(d['plugins'].get(PLUGIN))
    cache = CLAUDE / 'plugins/cache/fleet-local/fleet'
    return cache.is_dir() and any(not (p.parent.parent / '.orphaned_at').exists() for p in cache.glob('*/.claude-plugin/plugin.json'))


def claude_enabled():
    d = read_json(CLAUDE / 'settings.json')
    return not (isinstance(d, dict) and isinstance(d.get('enabledPlugins'), dict) and d['enabledPlugins'].get(PLUGIN) is False)


def agy_enabled():
    d = read_json(AGY / 'config.json')
    return not (isinstance(d, dict) and isinstance(d.get('plugins'), dict) and isinstance(d['plugins'].get('fleet'), dict) and d['plugins']['fleet'].get('enabled') is False)


def claude(journal):
    run = lambda *a, **k: journal.run(['claude', 'plugin', *a], **k); skill_links(journal, CLAUDE)
    cache = CLAUDE / 'plugins/cache/fleet-local/fleet'
    had_market = MARKET in read(CLAUDE / 'plugins/known_marketplaces.json')
    had_plugin = claude_installed()
    run('marketplace', 'add', str(ROOT), undo=None if had_market else ['claude', 'plugin', 'marketplace', 'remove', MARKET]); run('marketplace', 'update', MARKET)
    if had_plugin:
        # back up healthy cache BEFORE uninstall (real claude stamps .orphaned_at on uninstall)
        if cache.is_dir(): journal.stage_dir(cache, lambda d: d.mkdir(parents=True, exist_ok=True))
        run('uninstall', PLUGIN)
        run('install', PLUGIN)
    else:
        if cache.is_dir(): journal.stage_dir(cache, lambda d: d.mkdir(parents=True, exist_ok=True))
        run('install', PLUGIN, undo=['claude', 'plugin', 'uninstall', PLUGIN]); run('update', PLUGIN)


def codex(journal):
    market = env('XDG_DATA_HOME', HOME / '.local/share') / 'unified-agent-harness/codex-marketplace'
    had = any((CODEX / 'plugins/cache/fleet-local/fleet').glob('*/.codex-plugin/plugin.json'))
    def stage(dest):
        bundle(dest / 'plugins/fleet', without=('plugin.json',)); (dest / '.agents/plugins').mkdir(parents=True)
        (dest / '.agents/plugins/marketplace.json').write_text(json.dumps({'name': MARKET, 'interface': {'displayName': 'Fleet'}, 'plugins': [{'name': 'fleet', 'source': {'source': 'local', 'path': './plugins/fleet'}, 'policy': {'installation': 'AVAILABLE', 'authentication': 'ON_INSTALL'}, 'category': 'Productivity'}]}, indent=2) + '\n')
    journal.stage_dir(market, stage)
    journal.run(['codex', 'plugin', 'marketplace', 'add', str(market)], undo=None if had else ['codex', 'plugin', 'marketplace', 'remove', MARKET])
    journal.run(['codex', 'plugin', 'add', PLUGIN], undo=None if had else ['codex', 'plugin', 'remove', PLUGIN])


def antigravity(journal):
    skill_links(journal, AGY); had = (AGY / 'plugins/fleet/plugin.json').is_file()
    with tempfile.TemporaryDirectory(prefix='fleet-') as tmp:
        bundle(Path(tmp) / 'fleet', without=('hooks', '.claude-plugin', '.codex-plugin')); journal.run(['agy', 'plugin', 'install', str(Path(tmp) / 'fleet')], undo=None if had else ['agy', 'plugin', 'uninstall', 'fleet'])
    if not agy_enabled(): journal.run(['agy', 'plugin', 'enable', 'fleet'])


def freebuff(journal): pass  # reads ~/.agents/skills and its rules file by itself; its hooks are not given what was typed


def plain(text):
    """JSON with comments and trailing commas, read."""
    text = text.lstrip('\ufeff')
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m[1] or '', text, flags=re.S)
    return json.loads(re.sub(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])', lambda m: m[1] or '', text) or '{}')


def edit(text, plugin, shell=None):
    """The settings with our plugin (and agent shell) in and the old tool server out, comments and all; None when that cannot be done safely."""
    try: want = plain(text); new = text
    except ValueError: return None
    masked = _mask(new)
    if not isinstance(want, dict) or '{' not in masked: return None
    if 'plugins' in want and not isinstance(want['plugins'], list): return None
    if shell and 'shell' not in want: at = masked.index('{') + 1; new = new[:at] + f'\n  "shell": {json.dumps(shell)}' + (',' if want else '') + new[at:]; want['shell'] = shell; masked = _mask(new)
    if not any(_same_plugin(x, plugin) for x in want.get('plugins', [])):
        spot = re.search(r'"plugins"\s*:\s*\[', masked); at = spot.end() if spot else masked.index('{') + 1
        new = new[:at] + (json.dumps(plugin) + (', ' if want.get('plugins') else '') if spot else f'\n  "plugins": [{json.dumps(plugin)}]' + (',' if want else '')) + new[at:]
        want['plugins'] = [plugin, *want.get('plugins', [])]
    mcp = want.get('mcp'); servers = mcp.get('servers') if isinstance(mcp, dict) else None
    if isinstance(servers, dict) and 'harness.py' in json.dumps(servers.get('fleet', '')):
        new = re.sub(r'(?:[ \t]*//[^\n]*\n)*[ \t]*"fleet"\s*:\s*\{[^{}]*\},?[ \t]*\n?', '', new, count=1); servers.pop('fleet')
    try: return new if plain(new) == want else None
    except ValueError: return None


def opencode(journal):
    link = OPENCODE / 'plugins/fleet-opencode'; journal.replace(link, link=ROOT / 'opencode-plugin')
    for role in sorted((ROOT / 'agents').glob('*.md')): journal.replace(OPENCODE / 'agents' / role.name, link=role)
    f = next((OPENCODE / n for n in ('opencode.jsonc', 'opencode.json') if (OPENCODE / n).is_file()), OPENCODE / 'opencode.json')
    if f.exists():
        try: current = f.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):
            journal.fail(f'{f}: could not read settings; add "{link}" to "plugins" by hand'); return
    else:
        current = '{}'
    new = edit(current, str(link), shell.install(journal))
    if new is None: journal.fail(f'{f}: add "{link}" to "plugins" by hand; it could not be done without touching the rest')
    elif new != current: journal.replace(f, text=new)