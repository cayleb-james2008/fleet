"""fleet setup: Fleet in every agent app on this computer. Everything it changes is kept first, so it can be put back.

  fleet setup [--apps claude,codex,antigravity,opencode,freebuff] [--dry-run]
  fleet setup --restore FOLDER        undo one setup; the folder is printed at its end
The rules are written once, to ~/.agents/AGENTS.md: CORE.md, then your own from <vault>/rules/owner.md. Every app reads that file."""
import argparse, os, sys, time
from pathlib import Path
from ..store import HOME, ROOT, read, short, state_dir, told, vault_root
from . import apps
from .journal import Journal, exists, restore

START = {'Home.md': '# Memory\nOne note per project in `projects/`, rules by kind of work in `rules/`, open work in `runs/`.\n',
         'rules/screens.md': '''when: dashboards?|ui|ux|front ?end|web ?(?:site|app|page)s?|pages?|screens?|buttons?|menus?|layout|css|html
# Screens: apps, dashboards, websites
Look for each of these in your own pictures before "done" (`fleet look PAGE`):
- Blank areas, a lone dash, "no data". Trace each to its cause and fill it; what cannot be filled goes.
- A control that does nothing: click every button, open every menu, drag every divider, type in every field.
- Text that spills, overlaps or gets cut; code words and ids in the user's face.
'''}


def _read_owner(own):
    try: return own.read_text(encoding='utf-8', errors='replace')
    except FileNotFoundError: return ''


def rules(**new):
    """The one page every app reads. `core`, `owner`: the text of that half as it would be."""
    own = vault_root() / 'rules/owner.md'
    owner_text = new['owner'] if 'owner' in new else _read_owner(own)
    parts = [told(t).rstrip() for t in (new.get('core') or read(ROOT / 'CORE.md'), owner_text) if t]
    return f'<!-- Built by `fleet setup` from CORE.md and {short(own)}: edit those, not this file. -->\n' + '\n\n'.join(parts) + '\n'


def vault(journal):
    """A first memory for somebody who has none; an existing one stays as it is."""
    root = vault_root()
    try:
        entries = list(root.iterdir())
    except FileNotFoundError:
        entries = []
    if entries and any(p.is_file() for p in root.rglob('*')): return
    for name, text in START.items(): journal.replace(root / name, text=text)
    for name in ('projects', 'runs', 'references'):
        if not journal.dry_run: (root / name).mkdir(parents=True, exist_ok=True)


def command(journal):
    name = HOME / '.local/bin' / ('fleet.cmd' if sys.platform == 'win32' else 'fleet')
    text = f'@python "{ROOT / "harness.py"}" %*\n' if sys.platform == 'win32' else f'#!/bin/sh\nexec python3 "{ROOT / "harness.py"}" "$@"\n'
    journal.replace(name, text=text)
    if name.is_file() and not journal.dry_run: name.chmod(0o755)


def _backup_dir(given):
    if given: return given.expanduser().resolve()
    base = state_dir() / 'install-backups' / time.strftime('%Y%m%d-%H%M%S')
    cand, n = base, 1
    while cand.exists(): cand, n = base.with_name(f'{base.name}-{n}'), n + 1
    return cand.resolve()


def main(argv):
    p = argparse.ArgumentParser(prog='fleet setup', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--apps', default=','.join(apps.APPS)); p.add_argument('--dry-run', action='store_true'); p.add_argument('--backup-dir', type=Path); p.add_argument('--restore', type=Path); o = p.parse_args(argv)
    if o.restore: return restore(o.restore.expanduser().resolve(), o.dry_run)
    want = [a for a in o.apps.split(',') if a]; strange = set(want) - set(apps.APPS)
    if strange: p.error('unknown apps: ' + ', '.join(sorted(strange)))
    journal = Journal(_backup_dir(o.backup_dir), o.dry_run)
    vault(journal); page = HOME / '.agents/AGENTS.md'; journal.replace(page, text=rules())
    for d in sorted(p for p in (ROOT / 'skills').glob('*') if (p / 'SKILL.md').is_file()):
        to = HOME / '.agents/skills' / d.name
        if not exists(to) or to.is_symlink(): journal.replace(to, link=d)  # a real folder of the same name is the user's own
    found = [a for a in want if apps.here(a)]
    for app in found:
        print(f'== {app}'); apps.sweep(journal, app); journal.replace(apps.APPS[app]['rules'](), link=page); getattr(apps, app)(journal)
    apps.sweep(journal, None); command(journal)
    print('\nIn: ' + (', '.join(found) or 'no app found') + (f". Not on this computer: {', '.join(a for a in want if a not in found)}." if len(found) < len(want) else '.'))
    if not o.dry_run: print(f'Restart the apps to load it. To undo: fleet setup --restore {short(journal.directory)}')
    if str(HOME / '.local/bin') not in os.environ.get('PATH', '').split(os.pathsep): print(f"Put {short(HOME / '.local/bin')} on your PATH, so agents can call `fleet`.")
    return 1 if journal.failures else 0