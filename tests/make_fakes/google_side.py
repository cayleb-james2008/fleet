"""Google's half of the stand-in. It goes on whatever happens to the command that asked: a machine is still granted when the caller is killed,
and the program on a machine keeps running when the line to it is cut. Every machine's real life is written to ledger.jsonl.
"""
import fcntl
import http.server
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

HOME = Path(os.environ['FAKE_COLAB'])
RATES = {'G4': 9.0, 'H100': 18.0, 'A100': 8.0, 'L4': 1.7, 'T4': 1.2, 'CPU': 0.0}
CARDS = {'G4': ('NVIDIA RTX PRO 6000 Blackwell', 97887), 'H100': ('NVIDIA H100 80GB HBM3', 81559), 'A100': ('NVIDIA A100-SXM4-40GB', 40960), 'L4': ('NVIDIA L4', 23034), 'T4': ('Tesla T4', 15360)}


def locked(path, change=None):
    with open(f'{path}.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        doc = json.loads(path.read_text()) if path.exists() else {}
        if change:
            change(doc)
            new = Path(f'{path}.new')
            new.write_text(json.dumps(doc))
            new.replace(path)
        return doc


def log(name, row):
    with open(HOME / name, 'a') as out:
        out.write(json.dumps(row) + '\n')


def plan(**change):
    return locked(HOME / 'plan.json', (lambda doc: doc.update(change)) if change else None)


def machines(change=None):
    return locked(HOME / 'machines.json', change)


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def add(gpu, name, by='fleet', endpoint=None):
    endpoint = endpoint or f'gpu-{gpu.lower()}-{time.time_ns()}'
    machines(lambda doc: doc.update({endpoint: {'gpu': gpu, 'id': name, 'by': by, 'started': time.time(), 'pids': []}}))
    return endpoint


def end(endpoint, why):
    """The machine is taken away: its programs die and the meter stops."""
    gone = []
    machines(lambda doc: gone.append(doc.pop(endpoint, None)))
    if gone[0]:
        log('ledger.jsonl', {'endpoint': endpoint, 'gpu': gone[0]['gpu'], 'by': gone[0]['by'], 'why': why, 'seconds': round(time.time() - gone[0]['started'], 1)})
        for pid in gone[0]['pids']:
            try:
                os.killpg(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def at_google(*args, **more):
    """Run something on Google's side: a process of its own that no signal to the caller reaches."""
    more = {'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL, **more}
    return subprocess.Popen([sys.executable, __file__, *args], stdin=subprocess.DEVNULL, start_new_session=True, **more)


def start_cell(endpoint, code):
    """Run a script on the machine, with a graphics card that answers nvidia-smi and an address where the machine can give itself back."""
    room, tools = HOME / 'vm' / endpoint, HOME / 'vm' / endpoint / 'bin'
    for folder in (tools, room / 'content'):
        folder.mkdir(parents=True, exist_ok=True)
    name, memory = CARDS[machines()[endpoint]['gpu']]
    (tools / 'nvidia-smi').write_text(f'#!/bin/sh\necho "{name}, {memory}"\n')
    (tools / 'nvidia-smi').chmod(0o755)
    port = room / 'port'
    port.unlink(missing_ok=True)
    pids = [at_google('metadata', endpoint, str(port)).pid]
    while not (port.exists() and port.read_text()):
        time.sleep(0.01)
    out = room / f'cell-{time.time_ns()}.out'
    env = {**os.environ, 'PATH': f'{tools}:{os.environ["PATH"]}', 'TBE_RUNTIME_ADDR': f'127.0.0.1:{port.read_text()}'}
    script = room / 'cell.py'
    script.write_text(code.replace('/content/fleet', f'{room}/content/fleet'))
    with open(out, 'w') as sink:
        cell = subprocess.Popen([sys.executable, '-u', str(script)], stdin=subprocess.DEVNULL, stdout=sink, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    # The cell is a child of this command, which is what a zombie would look like once it ends; reaping it here keeps alive() honest.
    threading.Thread(target=cell.wait, daemon=True).start()
    machines(lambda doc: doc[endpoint]['pids'].extend([*pids, cell.pid]) if endpoint in doc else None)
    return out, cell.pid


def metadata(endpoint, port_file):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            log('unassign.log', self.path)
            if plan().get('unassign_fails'):
                plan(unassign_fails=plan()['unassign_fails'] - 1)
                self.send_response(503)
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            threading.Thread(target=lambda: (time.sleep(0.05), end(endpoint, 'gave itself back'), os._exit(0))).start()

        def log_message(self, *args):
            pass
    server = http.server.HTTPServer(('127.0.0.1', 0), Handler)
    Path(port_file).write_text(str(server.server_port))
    server.serve_forever()


if __name__ == '__main__':
    if sys.argv[1] == 'grant':
        time.sleep(plan().get('grant_s', 0))
        add(*sys.argv[2:4])
    else:
        metadata(*sys.argv[2:4])
