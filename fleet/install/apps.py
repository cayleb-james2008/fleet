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
    if 'harness.py' in json.dumps((doc.get('mcpServers') or {}).get('fleet', '')):
        doc['mcpServers'].pop('fleet'); journal.replace(f, text=json.dumps(doc, indent=2) + '\n')


def skill_links(journal, home):
    """One link per skill for Claude and Antigravity, which have a folder of their own. Fleet's own skills come with its plugin."""
    own = {p.name for p in (ROOT / 'skills').glob('*')}
    for d in sorted((SHARED / 'skills').glob('*')):
        to = home / 'skills' / d.name
        if (d / 'SKILL.md').is_file() and d.name not in own and (not to.exists() or to.is_symlink()): journal.replace(to, link=d)


def claude(journal):
    run = lambda *a, **k: journal.run(['claude', 'plugin', *a], **k); skill_links(journal, CLAUDE)
    run('marketplace', 'add', str(ROOT), undo=['claude', 'plugin', 'marketplace', 'remove', MARKET]); run('marketplace', 'update', MARKET)
    run('install', PLUGIN, undo=['claude', 'plugin', 'uninstall', PLUGIN]); run('update', PLUGIN)


def codex(journal):
    market = env('XDG_DATA_HOME', HOME / '.local/share') / 'unified-agent-harness/codex-marketplace'
    def stage(dest):
        bundle(dest / 'plugins/fleet', without=('plugin.json',)); (dest / '.agents/plugins').mkdir(parents=True)
        (dest / '.agents/plugins/marketplace.json').write_text(json.dumps({'name': MARKET, 'interface': {'displayName': 'Fleet'}, 'plugins': [{'name': 'fleet', 'source': {'source': 'local', 'path': './plugins/fleet'}, 'policy': {'installation': 'AVAILABLE', 'authentication': 'ON_INSTALL'}, 'category': 'Productivity'}]}, indent=2) + '\n')
    journal.stage_dir(market, stage)
    journal.run(['codex', 'plugin', 'marketplace', 'add', str(market)], undo=['codex', 'plugin', 'marketplace', 'remove', MARKET])
    journal.run(['codex', 'plugin', 'add', PLUGIN], undo=['codex', 'plugin', 'remove', PLUGIN])


def antigravity(journal):
    skill_links(journal, AGY)
    with tempfile.TemporaryDirectory(prefix='fleet-') as tmp:
        bundle(Path(tmp) / 'fleet', without=('hooks', '.claude-plugin', '.codex-plugin')); journal.run(['agy', 'plugin', 'install', str(Path(tmp) / 'fleet')], undo=['agy', 'plugin', 'uninstall', 'fleet'])


def freebuff(journal): pass  # reads ~/.agents/skills and its rules file by itself; its hooks are not given what was typed


def plain(text):
    """JSON with comments and trailing commas, read."""
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m[1] or '', text, flags=re.S)
    return json.loads(re.sub(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])', lambda m: m[1] or '', text) or '{}')


def edit(text, plugin, shell=None):
    """The settings with our plugin (and agent shell) in and the old tool server out, comments and all; None when that cannot be done safely."""
    try: want = plain(text); new = text
    except ValueError: return None
    if shell and 'shell' not in want: at = new.index('{') + 1; new = new[:at] + f'\n  "shell": {json.dumps(shell)}' + (',' if want else '') + new[at:]; want['shell'] = shell
    if plugin not in want.get('plugins', []):
        spot = re.search(r'"plugins"\s*:\s*\[', new); at = spot.end() if spot else new.index('{') + 1
        new = new[:at] + (json.dumps(plugin) + (', ' if want.get('plugins') else '') if spot else f'\n  "plugins": [{json.dumps(plugin)}]' + (',' if want else '')) + new[at:]
        want['plugins'] = [plugin, *want.get('plugins', [])]
    if 'harness.py' in json.dumps(want.get('mcp', {}).get('servers', {}).get('fleet', '')):
        new = re.sub(r'(?:[ \t]*//[^\n]*\n)*[ \t]*"fleet"\s*:\s*\{[^{}]*\},?[ \t]*\n?', '', new, count=1); want['mcp']['servers'].pop('fleet')
    try: return new if plain(new) == want else None
    except ValueError: return None


def opencode(journal):
    link = OPENCODE / 'plugins/fleet-opencode'; journal.replace(link, link=ROOT / 'opencode-plugin')
    for role in sorted((ROOT / 'agents').glob('*.md')): journal.replace(OPENCODE / 'agents' / role.name, link=role)
    f = next((OPENCODE / n for n in ('opencode.jsonc', 'opencode.json') if (OPENCODE / n).is_file()), OPENCODE / 'opencode.json')
    new = edit(read(f, '{}'), str(link), shell.install(journal))
    if new is None: journal.fail(f'{f}: add "{link}" to "plugins" by hand; it could not be done without touching the rest')
    elif new != read(f, '{}'): journal.replace(f, text=new)