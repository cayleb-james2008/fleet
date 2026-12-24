#!/usr/bin/env python3
"""A stand-in for Google's `colab` command: each machine is a folder, and `exec` really runs the worker Fleet sends.

FAKE_COLAB holds plan.json ({"G4": "ok"|"busy"|"refused", "limit": 1, "signed_in": false, "code": "the right one"}), the machines, and a log of every call.
"""
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(os.environ['FAKE_COLAB'])
RATES = {'G4': 9.0, 'H100': 18.0, 'A100': 8.0, 'L4': 1.7, 'T4': 1.2, 'CPU': 0.0}
CARDS = {'G4': ('NVIDIA RTX PRO 6000 Blackwell', 97887), 'H100': ('NVIDIA H100 80GB HBM3', 81559), 'A100': ('NVIDIA A100-SXM4-40GB', 40960), 'L4': ('NVIDIA L4', 23034), 'T4': ('Tesla T4', 15360)}


def state(change=None):
    with open(HOME / 'state.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = HOME / 'state.json'
        doc = json.loads(path.read_text()) if path.exists() else {}
        if change:
            change(doc)
            path.write_text(json.dumps(doc))
        return doc


def main():
    args = sys.argv[1:]
    if args[:1] == ['--config']:
        args = args[2:]
    with open(HOME / 'calls.log', 'a') as log:
        log.write(json.dumps(args) + '\n')
    plan = json.loads((HOME / 'plan.json').read_text())
    if not plan.get('signed_in', True):
        print('To authorize colab-cli, visit this URL in any browser:\n\n  https://accounts.google.com/o/oauth2/auth?x=1\n', file=sys.stderr, flush=True)
        if sys.stdin.readline().strip() != plan.get('code', 'none given'):
            print('InvalidGrantError: (invalid_grant) Bad Request', file=sys.stderr)
            return 1
        (HOME / 'plan.json').write_text(json.dumps({**plan, 'signed_in': True}))
    name = args[args.index('-s') + 1] if '-s' in args else None
    room = HOME / 'vm' / str(name)
    if args[0] == 'usage':
        live = state()
        print(f'Current balance: 1,234.50 compute units\nUsage rate: {sum(RATES[m["gpu"]] for m in live.values()):.2f}/hr\nActive assignments: {len(live)}')
    elif args[0] == 'sessions':
        for key, m in state().items():
            print(f'[{key}] {m["endpoint"]} | Hardware: {m["gpu"]} | Shape: Standard | Variant: GPU')
    elif args[0] == 'new':
        gpu = args[args.index('--gpu') + 1] if '--gpu' in args else 'CPU'
        answer = plan.get(gpu, 'busy')
        if len(state()) >= plan.get('limit', 99):
            print('[colab] Allocation refused (precondition failed). This can mean too many active sessions.', file=sys.stderr)
            with open(HOME / 'refused.log', 'a') as log:
                log.write(f'Allocation refused {name}\n')
            return 1
        if answer == 'busy':
            print(f'[colab] Backend returned HTTP 503 while allocating {gpu}.', file=sys.stderr)
            return 1
        if answer == 'refused':
            print(f"[colab] Backend rejected accelerator '{gpu}'.", file=sys.stderr)
            return 1
        (room / 'content').mkdir(parents=True)
        state(lambda d: d.update({name: {'gpu': gpu, 'endpoint': f'gpu-{time.time_ns()}', 'pid': 0}}))
        print('[colab] Session READY.')
    elif args[0] == 'exec':
        gpu = state()[name]['gpu']
        tools = room / 'bin'
        tools.mkdir(exist_ok=True)
        smi = tools / 'nvidia-smi'
        smi.write_text(f'#!/bin/sh\necho "{CARDS[gpu][0]}, {CARDS[gpu][1]}"\n')
        smi.chmod(0o755)
        code = Path(args[args.index('-f') + 1]).read_text().replace('/content/fleet', f'{room}/content/fleet')
        env = {**os.environ, 'PATH': f'{tools}:{os.environ["PATH"]}'}
        # The cell belongs to the machine, not to this command: it goes on when the connection drops.
        cell = subprocess.Popen([sys.executable, '-u', '-c', code], stdout=open(room / 'cell.out', 'w'), stderr=subprocess.STDOUT, env=env, start_new_session=True)
        state(lambda d: d[name].update(pid=cell.pid))
        with open(room / 'cell.out') as out:
            while True:
                line = out.readline()
                if line:
                    print(line, end='', flush=True)
                elif cell.poll() is not None:
                    return 0
                else:
                    time.sleep(0.02)
    elif args[0] in ('upload', 'download'):
        if name not in state():
            print(f"[colab] Session '{name}' not found.")
            return 1
        source, target = args[-2:]
        try:
            shutil.copyfile(*((source, room / target) if args[0] == 'upload' else (room / source, target)))
        except OSError as exc:
            print(f'[colab] {args[0]} failed: https://x.colab.dev/?colab-runtime-proxy-token=SECRET123 {exc}')
            return 1
    elif args[0] == 'stop':
        found = [k for k, m in state().items() if name in (k, m['endpoint'])]
        if not found:
            print(f"[colab] Session '{name}' not found.", file=sys.stderr)
            return 1
        pid = state()[found[0]]['pid']
        if pid:
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        state(lambda d: d.pop(found[0]))
    return 0


sys.exit(main())
