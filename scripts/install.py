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
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import install_freebuff  # noqa: E402
PLUGIN = Path(__file__).resolve().parent.parent
MARKET_ROOT = PLUGIN
NAME = 'fleet'
# Preserve the shared per-user state folder name so memory, lessons, and library carry over.
LEGACY = 'unified-agent-harness'
MARKET = 'fleet-local'
PLUGIN_ID = f'{NAME}@{MARKET}'
LEGACY_IDS = ('pharos@unified-harness-local', 'unified-agent-harness@unified-harness-local')
LEGACY_AGY_PLUGINS = ('pharos', 'unified-agent-harness')
APPS = ('claude', 'codex', 'antigravity', 'opencode', 'freebuff')
REPLACED_SKILLS = ('100x', 'codeguard', 'cold-scale-security-audit', 'github-hygiene', 'harness-squared',
                   'house-frontend', 'hyper-rsi-engine', 'omni-loop', 'pharos', 'sota-radar',
                   'swarm-ship-protocol', 'ultra-design', 'ultra-loop')
REPLACED_AGENTS = ('architect.md', 'verifier.md')
REPLACED_AGY_PLUGINS = ('autonomy-core',)
COMMAND = ('---\ndescription: Check Fleet is live in this app, or run a goal the Fleet way\n---\n'
           f'Load the `{NAME}` skill and follow it. Arguments: $ARGUMENTS\n')

BUNDLE_ITEMS = (
    'plugin.json',
    '.claude-plugin',
    '.codex-plugin',
    'CORE.md',
    'INSTALL.md',
    'harness.py',
    'harness_runtime',
    'scripts',
    'skills',
    'agents',
    'rules',
    'assets',
    'hooks.json',
    'hooks',
    'mcp.json',
    '.mcp.json',
    'mcp_config.json',
    'licenses',
    'THIRD-PARTY-NOTICES.md',
)


def desktop_config(home):
    """Claude Desktop (Chat and Cowork) reads MCP servers from here; it has no plugins."""
    return Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config') / 'Claude' / 'claude_desktop_config.json'


def rules_target(home, where, app):
    """The instruction file each app reads; Freebuff reads the hidden file in the home folder."""
    if app == 'freebuff':
        return install_freebuff.rules_path(home)
    return where[app] / ('CLAUDE.md' if app == 'claude' else 'AGENTS.md')


def mentions(path, text):
    try:
        return text in path.read_text(encoding='utf-8')
    except OSError:
        return False


def exists(path):
    return path.exists() or path.is_symlink()


