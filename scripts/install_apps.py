"""Per-app linking for Claude, Codex and Antigravity, the shared skill folder, and retiring what Fleet replaces."""
import json
from pathlib import Path
import shutil
import sys
import tempfile

from install_bundle import stage_codex_marketplace, stage_plugin_bundle
from install_names import (LEGACY_AGY_PLUGINS, LEGACY_IDS, MARKET, MARKET_ROOT, NAME, PLUGIN, PLUGIN_ID,
                           REPLACED_AGENTS, REPLACED_AGY_PLUGINS, REPLACED_SKILLS)


def mentions(path, text):
    try:
        return text in path.read_text(encoding='utf-8')
    except OSError:
        return False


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


def link_claude(journal, where):
    home = where['claude']
    journal.run(['claude', 'plugin', 'marketplace', 'add', str(MARKET_ROOT)],
                undo=['claude', 'plugin', 'marketplace', 'remove', MARKET])
    journal.run(['claude', 'plugin', 'marketplace', 'update', MARKET])
    journal.run(['claude', 'plugin', 'install', PLUGIN_ID], undo=['claude', 'plugin', 'uninstall', PLUGIN_ID])
    journal.run(['claude', 'plugin', 'update', PLUGIN_ID])
    for legacy_id in LEGACY_IDS:
        if mentions(home / 'settings.json', legacy_id):
            journal.run(['claude', 'plugin', 'uninstall', legacy_id], undo=['claude', 'plugin', 'install', legacy_id])
    dedup_claude_decisions_hook(journal, home / 'settings.json')


def link_codex(journal, where):
    home = where['codex']
    codex_market = where['codex_market']
    journal.stage_dir(codex_market, stage_codex_marketplace)
    journal.run(['codex', 'plugin', 'marketplace', 'add', str(codex_market)],
                undo=['codex', 'plugin', 'marketplace', 'remove', MARKET])
    journal.run(['codex', 'plugin', 'add', PLUGIN_ID], undo=['codex', 'plugin', 'remove', PLUGIN_ID])
    for legacy_id in LEGACY_IDS:
        if mentions(home / 'config.toml', f'[plugins."{legacy_id}"]'):
            journal.run(['codex', 'plugin', 'remove', legacy_id], undo=['codex', 'plugin', 'add', legacy_id])


def link_antigravity(journal, where):
    home = where['antigravity']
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


def retire_replaced(journal, where, app, skills):
    """--retire: move aside, or switch off, the older skills and roles this replaces."""
    home = where[app]
    shared_old = [name for name in REPLACED_SKILLS
                  if name not in skills and (where['shared_skills'] / name / 'SKILL.md').exists()]
    if app == 'codex':
        for name in shared_old:
            skill = where['shared_skills'] / name / 'SKILL.md'
            cfg = home / 'config.toml'
            if not mentions(cfg, str(skill)):
                journal.append(cfg, f'\n[[skills.config]]\npath = {json.dumps(str(skill))}\nenabled = false\n')
        return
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
