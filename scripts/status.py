#!/usr/bin/env python3
"""Show whether Fleet is live in each app on this machine. Read-only; exits 1 if anything is missing."""
import argparse
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hindsight_setup  # noqa: E402
import install  # noqa: E402
from status_checks import (  # noqa: E402
    HERE,
    check_freebuff,
    check_hooks,
    check_opencode,
    check_shared_skills,
    check_stolos,
    installed_checkout,
    live_preview_state,
    memory_up,
    read,
    stolos_health,
    version,
)
import swarm_upstream  # noqa: E402

PLUGIN = install.PLUGIN
BINARY = {
    'claude': 'claude',
    'codex': 'codex',
    'antigravity': 'agy',
    'opencode': 'opencode',
    'freebuff': 'freebuff-desktop',
    'stolos': 'fleet-ide',
}
LABELS = {
    'claude': 'Claude Code',
    'codex': 'Codex',
    'antigravity': 'Antigravity',
    'opencode': 'OpenCode',
    'freebuff': 'Freebuff Desktop',
    'stolos': 'Stolos',
}


def checks():
    """Yield (name, ok, detail); ok None means the app is not installed here."""
    home = Path.home()
    where = install.locations(home)
    want = version(PLUGIN / 'plugin.json')
    src = PLUGIN
    if not (PLUGIN / '.git').exists():
        checkout = installed_checkout()
        if checkout is not None and version(checkout / 'plugin.json') == want:
            src = checkout
    core = read(PLUGIN / 'CORE.md').rstrip('\n')
    skills = sorted(p.name for p in (PLUGIN / 'skills').iterdir() if (p / 'SKILL.md').is_file())
    present = {app: bool(shutil.which(BINARY[app]) or where[app].is_dir()) for app in install.APPS}

    stale = [app for app in install.APPS if present[app]
             and core not in read(install.rules_target(home, where, app))]
    yield 'rules', not stale and core in read(where['shared']), \
        'the core rules are in every app\'s instruction file' if not stale else 'not in: ' + ', '.join(stale)

    if not present['claude']:
        yield 'claude', None, 'not installed'
    else:
        enabled = json.loads(read(where['claude'] / 'settings.json') or '{}').get('enabledPlugins', {})
        yield 'claude', bool(enabled.get(install.PLUGIN_ID)), f'plugin enabled, reads {want} from the source' \
            if enabled.get(install.PLUGIN_ID) else f'{install.PLUGIN_ID} is not enabled'
    if not present['codex']:
        yield 'codex', None, 'not installed'
    else:
        found = (where['codex'] / 'plugins' / 'cache' / install.MARKET / install.NAME / (want or '-')).is_dir()
        yield 'codex', found, f'copy {want}' if found else f'no copy of {want}'
    if not present['antigravity']:
        yield 'antigravity', None, 'not installed'
    else:
        have = version(where['antigravity'] / 'plugins' / install.NAME / 'plugin.json')
        yield 'antigravity', have == want, f'copy {have}' if have == want else f'copy is {have}, source is {want}'
    if not present['opencode']:
        yield 'opencode', None, 'not installed'
    else:
        yield 'opencode', *check_opencode(where, src, skills)
    if not present['freebuff']:
        yield 'freebuff', None, 'not installed'
    else:
        yield 'freebuff', *check_freebuff(home, where, src, skills)
    if not present['stolos']:
        yield 'stolos', None, 'not installed'
    else:
        yield 'stolos', *check_stolos(home, where, src, skills)

    yield 'skills', *check_shared_skills(where, present, skills)
    vault = install.vault_root() if hasattr(install, 'vault_root') else None
    if vault is not None:
        yield 'vault', (vault / 'Home.md').is_file(), f'memory at {vault}' if (vault / 'Home.md').is_file() else \
            f'no vault at {vault} (sessions fall back to the old decisions file)'
    desktop = install.desktop_config(home)
    if not desktop.parent.is_dir():
        yield 'desktop', None, 'not installed'
    else:
        entry = (json.loads(read(desktop) or '{}').get('mcpServers') or {}).get(install.NAME)
        yield 'desktop', bool(entry), 'memory tools set (restart the app after updates)' if entry else 'tools not set'

    yield 'hooks', *check_hooks(where, src, present)

    config = hindsight_setup.load_config(hindsight_setup.paths())
    up = memory_up(config['url'])
    llm = (config.get('llm') or {}).get('model')
    yield 'memory', up, HERE if up is None else f'{config["url"]}, bank {config["bank"]}, ' + (f'reflect on {llm}' if llm else 'recall and retain only') \
        if up else f'not answering at {config["url"]}'

    preview_ok, preview_detail = live_preview_state()
    yield 'live_preview', preview_ok, preview_detail

    upstream = swarm_upstream.check(swarm_upstream.default_swarm_dir(), swarm_upstream.DEFAULT_BASELINE)
    up_ok = None if upstream['status'] == 'unavailable' else upstream['status'] == 'synced'
    yield 'swarm_upstream', up_ok, upstream['summary']

    yield 'command', bool(shutil.which('fleet')), '`fleet status` and `fleet setup` are on PATH' if shutil.which('fleet') \
        else 'the `fleet` command is not on PATH'