def remove(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def copy_aside(path, destination):
    """Copy a file, link or folder without following links."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if path.is_dir() and not path.is_symlink():
        shutil.copytree(path, destination, symlinks=True)
    else:
        shutil.copy2(path, destination, follow_symlinks=False)


def stage_plugin_bundle(dest: Path, *, include_marketplace=False, include_sidecar=True):
    """Copy only runtime Fleet plugin files into dest (never .git, frontend/node_modules, or tests)."""
    dest.mkdir(parents=True, exist_ok=True)
    ignore = shutil.ignore_patterns('__pycache__', '*.pyc', 'node_modules', '.git')
    for item in BUNDLE_ITEMS:
        src = PLUGIN / item
        if not src.exists():
            continue
        dst = dest / item
        if src.is_dir():
            shutil.copytree(src, dst, ignore=ignore, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst)

    if include_sidecar:
        sidecar_src = PLUGIN / 'sidecars' / 'fleet_pane'
        if sidecar_src.is_dir():
            sidecar_dst = dest / 'sidecars' / 'fleet_pane'
            shutil.copytree(
                sidecar_src,
                sidecar_dst,
                ignore=shutil.ignore_patterns('__pycache__', '*.pyc', 'node_modules', 'test', '.scratch'),
                dirs_exist_ok=True,
            )

    if include_marketplace and (PLUGIN / '.agents').is_dir():
        shutil.copytree(PLUGIN / '.agents', dest / '.agents', ignore=ignore, dirs_exist_ok=True)


def stage_codex_marketplace(dest: Path):
    """Stage a Codex marketplace pointing to plugins/<NAME> without Antigravity's root plugin.json."""
    plugin_dest = dest / 'plugins' / NAME
    stage_plugin_bundle(plugin_dest, include_marketplace=False, include_sidecar=False)
    (plugin_dest / 'plugin.json').unlink(missing_ok=True)
    market_src = PLUGIN / '.agents' / 'plugins' / 'marketplace.json'
    market_dst = dest / '.agents' / 'plugins' / 'marketplace.json'
    market_dst.parent.mkdir(parents=True, exist_ok=True)
    doc = json.loads(market_src.read_text(encoding='utf-8'))
    for entry in doc.get('plugins', []):
        if isinstance(entry, dict) and entry.get('name') == NAME:
            entry['source'] = {'source': 'local', 'path': f'./plugins/{NAME}'}
    market_dst.write_text(json.dumps(doc, indent=2) + '\n', encoding='utf-8')


class Journal:
    def __init__(self, directory, dry_run):
        self.directory = directory
        self.dry_run = dry_run
        self.entries = []
        self.failures = []
        if not dry_run:
            if (directory / 'manifest.json').exists():
                raise SystemExit(f'{directory} already holds a manifest; choose a new --backup-dir')
            (directory / 'files').mkdir(parents=True, exist_ok=True)
            os.chmod(directory, 0o700)

    def say(self, text):
        print(('would ' if self.dry_run else '') + text)

    def record(self, entry):
        self.entries.append(entry)
        (self.directory / 'manifest.json').write_text(json.dumps(self.entries, indent=2) + '\n', encoding='utf-8')

    def slot(self, path):
        return self.directory / 'files' / f'{len(self.entries):03d}-{path.name}'

    def replace(self, path, *, text=None, link=None):
        """Put a file or a symlink at path, keeping what was there."""
        if link is not None and path.is_symlink() and os.readlink(path) == str(link):
            return
        if text is not None and path.is_file() and not path.is_symlink() and path.read_text(encoding='utf-8') == text:
            return
        self.say(f'link {path} -> {link}' if link is not None else f'write {path}')
        if self.dry_run:
            return
        saved = None
        if exists(path):
            saved = self.slot(path)
            copy_aside(path, saved)
        self.record({'op': 'replace', 'path': str(path), 'saved': str(saved) if saved else None})
        path.parent.mkdir(parents=True, exist_ok=True)
        if exists(path):
            remove(path)
        if link is not None:
            path.symlink_to(link)
        else:
            path.write_text(text, encoding='utf-8')

    def stage_dir(self, path, build_fn):
        """Stage a directory at path while journaling its previous state for --restore."""
        self.say(f'stage {path}')
        if self.dry_run:
            return
        saved = None
        if exists(path):
            saved = self.slot(path)
            copy_aside(path, saved)
        self.record({'op': 'replace', 'path': str(path), 'saved': str(saved) if saved else None})
        path.parent.mkdir(parents=True, exist_ok=True)
        if exists(path):
            remove(path)
        build_fn(path)

    def retire(self, path):
        """Move an old copy into the backup."""
        if not exists(path):
            return
        self.say(f'retire {path}')
        if self.dry_run:
            return
        saved = self.slot(path)
        self.record({'op': 'move', 'path': str(path), 'saved': str(saved)})
        shutil.move(str(path), str(saved))

    def append(self, path, block):
        current = path.read_text(encoding='utf-8') if path.exists() else ''
        if block.strip() in current:
            return
        self.say(f'append to {path}: {" ".join(block.split())}')
        if self.dry_run:
            return
        if path.exists():
            copy_aside(path, self.slot(path))
        self.record({'op': 'append', 'path': str(path), 'block': block})
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as stream:
            stream.write(block)

    def run(self, command, undo=None):
        self.say('run ' + ' '.join(command))
        if self.dry_run:
            return
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            self.failures.append(f'{" ".join(command)}: timed out')
            print('  FAILED ' + self.failures[-1], file=sys.stderr)
            return
        output = (done.stdout + done.stderr).strip()
        if done.returncode == 0:
            if undo:
                self.record({'op': 'run', 'undo': undo})
        elif 'already' not in output.lower():
            self.failures.append(f'{" ".join(command)}: exit {done.returncode}: {output[-400:]}')
            print('  FAILED ' + self.failures[-1], file=sys.stderr)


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


def link_shared_skills(journal, where, apps):
    """One skill folder for every app. OpenCode, Codex and Gemini read ~/.agents/skills natively; Claude and
    Antigravity get one link per skill. An app's own real folder of the same name is left alone."""
    shared = where['shared_skills']
    if not shared.is_dir():
        return
    own = {p.name for p in (PLUGIN / 'skills').iterdir() if (p / 'SKILL.md').is_file()}
    names = sorted(p.name for p in shared.iterdir() if (p / 'SKILL.md').is_file() and p.name not in own)
    for app in ('claude', 'antigravity'):
        if app not in apps:
            continue
        folder = where[app] / 'skills'
        off = set()
        if app == 'antigravity':
            try:
                off = set(json.loads((where[app] / 'skills.json').read_text(encoding='utf-8')).get('exclude', []))
            except (OSError, ValueError, AttributeError):
                off = set()
        for name in (n for n in names if n not in off):
            dest = folder / name
            if dest.exists() and not dest.is_symlink():
                continue
            if dest.is_symlink() and dest.resolve() == (shared / name).resolve():
                continue
            journal.replace(dest, link=shared / name)


def exclude_shared_skills(journal, manifest, names):
    """Antigravity also reads ~/.agents/skills; its manifest can switch skills off by name."""
    try:
        doc = json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else {'entries': []}
        present = doc.get('exclude', [])
        missing = [name for name in names if name not in present]
        if missing:
            journal.replace(manifest, text=json.dumps({**doc, 'exclude': present + missing}, indent=2) + '\n')
    except (ValueError, AttributeError, TypeError) as exc:
        journal.failures.append(f'{manifest}: not changed, unreadable: {exc}')
        print('  FAILED ' + journal.failures[-1], file=sys.stderr)


def dedup_claude_decisions_hook(journal, settings_path: Path):
    """Remove redundant manual SessionStart decisions_hook.py entries now owned by Fleet's plugin hooks."""
    if not settings_path.is_file():
        return
    try:
        doc = json.loads(settings_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return
    hooks = doc.get('hooks')
    if not isinstance(hooks, dict) or not isinstance(hooks.get('SessionStart'), list):
        return
    kept_groups = []
    changed = False
    for group in hooks['SessionStart']:
        if not isinstance(group, dict) or not isinstance(group.get('hooks'), list):
            kept_groups.append(group)
            continue
        remaining = [
            item for item in group['hooks']
            if not (isinstance(item, dict) and 'decisions_hook.py' in str(item.get('command', '')))
        ]
        if len(remaining) != len(group['hooks']):
            changed = True
        if remaining:
            kept_groups.append({**group, 'hooks': remaining})
    if not changed:
        return
    if kept_groups:
        hooks['SessionStart'] = kept_groups
    else:
        hooks.pop('SessionStart', None)
    if not hooks:
        doc.pop('hooks', None)
    journal.replace(settings_path, text=json.dumps(doc, indent=2) + '\n')


def dedup_antigravity_hooks(journal, hooks_path: Path):
    """Remove legacy stop-verification-gate from ~/.gemini/config/hooks.json; preserve unified-guard."""
    if not hooks_path.is_file():
        return
    try:
        doc = json.loads(hooks_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return
    if not isinstance(doc, dict) or 'stop-verification-gate' not in doc:
        return
    updated = {k: v for k, v in doc.items() if k != 'stop-verification-gate'}
    journal.replace(hooks_path, text=json.dumps(updated, indent=2) + '\n')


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
    link_shared_skills(journal, where, apps)
    for app in apps:
        home = where[app]
        binary = {'claude': 'claude', 'codex': 'codex', 'antigravity': 'agy', 'opencode': 'opencode',
                  'freebuff': 'freebuff-desktop'}[app]
        if not shutil.which(binary):
            print(f'skip {app}: {binary} is not on PATH')
            continue
        print(f'== {app}')
        journal.replace(rules_target(where['home'], where, app), link=shared)
        if app == 'claude':
            journal.run(['claude', 'plugin', 'marketplace', 'add', str(MARKET_ROOT)],
                        undo=['claude', 'plugin', 'marketplace', 'remove', MARKET])
            journal.run(['claude', 'plugin', 'marketplace', 'update', MARKET])
            journal.run(['claude', 'plugin', 'install', PLUGIN_ID], undo=['claude', 'plugin', 'uninstall', PLUGIN_ID])
            journal.run(['claude', 'plugin', 'update', PLUGIN_ID])
            for legacy_id in LEGACY_IDS:
                if mentions(home / 'settings.json', legacy_id):
                    journal.run(['claude', 'plugin', 'uninstall', legacy_id], undo=['claude', 'plugin', 'install', legacy_id])
            dedup_claude_decisions_hook(journal, home / 'settings.json')
        elif app == 'codex':
            codex_market = where['codex_market']
            journal.stage_dir(codex_market, stage_codex_marketplace)
            journal.run(['codex', 'plugin', 'marketplace', 'add', str(codex_market)],
                        undo=['codex', 'plugin', 'marketplace', 'remove', MARKET])
            journal.run(['codex', 'plugin', 'add', PLUGIN_ID], undo=['codex', 'plugin', 'remove', PLUGIN_ID])
            for legacy_id in LEGACY_IDS:
                if mentions(home / 'config.toml', f'[plugins."{legacy_id}"]'):
                    journal.run(['codex', 'plugin', 'remove', legacy_id], undo=['codex', 'plugin', 'add', legacy_id])
        elif app == 'antigravity':
            if journal.dry_run:
                journal.say(f'stage runtime Fleet bundle and run agy plugin install <staged>')
            else:
                with tempfile.TemporaryDirectory(prefix='fleet-agy-') as tmp:
                    staged = Path(tmp) / NAME
                    stage_plugin_bundle(staged)
                    shutil.rmtree(staged / 'hooks', ignore_errors=True)
                    journal.run(['agy', 'plugin', 'install', str(staged)], undo=['agy', 'plugin', 'uninstall', NAME])
            for legacy_name in LEGACY_AGY_PLUGINS:
                if (home / 'plugins' / legacy_name).is_dir():
                    journal.run(['agy', 'plugin', 'uninstall', legacy_name])
            dedup_antigravity_hooks(journal, home / 'hooks.json')
        elif app == 'opencode':
            for name in skills:
                journal.replace(home / 'skills' / name, link=PLUGIN / 'skills' / name)
            for agent in sorted((PLUGIN / 'agents').glob('*.md')):
                journal.replace(home / 'agents' / agent.name, link=agent)
            oc_pkg = PLUGIN / 'opencode-plugin'
            if (oc_pkg / 'package.json').is_file():
                # Package form: server part (src/index.ts re-export) + GUI panel bundle.
                # Retire the legacy single-file plugin so the server part loads once.
                journal.retire(home / 'plugins' / 'fleet.ts')
                journal.replace(home / 'plugins' / 'fleet-opencode', link=oc_pkg)
                oc_configs = [home / n for n in ('opencode.json', 'opencode.jsonc') if (home / n).exists()]
                if oc_configs and not any('fleet-opencode' in p.read_text(encoding='utf-8') for p in oc_configs):
                    print(f'MANUAL: add the Fleet GUI package to plugins in {oc_configs[0]} (not edited, so comments and keys stay intact):')
                    print(json.dumps({'plugins': [str(home / 'plugins' / 'fleet-opencode')]}, indent=2))
            else:
                oc_hook = PLUGIN / 'hooks' / 'opencode-fleet.ts'
                if oc_hook.is_file():
                    journal.replace(home / 'plugins' / 'fleet.ts', link=oc_hook)
            journal.replace(home / 'commands' / f'{NAME}.md', text=COMMAND)
            if retire:
                journal.retire(home / 'commands' / 'pharos.md')
            snippet = {'mcp': {'servers': {NAME: {
                'type': 'local', 'command': ['python3', str(PLUGIN / 'harness.py'), 'mcp']}}}}
            existing = [home / n for n in ('opencode.json', 'opencode.jsonc') if (home / n).exists()]
            if not existing:
                journal.replace(home / 'opencode.json', text=json.dumps(snippet, indent=2) + '\n')
            elif not any(str(PLUGIN / 'harness.py') in path.read_text(encoding='utf-8') for path in existing):
                print(f'MANUAL: add this to {existing[0]} (not edited, so comments and keys stay intact):')
                print(json.dumps(snippet, indent=2))
        elif app == 'freebuff':
            install_freebuff.merge_mcp(journal, install_freebuff.mcp_path(where['home']), PLUGIN)
        if not retire or app == 'freebuff':
            continue
        shared_old = [name for name in REPLACED_SKILLS
                      if name not in skills and (where['shared_skills'] / name / 'SKILL.md').exists()]
        if app == 'codex':
            for name in shared_old:
                skill = where['shared_skills'] / name / 'SKILL.md'
                cfg = home / 'config.toml'
                if not mentions(cfg, str(skill)):
                    journal.append(cfg, f'\n[[skills.config]]\npath = {json.dumps(str(skill))}\nenabled = false\n')
            continue
        for name in REPLACED_SKILLS:
            if app == 'opencode' and name in skills:
                continue
            journal.retire(home / 'skills' / name)
        if app == 'claude':
            for name in REPLACED_AGENTS:
                journal.retire(home / 'agents' / name)
        if app == 'opencode':
            configs = ''.join((home / n).read_text(encoding='utf-8') for n in ('opencode.json', 'opencode.jsonc') if (home / n).exists())
            rules = [f'{{ "action": "skill", "resource": "{name}", "effect": "deny" }},'
                     for name in shared_old if name not in skills]
            rules = [rule for rule in rules if rule.rstrip(',') not in configs]
            if rules:
                print('MANUAL: OpenCode also reads the shared skill folder. Add under "permissions", after the allow rules:')
                print('\n'.join(rules))
        if app == 'antigravity':
            exclude_shared_skills(journal, home / 'skills.json', shared_old)
            for name in REPLACED_AGY_PLUGINS:
                if (home / 'plugins' / name).is_dir():
                    journal.run(['agy', 'plugin', 'disable', name], undo=['agy', 'plugin', 'enable', name])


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
    """Claude Desktop Chat and Cowork get the memory and library tools only; keep every other server as it is."""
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


def restore(directory, dry_run):
    manifest = directory / 'manifest.json'
    entries = json.loads(manifest.read_text(encoding='utf-8'))
    failures = []
    for index, entry in reversed(list(enumerate(entries))):
        op = entry['op']
        if op == 'run':
            print(('would ' if dry_run else '') + 'run ' + ' '.join(entry['undo']))
            if not dry_run:
                done = subprocess.run(entry['undo'], capture_output=True, text=True, timeout=180)
                if done.returncode != 0:
                    failures.append(' '.join(entry['undo']))
            continue
        path = Path(entry['path'])
        print(('would ' if dry_run else '') + f'restore {path}')
        if dry_run:
            continue
        if op == 'append':
            if path.exists():
                path.write_text(path.read_text(encoding='utf-8').replace(entry['block'], '', 1), encoding='utf-8')
        elif op == 'move':
            if exists(path):
                failures.append(f'{path} exists again; the old copy stays at {entry["saved"]}')
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(entry['saved'], str(path))
        elif op == 'replace':
            if exists(path):
                if not path.is_symlink():
                    copy_aside(path, directory / 'before-restore' / f'{index:03d}-{path.name}')
                remove(path)
            if entry['saved']:
                copy_aside(Path(entry['saved']), path)
    if not dry_run:
        manifest.rename(directory / 'manifest.restored.json')
    for failure in failures:
        print('FAILED ' + failure, file=sys.stderr)
    return 1 if failures else 0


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
