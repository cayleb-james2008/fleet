#!/usr/bin/env python3
"""Set up the local Hindsight memory service so the plugin's memory tools work out of the box.

Creates a private Python 3.12 environment with a pinned hindsight-api, a loopback-only user
service (harness-hindsight), and ~/.config/unified-harness/hindsight.json, which the harness
reads when no HINDSIGHT_* variables are set. No account, key or LLM is needed: with no LLM,
retain stores text chunks and recall works; reflect needs an LLM (see "llm" below).
Safe to run again. --check only tests the service; --dry-run changes nothing.
To use an LLM for fact extraction and reflect run `hindsight_setup.py --llm opencode-go` (DeepSeek V4.1 Flash on
OpenCode Go) and `--set-key` (hidden prompt). Or add "llm": {"provider": ..., "model": ..., "base_url": ...}
to the config file and run this again. The key lives only in
~/.config/unified-harness/hindsight.secret.env (HINDSIGHT_API_LLM_API_KEY=...), mode 0600, never in the config.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request

VERSION = '1.3.1'
PRESETS = {'opencode-go': {'provider': 'openai', 'model': 'deepseek-v4.1-flash',
                           'base_url': 'https://opencode.ai/inference/go/openai/v1',
                           'headers': {'x-opencode-session': 'harness-hindsight'}}}
PORT = 18888
UNIT = 'harness-hindsight.service'
FIX = '''import pathlib
for lib in pathlib.Path.home().glob(".pg0/installation/*/lib"):
    for name in ("libreadline.so*", "libhistory.so*"):
        for found in lib.glob(name):
            aside = lib.parent / "lib-shadowed"
            aside.mkdir(exist_ok=True)
            found.rename(aside / found.name)
'''


def paths():
    home = Path.home()
    data = Path(os.environ.get('XDG_DATA_HOME') or home / '.local' / 'share') / 'unified-agent-harness' / 'hindsight'
    config = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config')
    return {'data': data, 'config': config / 'unified-harness' / 'hindsight.json',
            'secret': config / 'unified-harness' / 'hindsight.secret.env',
            'unit': config / 'systemd' / 'user' / UNIT}


def load_config(where):
    try:
        found = json.loads(where['config'].read_text(encoding='utf-8'))
    except (OSError, ValueError):
        found = {}
    found.setdefault('url', f'http://127.0.0.1:{PORT}')
    found.setdefault('bank', 'harness')
    return found


def healthy(url, wait=0):
    end = time.time() + wait
    while True:
        try:
            with urllib.request.urlopen(url.rstrip('/') + '/health', timeout=3) as reply:
                if json.load(reply).get('status') == 'healthy':
                    return True
        except (OSError, ValueError):
            pass
        if time.time() >= end:
            return False
        time.sleep(3)


def env_lines(config):
    port = config['url'].rsplit(':', 1)[-1].strip('/')
    llm = config.get('llm') or {'provider': 'none'}
    lines = ['HINDSIGHT_API_HOST=127.0.0.1', f'HINDSIGHT_API_PORT={port}', f'HINDSIGHT_API_LLM_PROVIDER={llm["provider"]}']
    for key, name in (('model', 'MODEL'), ('base_url', 'BASE_URL')):
        if llm.get(key):
            lines.append(f'HINDSIGHT_API_LLM_{name}={llm[key]}')
    if llm.get('headers'):
        lines.append('HINDSIGHT_API_LLM_DEFAULT_HEADERS=' + json.dumps(llm['headers']))
    return lines


def own_home():
    """False in a copied home, like a trial of Fleet in a throwaway folder: the user service there is still the real one."""
    try:
        import pwd
    except ImportError:  # Windows has no user service to reach
        return True
    return Path.home().resolve() == Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()


def setup(dry_run=False):
    where = paths()
    config = load_config(where)
    if healthy(config['url']) and where['unit'].is_file():
        print(f'Hindsight already running at {config["url"]}')
        return 0
    if dry_run:
        print(f'would install hindsight-api=={VERSION} into {where["data"]}, write {where["config"]} and {where["unit"]}, start {UNIT}')
        return 0
    if not own_home():
        print(f'{Path.home()} is a copied home: the memory service was left alone')
        return 0
    uv = shutil.which('uv')
    if not uv:
        print('uv is needed to install Hindsight (https://docs.astral.sh/uv/)', file=sys.stderr)
        return 1
    data = where['data']
    data.mkdir(parents=True, exist_ok=True, mode=0o700)
    python = data / 'venv' / 'bin' / 'python'
    if not python.exists():
        subprocess.run([uv, 'venv', '--python', '3.12', str(data / 'venv')], check=True, timeout=300)
    have = subprocess.run([str(python), '-c', 'import importlib.metadata as m; print(m.version("hindsight-api"))'],
                          capture_output=True, text=True).stdout.strip()
    if have != VERSION:
        subprocess.run([uv, 'pip', 'install', '--python', str(python), f'hindsight-api=={VERSION}'], check=True, timeout=900)
    (data / 'fix_pg0.py').write_text(FIX, encoding='utf-8')
    env = data / 'hindsight.env'
    env.write_text('\n'.join(env_lines(config)) + '\n', encoding='utf-8')
    env.chmod(0o600)
    where['config'].parent.mkdir(parents=True, exist_ok=True)
    if not where['config'].exists():
        where['config'].write_text(json.dumps({'url': config['url'], 'bank': config['bank']}, indent=2) + '\n', encoding='utf-8')
    secret = where['secret']
    unit = f'''[Unit]
Description=Hindsight memory service (unified agent harness), loopback only

[Service]
EnvironmentFile={env}
EnvironmentFile=-{secret}
ExecStartPre={python} {data / "fix_pg0.py"}
ExecStart={data / "venv" / "bin" / "hindsight-api"}
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
'''
    where['unit'].parent.mkdir(parents=True, exist_ok=True)
    where['unit'].write_text(unit, encoding='utf-8')
    subprocess.run(['systemctl', '--user', 'daemon-reload'], check=True)
    subprocess.run(['systemctl', '--user', 'enable', UNIT], check=True, capture_output=True)
    subprocess.run(['systemctl', '--user', 'restart', UNIT], check=True)
    if healthy(config['url'], wait=240):
        print(f'Hindsight ready at {config["url"]} (bank "{config["bank"]}")')
        return 0
    print(f'Hindsight did not become healthy; see: journalctl --user -u {UNIT}', file=sys.stderr)
    return 1


def ensure_background(retry_seconds=3600):
    """Called when a session starts the plugin: if no memory service answers and none is configured
    by hand, set one up in the background (once per hour at most). Never blocks, never raises."""
    try:
        if os.environ.get('HINDSIGHT_API_URL') or os.environ.get('HARNESS_NO_MEMORY_SETUP') or not own_home():
            return False
        where = paths()
        if healthy(load_config(where)['url']):
            return False
        mark = where['data'] / 'last-setup'
        if mark.exists() and time.time() - mark.stat().st_mtime < retry_seconds:
            return False
        where['data'].mkdir(parents=True, exist_ok=True, mode=0o700)
        mark.touch()
        with open(where['data'] / 'setup.log', 'ab') as log:
            subprocess.Popen([sys.executable, str(Path(__file__).resolve())], stdin=subprocess.DEVNULL,
                             stdout=log, stderr=log, start_new_session=True)
        return True
    except Exception:
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true', help='only test whether the service answers')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--llm', choices=sorted(PRESETS) + ['none'], help='use this LLM for fact extraction and reflect, then re-run setup')
    parser.add_argument('--model', help='model id to use with --llm (default: the preset\'s)')
    parser.add_argument('--set-key', action='store_true', help='ask for the LLM key (hidden) and store it in the 0600 secret file')
    args = parser.parse_args(argv)
    where = paths()
    if args.set_key:
        import getpass
        key = getpass.getpass('LLM API key (hidden): ').strip()
        if not key:
            return 1
        where['secret'].parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(where['secret'], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as handle:
            handle.write(f'HINDSIGHT_API_LLM_API_KEY={key}\n')
        print(f'Key saved to {where["secret"]}')
    if args.llm:
        if args.llm != 'none' and not where['secret'].is_file():
            print('Run with --set-key first: an LLM without a key would break saving memories', file=sys.stderr)
            return 1
        config = load_config(where)
        config['llm'] = dict(PRESETS.get(args.llm, {'provider': 'none'}))
        if args.model and args.llm != 'none':
            config['llm']['model'] = args.model
        if not args.dry_run:
            where['config'].parent.mkdir(parents=True, exist_ok=True)
            where['config'].write_text(json.dumps(config, indent=2) + '\n', encoding='utf-8')
            (where['data'] / 'hindsight.env').write_text('\n'.join(env_lines(config)) + '\n', encoding='utf-8')
            if own_home():
                subprocess.run(['systemctl', '--user', 'restart', UNIT], check=True)
            print(f'LLM set to {args.llm}' + (f'; restarted {UNIT}' if own_home() else ''))
        return 0
    if args.check:
        config = load_config(paths())
        ok = healthy(config['url'])
        print(f'Hindsight {"reachable" if ok else "NOT reachable"} at {config["url"]}')
        return 0 if ok else 1
    return setup(args.dry_run)


if __name__ == '__main__':
    sys.exit(main())