def build_json_report():
    rows = []
    missing = 0
    for name, ok, detail in checks():
        if ok is False:
            missing += 1
        rows.append({'name': name, 'ok': ok, 'status': 'skip' if ok is None else ('ok' if ok else 'missing'), 'detail': detail})
    by_name = {r['name']: r for r in rows}
    harnesses = []
    for app_id in ('antigravity', 'claude', 'codex', 'opencode', 'freebuff', 'stolos'):
        row = by_name.get(app_id, {'ok': None, 'detail': 'not installed'})
        rules_ok = bool(by_name.get('rules', {}).get('ok'))
        synced = bool(row['ok'] is True and rules_ok)
        harnesses.append({
            'id': app_id,
            'label': LABELS[app_id],
            'installed': row['ok'] is not None,
            'synced': synced,
            'detail': row['detail'],
        })
    return {
        'ok': missing == 0,
        'version': version(PLUGIN / 'plugin.json'),
        'checks': rows,
        'harnesses': harnesses,
        'memory': by_name.get('memory'),
        'hooks': by_name.get('hooks'),
        'swarmUpstream': by_name.get('swarm_upstream'),
    }


# Checks that `fleet setup` cannot fix get their own advice.
ADVICE = {
    'swarm_upstream': 'Antigravity updated its built-in Swarm board: `fleet swarm-diff` lists what changed; once read, '
                      '`fleet swarm-diff --update-baseline` records it.',
}


def advice(failed, elsewhere=None):
    lines = [ADVICE[name].format(plugin=PLUGIN) for name in failed if name in ADVICE]
    if any(name not in ADVICE for name in failed):
        if elsewhere is not None and elsewhere != PLUGIN:
            lines += [f'This checkout is not installed: the live links point to {elsewhere}.',
                      'Run `fleet setup` only from the checkout you want installed.']
        else:
            lines.append('Run `fleet setup` to fix what is missing.')
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true', help='Emit machine-readable status JSON')
    args = parser.parse_args(argv)
    if args.json:
        report = build_json_report()
        print(json.dumps(report, indent=2))
        return 0 if report['ok'] else 1
    print(f'Fleet {version(PLUGIN / "plugin.json")}')
    failed = []
    for name, ok, detail in checks():
        mark = 'skip   ' if ok is None else 'ok     ' if ok else 'MISSING'
        if ok is False:
            failed.append(name)
        print(f'  {name:<15}{mark}  {detail}')
    if failed:
        lines = advice(failed, installed_checkout())
        print('\n' + lines[0])
        for line in lines[1:]:
            print(line)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
