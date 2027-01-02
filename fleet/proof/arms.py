"""One harness as two folders: home/ (what lies in the home folder) and config/ (Antigravity's own folder).

`plain` is no harness at all. `fleet` is this checkout with the vault. `no-<part>` is that without one part; hard lines stay."""
import json, re, shutil, subprocess, threading
from pathlib import Path
from ..store import HOME, ROOT, read, vault_root
from ..words import PRIVATE as KEYS

PARTS = {'rules': 'the always-on rules, but for the hard lines', 'topics': 'the rules by kind of work', 'project': 'finding the project and its note', 'words': 'their words back after a memory cut',
         'skills': 'the skills', 'helpers': 'the helper roles', 'commands': 'fleet look, case, learn'}
MEMORY = ('projects', 'runs', 'Home.md', 'trading', 'methods', 'notes')  # as it stood on the day of the case
NOW = ('rules', 'decisions.md', 'lessons.md')                            # part of the harness: as it is now


ONE = threading.Lock()


def skip(folder, names): return [n for n in names if n in ('.git', 'node_modules', '__pycache__') or KEYS.search(n)]  # keys and secrets never go in a room
def hard_lines(text): return '# Rules\n\n' + '\n'.join(re.findall(r'(?ms)^## Hard lines\n.*?(?=^#{1,2} |\Z)|^- Hard lines, [^\n]*', text))
def rules_text(): return read(HOME / '.agents/AGENTS.md')


def build(dest, off=(), rules=None, skills=None, edit=None, root=ROOT, vault=None):
    """`skills`: folders to put on the shelf instead of the installed ones; `edit`: {path in the vault, or AGENTS.md: new text}."""
    dest, vault = Path(dest), Path(vault or vault_root()); shutil.rmtree(dest, ignore_errors=True); h, c = dest / 'home', dest / 'config'; plug = c / 'plugins/fleet'
    for d in (h / '.agents/skills', h / '.config/unified-harness', h / '.local/bin', c / 'skills', plug): d.mkdir(parents=True)
    text = (edit or {}).get('AGENTS.md') or rules or rules_text()
    if 'rules' in off: text = hard_lines(text)
    for f in (c / 'AGENTS.md', h / '.agents/AGENTS.md'): f.write_text(text)
    guard = HOME / '.gemini/config/hooks.json'; (c / 'hooks.json').write_text(read(guard, '{}')); (c / 'mcp_config.json').write_text('{"mcpServers": {}}\n')
    for path in set(re.findall(r'(/[^"\s]+\.py)', read(guard))):  # the guard's own program
        to = h / Path(path).relative_to(HOME) if Path(path).is_relative_to(HOME) else None
        if to and Path(path).is_file(): to.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(path, to)
    shutil.copytree(root / 'fleet', plug / 'fleet', ignore=skip); shutil.copyfile(root / 'plugin.json', plug / 'plugin.json'); shutil.copyfile(root / 'harness.py', plug / 'harness.py')
    hooks = json.loads(read(root / 'hooks.json')); mine = hooks['fleet-harness']
    if {'topics', 'project', 'words'} <= set(off): mine.pop('PreInvocation', None)
    elif 'words' in off:
        (plug / '.no-words').touch()
        for entry in mine.get('PreInvocation', ()):
            if isinstance(entry, dict) and 'command' in entry: entry['command'] += ' --no-words'
    (plug / 'hooks.json').write_text(json.dumps(hooks))
    if 'helpers' not in off: shutil.copytree(root / 'agents', plug / 'agents')
    if 'commands' not in off: f = h / '.local/bin/fleet'; f.write_text(f'#!/bin/sh\nexec python3 "{HOME}/.gemini/config/plugins/fleet/harness.py" "$@"\n'); f.chmod(0o755)
    if 'skills' not in off:
        for s in skills if skills is not None else sorted(p for p in (HOME / '.agents/skills').iterdir() if (p / 'SKILL.md').is_file()):
            for to in (c / 'skills', h / '.agents/skills'): shutil.copytree(Path(s).resolve(), to / Path(s).name, ignore=skip, dirs_exist_ok=True)
    v = h / vault.relative_to(HOME); v.mkdir(parents=True); (h / '.config/unified-harness/vault').write_text(f'{vault}\n')
    for n in NOW:
        src = vault / n
        if n == 'rules' and 'topics' in off: continue
        if src.is_dir(): shutil.copytree(src, v / n, ignore=skip)
        elif src.is_file(): shutil.copyfile(src, v / n)
    for n, new in (edit or {}).items():
        if n == 'AGENTS.md' or ('topics' in off and n.startswith('rules/')): continue  # a part that is out stays out
        (v / n).parent.mkdir(parents=True, exist_ok=True); (v / n).write_text(new)
    if 'project' in off: (dest / 'no-memory').touch()
    return dest


def memory(day, into, vault=None):
    """The vault's projects and run pages as they stood before that day, from its own git history; today's when it keeps none."""
    vault = Path(vault or vault_root()); out = Path(into) / (day or 'now')
    with ONE:  # many runs ask for the same day at once
        if not out.is_dir(): shutil.rmtree(out.with_name(out.name + '.new'), ignore_errors=True); then(day, vault, out.with_name(out.name + '.new')).rename(out)
    return out


def then(day, vault, out):
    v = out / vault.relative_to(HOME); v.mkdir(parents=True); git = lambda *a: subprocess.run(['git', '-C', str(vault), *a], capture_output=True)
    commit = git('rev-list', '-1', f'--before={day} 00:00', 'HEAD').stdout.decode().strip() if day else ''
    have = [n for n in MEMORY if commit and git('cat-file', '-e', f'{commit}:{n}').returncode == 0]
    if have: subprocess.run(['tar', '-x', '-C', str(v)], input=git('archive', commit, *have).stdout, check=True)
    else:
        for n in MEMORY:
            if (vault / n).is_dir(): shutil.copytree(vault / n, v / n, ignore=skip)
            elif (vault / n).is_file(): shutil.copyfile(vault / n, v / n)
    for p in (vault / 'projects').glob('*.md'):  # what they call a project is part of finding it, not of that day's knowledge
        aka = re.findall(r'(?m)^(?:aka|kind): .+$', read(p)[:2500]); old = v / 'projects' / p.name
        if aka and old.is_file() and not re.search(r'(?m)^aka: ', read(old)[:2500]) and read(old).startswith('---\n'): old.write_text('---\n' + '\n'.join(aka) + '\n' + read(old)[4:])
    return out