#!/usr/bin/env python3
"""Make Fleet (harness + swarm workbench) the default for local agent apps, reversibly.

Writes one shared rule file (CORE.md plus your private overlay) to ~/.agents/AGENTS.md,
links each app's instruction file to it, and registers the plugin through each app's own
CLI. Every change is backed up and journalled; --restore puts it back.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import install_apps  # noqa: E402
import install_freebuff  # noqa: E402
import install_opencode  # noqa: E402
import install_stolos  # noqa: E402
from install_journal import Journal, exists, restore  # noqa: E402
from install_names import APPS, LEGACY, MARKET, NAME, PLUGIN, PLUGIN_ID  # noqa: E402,F401


def desktop_config(home):
    """Claude Desktop (Chat and Cowork) reads MCP servers from here; it has no plugins."""
    return Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config') / 'Claude' / 'claude_desktop_config.json'


def rules_target(home, where, app):
    """The instruction file each app reads; Freebuff reads ~/.AGENTS.md and Stolos reads ~/.agents/AGENTS.md directly."""
    if app == 'freebuff':
        return install_freebuff.rules_path(home)
    if app == 'stolos':
        return where['shared']
    return where[app] / ('CLAUDE.md' if app == 'claude' else 'AGENTS.md')


sys.path.insert(0, str(PLUGIN))
from harness_runtime.core import vault_root  # noqa: E402


def _owner_overlay(config):
    """The private overlay: the vault's rules/owner.md when the user keeps a vault, else the config copy."""
    in_vault = vault_root() / 'rules' / 'owner.md'
    return in_vault if in_vault.is_file() else config / 'unified-harness' / 'owner.md'


def locations(home):
    config = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config')
    data = Path(os.environ.get('XDG_DATA_HOME') or home / '.local' / 'share')
    return {
        'home': home,
        'shared': home / '.agents' / 'AGENTS.md',
        'shared_skills': home / '.agents' / 'skills',
        'owner': _owner_overlay(config),
        'claude': Path(os.environ.get('CLAUDE_CONFIG_DIR') or home / '.claude'),
        'codex': Path(os.environ.get('CODEX_HOME') or home / '.codex'),
        'codex_market': data / LEGACY / 'codex-marketplace',
        'antigravity': home / '.gemini' / 'config',
        'opencode': config / 'opencode',
        'freebuff': config / 'freebuff-desktop',
        'stolos': install_stolos.data_dir(home),
    }


def shared_rules(where):
    """CORE.md plus the private overlay. A host's starter comment (Omarchy writes one into an empty file) is not
    carried over: once Fleet builds this file, edits belong in the sources the first line names."""
    parts = [(PLUGIN / 'CORE.md').read_text(encoding='utf-8').rstrip('\n')]
    if where['owner'].is_file():
        parts.append(where['owner'].read_text(encoding='utf-8').rstrip('\n'))
    owner = str(where['owner']).replace(str(Path.home()), '~', 1)
    note = f'<!-- Built by {NAME} setup from CORE.md and {owner}; edit those, not this file. -->\n'
    return note + '\n' + '\n\n'.join(parts) + '\n'


def install(journal, where, apps, retire):
    shared = where['shared']
    journal.replace(shared, text=shared_rules(where))
    skills = sorted(path.name for path in (PLUGIN / 'skills').iterdir() if (path / 'SKILL.md').is_file())
    for name in skills:
        shared_skill = where['shared_skills'] / name
        if exists(shared_skill) and not shared_skill.is_symlink():
            continue  # an app's own real folder of the same name is left alone
        target = PLUGIN / 'skills' / name
        if shared_skill.is_symlink() and shared_skill.resolve() == target.resolve():
            continue
        journal.replace(shared_skill, link=target)
    install_apps.link_shared_skills(journal, where, apps)
    for app in apps:
        binary = {'claude': 'claude', 'codex': 'codex', 'antigravity': 'agy', 'opencode': 'opencode',
                  'freebuff': 'freebuff-desktop', 'stolos': 'fleet-ide'}[app]
        if not shutil.which(binary):
            print(f'skip {app}: {binary} is not on PATH')
            continue
        print(f'== {app}')
        target = rules_target(where['home'], where, app)
        if target != shared:
            journal.replace(target, link=shared)
        if app == 'claude':
            install_apps.link_claude(journal, where)
        elif app == 'codex':
            install_apps.link_codex(journal, where)
        elif app == 'antigravity':
            install_apps.link_antigravity(journal, where)
        elif app == 'opencode':
            install_opencode.link(journal, where, skills, retire)
        elif app == 'freebuff':
            install_freebuff.merge_mcp(journal, install_freebuff.mcp_path(where['home']), PLUGIN)
        elif app == 'stolos':
            install_stolos.link(journal, where, PLUGIN)
        if retire and app not in ('freebuff', 'stolos'):
            install_apps.retire_replaced(journal, where, app, skills)


