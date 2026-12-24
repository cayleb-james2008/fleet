#!/usr/bin/env python3
"""A stand-in for Google's `colab` command, true to google-colab-cli 0.8.1 where it matters for money and lost work.

The machines are Google's (google_side.py). This command only keeps a record of their names in the --config file, written once it has heard
that a machine came. A machine without a record here is listed as [?], just like a notebook the owner opened in a browser. FAKE_COLAB holds:

  plan.json   {"G4": "ok"|"busy"|"refused", "limit": 1, "signed_in": false, "code": "the right one", "grant_s": 0, "answer_s": 0, "client_timeout": 0,
               "stop": "ok"|"fail"|"lie", "stop_s": 0, "upload_s": 0, "upload_max": 0, "fail_next": {"sessions": 1}, "damage_next": "upload"|"download", "cut": true}
  offline     while this file exists there is no network
"""
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from google_side import HOME, RATES, alive, at_google, end, locked, log, machines, plan, start_cell  # noqa: E402

KEY = 'SECRET123'


def say(text, err=False):
    print(text, file=sys.stderr if err else sys.stdout, flush=True)


def network(what):
    if (HOME / 'offline').exists():
        raise ConnectionError(what)


def main():
    args = sys.argv[1:]
    config, args = Path(args[1]), args[2:]
    log('calls.log', args)
    p, command = plan(), args[0]
    if p.get('fail_next', {}).get(command):
        plan(fail_next={**p['fail_next'], command: p['fail_next'][command] - 1})
        say('requests.exceptions.ConnectionError: Connection aborted.', err=True)
        return 1
    if not p.get('signed_in', True) and not sign_in(p):
        return 1
    name = args[args.index('-s') + 1] if '-s' in args else None
    try:
        return COMMANDS[command](args, name, config, p) or 0
    except ConnectionError as exc:
        say(f"[colab] {command} failed: HTTPSConnectionPool(host='8080-x.prod.colab.dev', port=443): Max retries exceeded with url: "
            f'/api/contents/x?authuser=0&colab-runtime-proxy-token={KEY} (Caused by {exc})', err=True)
        return 1


def sign_in(p):
    say('To authorize colab-cli, visit this URL in any browser:\n\n  https://accounts.google.com/o/oauth2/auth?x=1\n', err=True)
    if sys.stdin.readline().strip() != p.get('code', 'none given'):
        say('InvalidGrantError: (invalid_grant) Bad Request', err=True)
        return False
    plan(signed_in=True)
    return True


def usage(args, name, config, p):
    network('usage')
    live = machines()
    say(f'Current balance: 1,234.50 compute units\nUsage rate: {sum(RATES[m["gpu"]] for m in live.values()):.2f}/hr\nActive assignments: {len(live)}')


def sessions(args, name, config, p):
    network('sessions')
    live = machines()
    records = locked(config, lambda doc: [doc.pop(k) for k in [k for k, r in doc.items() if r['endpoint'] not in live]])
    names = {r['endpoint']: k for k, r in records.items()}
    for endpoint, m in live.items():
        say(f'[{names.get(endpoint, "?")}] {endpoint} | Hardware: {m["gpu"]} | Shape: Standard | Variant: GPU')


def new(args, name, config, p):
    gpu = args[args.index('--gpu') + 1] if '--gpu' in args else 'CPU'
    network('new')
    answer = p.get(gpu, 'busy')
    if len(machines()) >= p.get('limit', 99):
        log('refused.log', name)
        say('[colab] Allocation refused (precondition failed). This can mean too many active sessions.', err=True)
        return 1
    if answer != 'ok':
        say(f'[colab] Backend returned HTTP 503 while allocating {gpu}.' if answer == 'busy' else f"[colab] Backend rejected accelerator '{gpu}'.", err=True)
        return 1
    at_google('grant', gpu, name)
    asked, came = time.time(), 0
    while not came or time.time() < came + p.get('answer_s', 0):
        network('the connection broke while waiting for the answer')
        if p.get('client_timeout') and time.time() - asked > p['client_timeout']:
            say(f'[colab] Allocation request for {gpu} timed out. Run `colab sessions` to check if an assignment succeeded on the server', err=True)
            return 1
        came = came or (time.time() if given(name) else 0)
        time.sleep(0.01)
    record(config, name, given(name))
    say('[colab] Session READY.')


