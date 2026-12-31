"""Google's `colab` command, wrapped: every call is closed off from the keyboard, read back, and cleaned of tokens."""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

INSTALL = "uv tool install 'google-colab-cli==0.8.1'"
SIGN_IN = "Google Colab needs the owner's sign-in once. Ask them to run: fleet make signin"
BY_NAME = Path(__file__).with_name('ask_google.py')  # the same command, with requests that can be looked up afterwards
SECRET = re.compile(r'(colab-runtime-proxy-token=|token["\']?\s*[:=]\s*["\']?|ya29\.)[^&\s"\']+', re.I)
SESSION = re.compile(r'^\[(?P<name>[^\]]+)\]\s+(?P<endpoint>\S+)\s+\|\s+Hardware:\s+(?P<gpu>\S+)', re.M)


class ColabError(Exception):
    """A `colab` call failed. `kind` is signin, missing, refused (this account cannot have it), busy (none free), full (no more at a time),
    unsure (no clear answer, so a machine may still come) or error."""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def online():
    """Without a network Google's command cannot renew its hourly pass, and then asks for a sign-in that is not needed."""
    try:
        socket.create_connection(('accounts.google.com', 443), 5).close()
        return True
    except OSError:
        return False


def clean(text):
    return SECRET.sub(lambda m: m.group(1) + '[hidden]', text or '').strip()


def python_of(command):
    """The Python that Google's command was installed with, from the start of its script."""
    with open(command, 'rb') as handle:
        found = re.search(rb"^#!(\S*python[\w.]*)|exec' '([^']*python[\w.]*)'", handle.read(1000), re.M)
    if not found:
        raise ColabError('missing', f'{command} is not the colab command Fleet knows. Run: {INSTALL}')
    return (found[1] or found[2]).decode()


class Colab:
    pause = 4  # seconds, times the attempt, before asking again

    def __init__(self, base):
        # Our own session file: `colab` commands the owner runs by hand never see or touch these machines, nor we theirs.
        self.config = Path(base) / 'colab-sessions.json'
        self.stand_in = os.environ.get('FLEET_COLAB')  # the tests' own command, which knows `granted` itself
        self.binary = self.stand_in or shutil.which('colab')

    def argv(self, *args):
        if not self.binary:
            raise ColabError('missing', f"Google's colab command is not installed. Run: {INSTALL}")
        command = [python_of(self.binary), '-I', str(BY_NAME)] if args[0] in ('new', 'granted') and not self.stand_in else [self.binary]
        return [*command, '--config', str(self.config), *map(str, args)]

    @staticmethod
    def env():
        # Ask Google once per card and move on; the fallback order does the retrying.
        return {**os.environ, 'COLAB_CLI_ASSIGN_RETRIES': '0', 'PYTHONUNBUFFERED': '1', 'NO_COLOR': '1'}

    def call(self, *args, timeout=120):
        try:
            done = subprocess.run(self.argv(*args), capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout,
                                  env=self.env())
        except subprocess.TimeoutExpired:
            raise ColabError('error', f'colab {args[0]} gave no answer in {timeout} seconds') from None
        said = done.stdout + '\n' + done.stderr
        if 'To authorize colab-cli' in said or 'authorization code' in said:
            if not self.stand_in and not online():
                raise ColabError('error', 'Google cannot be reached')
            raise ColabError('signin', SIGN_IN)
        if done.returncode:
            raise ColabError(self.reason(said), clean(said)[-600:] or f'colab {args[0]} failed')
        return done.stdout

    @staticmethod
    def reason(said):
        if 'Backend rejected accelerator' in said:
            return 'refused'
        if 'Allocation refused' in said:
            return 'full'
        if re.search(r'HTTP 503|Service Unavailable', said):
            return 'busy'
        return 'error'

    # -- account ------------------------------------------------------------
    def usage(self):
        said = self.call('usage')
        found = {key: re.search(pattern, said) for key, pattern in
                 (('balance', r'balance:\s*([\d.,]+)'), ('rate', r'rate:\s*([\d.,]+)'), ('machines', r'assignments:\s*(\d+)'))}
        if not all(found.values()):
            raise ColabError('error', 'colab usage answered in a form this version does not know')
        return {key: float(match.group(1).replace(',', '')) for key, match in found.items()}

    def sessions(self):
        return [m.groupdict() for m in SESSION.finditer(self.call('sessions'))]

    # -- machines -------------------------------------------------------------
    @staticmethod
    def wish(name, gpu, high_mem):
        return ('-s', name, *(('--gpu', gpu) if gpu else ()), *(('--high-mem',) if high_mem else ()))

    def new(self, name, gpu, high_mem=False):
        """Ask for a machine and return its address, or None when it is ours but the address could not be read yet.

        An `unsure` error means Google gave no clear answer: the machine may still come, and `granted` will know."""
        unclear = None
        try:
            self.call('new', *self.wish(name, gpu, high_mem), timeout=300)
        except ColabError as exc:
            if exc.kind != 'error':
                raise
            unclear = exc
        try:
            address = self.granted(name, gpu, high_mem)
        except ColabError:
            address = ''
        if unclear and not address:
            raise ColabError('unsure', str(unclear))
        return address or None

    def granted(self, name, gpu=None, high_mem=False):
        """The address of the machine Google gave for this name, or an empty text. A lost record of it is written again."""
        found = re.search(r'^granted: (\S+)', self.call('granted', *self.wish(name, gpu, high_mem)), re.M)
        if not found:
            raise ColabError('error', 'Google gave no clear answer about a machine')
        return '' if found[1] == 'none' else found[1]

    def stop(self, name, endpoint=None):
        """Shut a machine down and check with Google that it is gone. True only when Google says so."""
        for attempt in range(4):
            time.sleep(self.pause * attempt)
            for known_as in filter(None, (name, endpoint)):  # by its address too, in case the record of the name is lost
                with contextlib.suppress(ColabError):
                    self.call('stop', '-s', known_as)
                    break
            try:
                if not any(s['name'] == name or s['endpoint'] == endpoint for s in self.sessions()):
                    return True
            except ColabError as exc:
                if exc.kind == 'missing':
                    return False
        return False

    def upload(self, name, local, remote):
        self.retry('upload', '-s', name, local, remote)

    def download(self, name, remote, local):
        self.retry('download', '-s', name, remote, local)
        if not Path(local).is_file():
            raise ColabError('error', f'{remote} did not arrive')

    def retry(self, *args):
        for attempt in range(4):
            try:
                return self.call(*args, timeout=900)
            except ColabError as exc:  # a short network failure can even look like a missing sign-in, so that is asked again too
                if exc.kind == 'missing' or attempt == 3:
                    raise
                time.sleep(self.pause * (attempt + 1) / 2)

    def stream(self, name, script):
        """Run a script on the machine and return the live process; its cell stays busy, which keeps the machine alive."""
        return subprocess.Popen(self.argv('exec', '-s', name, '--timeout', '0', '-f', script), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1, env=self.env())