def command_line(journal, home=None):
    """`fleet` and `fleet-ui` from any shell."""
    bin_dir = (home or Path.home()) / '.local' / 'bin'
    cli_path = bin_dir / NAME
    journal.replace(cli_path, text=f'#!/bin/sh\nexec python3 "{PLUGIN / "harness.py"}" "$@"\n')
    if cli_path.is_file() and not journal.dry_run:
        cli_path.chmod(0o755)
    ui_path = bin_dir / 'fleet-ui'
    main_mjs = PLUGIN / 'sidecars' / 'fleet_pane' / 'main.mjs'
    journal.replace(ui_path, text=f'#!/bin/sh\nexec node "{main_mjs}" --standalone "$@"\n')
    if ui_path.is_file() and not journal.dry_run:
        ui_path.chmod(0o755)


def desktop(journal, home):
    """Claude Desktop Chat and Cowork get the memory and other MCP tools only; keep every other server as it is."""
    path = desktop_config(home)
    if not path.parent.is_dir():
        return
    try:
        doc = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
        servers = doc.setdefault('mcpServers', {})
    except (ValueError, AttributeError) as exc:
        journal.failures.append(f'{path}: not changed, unreadable: {exc}')
        print('  FAILED ' + journal.failures[-1], file=sys.stderr)
        return
    servers.pop('unified-harness', None)
    servers.pop('pharos', None)
    servers[NAME] = {'command': '/usr/bin/python3', 'args': [str(PLUGIN / 'harness.py'), 'mcp']}
    journal.replace(path, text=json.dumps(doc, indent=2) + '\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apps', default=','.join(APPS), help='comma-separated: ' + ', '.join(APPS))
    parser.add_argument('--retire', action='store_true', help='also move aside the older skills and roles this replaces')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--no-memory', action='store_true', help='do not set up the local Hindsight memory service')
    parser.add_argument('--backup-dir', type=Path)
    parser.add_argument('--restore', type=Path, metavar='BACKUP_DIR')
    args = parser.parse_args(argv)
    if args.restore:
        return restore(args.restore.resolve(), args.dry_run)
    apps = [name for name in args.apps.split(',') if name]
    unknown = sorted(set(apps) - set(APPS))
    if unknown:
        parser.error(f'unknown apps: {", ".join(unknown)}')
    home = Path.home()
    backup = (args.backup_dir or home / '.local' / 'share' / LEGACY / 'install-backups'
              / time.strftime('%Y%m%d-%H%M%S')).resolve()
    journal = Journal(backup, args.dry_run)
    where = locations(home)
    if not where['owner'].is_file():
        print(f'note: no private overlay at {where["owner"]}; installing CORE.md alone')
    install(journal, where, apps, args.retire)
    command_line(journal, home)
    desktop(journal, home)
    if not args.no_memory:
        import hindsight_setup
        if hindsight_setup.setup(args.dry_run):
            journal.failures.append('hindsight setup')
    if not args.dry_run:
        print(f'Backup and journal: {backup}\nUndo: python3 {Path(__file__).resolve()} --restore {backup}')
    return 1 if journal.failures else 0


if __name__ == '__main__':
    sys.exit(main())