def given(name):
    """The machine Google keeps for the request with this name's id."""
    return next((endpoint for endpoint, m in machines().items() if m['id'] == name), None)


def record(config, name, endpoint):
    locked(config, lambda doc: doc.update({name: {'endpoint': endpoint}}))


def granted(args, name, config, p):
    network('granted')
    endpoint = given(name)
    if endpoint:
        record(config, name, endpoint)
    say(f'granted: {endpoint or "none"}')


def known(config, name):
    found = locked(config).get(name)
    if not found:
        say(f"[colab] Session '{name}' not found.")
    return found and found['endpoint']


def execute(args, name, config, p):
    endpoint = known(config, name)
    if not endpoint:
        return 1
    network('exec')
    if endpoint not in machines():
        say(f"[colab] Session '{name}' appears to be lost (404/401). Cleaning up.")
        locked(config, lambda doc: doc.pop(name, None))
        return 1
    out, cell = start_cell(endpoint, Path(args[args.index('-f') + 1]).read_text())
    with open(out) as said:
        while True:
            if (HOME / 'offline').exists() and not plan().get('cut', True):  # the line itself survives the outage and is only silent
                time.sleep(0.02)
                continue
            if (HOME / 'offline').exists() or endpoint not in machines():
                say(f'WebSocketConnectionClosedException: wss://8080-x.prod.colab.dev/api?colab-runtime-proxy-token={KEY}\nRuntimeError: Connection was lost.', err=True)
                return 1
            line = said.readline()
            if line:
                say(line.rstrip('\n'))
            elif not alive(cell):
                return 0
            else:
                time.sleep(0.02)


def move(args, name, config, p):
    endpoint, (source, target) = known(config, name), args[-2:]
    if not endpoint:
        return 1
    network(args[0])
    if endpoint not in machines():
        raise ConnectionError('404')
    room = HOME / 'vm' / endpoint
    if args[0] == 'upload' and 0 < p.get('upload_max', 0) < Path(source).stat().st_size:
        say("[colab] Upload failed: ('Connection aborted.', TimeoutError('The write operation timed out'))")
        return 1
    time.sleep(p.get(f'{args[0]}_s', 0))
    try:
        arrived = shutil.copyfile(*((source, room / target) if args[0] == 'upload' else (room / source, target)))
    except OSError as exc:
        say(f'[colab] {args[0]} failed: https://x.colab.dev/?colab-runtime-proxy-token={KEY} {exc}')
        return 1
    if p.get('damage_next') == args[0] and not str(source).endswith(('.json', '.jsonl')):  # half of it is missing, and nobody says so
        plan(damage_next='')
        os.truncate(arrived, os.path.getsize(arrived) // 2)


def stop(args, name, config, p):
    network('stop')
    if p.get('stop') == 'fail':
        raise ConnectionError('unassign')
    time.sleep(p.get('stop_s', 0))
    endpoint = locked(config).get(name, {}).get('endpoint') or name
    if endpoint not in machines():
        say(f"[colab] Session '{name}' not found.", err=True)
        return 1
    if p.get('stop') != 'lie':
        end(endpoint, 'colab stop')
    locked(config, lambda doc: doc.pop(name, None))


COMMANDS = {'usage': usage, 'sessions': sessions, 'new': new, 'granted': granted, 'exec': execute, 'upload': move, 'download': move, 'stop': stop,
            'drivemount': lambda *_: 0}

if __name__ == '__main__':
    sys.exit(main())
