"""Google's `colab` command, wrapped: every call is closed off from the keyboard, read back, and cleaned of tokens."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

INSTALL = "uv tool install 'google-colab-cli==0.8.1'"
SIGN_IN = "Google Colab needs the owner's sign-in once. Ask them to run: fleet make signin"
SECRET = re.compile(r'(colab-runtime-proxy-token=|token["\']?\s*[:=]\s*["\']?|ya29\.)[^&\s"\']+', re.I)
SESSION = re.compile(r'^\[(?P<name>[^\]]+)\]\s+(?P<endpoint>\S+)\s+\|\s+Hardware:\s+(?P<gpu>\S+)', re.M)


class ColabError(Exception):
    """A `colab` call failed. `kind` is signin, missing, refused (this account cannot have it), busy (none free), full (no more at a time) or error."""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def clean(text):
    return SECRET.sub(lambda m: m.group(1) + '[hidden]', text or '').strip()


class Colab:
    pause = 4  # seconds, times the attempt, before asking again

    def __init__(self, base):
        # Our own session file: `colab` commands the owner runs by hand never see or touch these machines, nor we theirs.
        self.config = Path(base) / 'colab-sessions.json'
        self.binary = os.environ.get('FLEET_COLAB') or shutil.which('colab')

    def argv(self, *args):
        if not self.binary:
            raise ColabError('missing', f"Google's colab command is not installed. Run: {INSTALL}")
        return [self.binary, '--config', str(self.config), *map(str, args)]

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
        if re.search(r'HTTP 50[234]|Service Unavailable|timed out', said):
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
    def new(self, name, gpu, high_mem=False):
        before = {s['endpoint'] for s in self.sessions()}
        try:
            self.call('new', '-s', name, *(('--gpu', gpu) if gpu else ()), *(('--high-mem',) if high_mem else ()), timeout=240)
        except ColabError as exc:
            # A request that timed out may still have been granted, and it would bill with nobody using it.
            if exc.kind in ('busy', 'error'):
                for seen in self.sessions():
                    if seen['endpoint'] not in before and seen['name'] in ('?', name) and seen['gpu'] == (gpu or 'CPU'):
                        self.stop(seen['endpoint'])
            raise
        mine = [s for s in self.sessions() if s['name'] == name]
        return mine[0]['endpoint'] if mine else name

    def stop(self, name, endpoint=None):
        """Shut a machine down and check with Google that it is gone. True only when it really is."""
        for attempt in range(4):
            try:
                self.call('stop', '-s', name)
            except ColabError as exc:
                if exc.kind in ('signin', 'missing'):
                    return False
            try:
                left = self.sessions()
                if not any(s['name'] == name or s['endpoint'] in (name, endpoint) for s in left):
                    return True
            except ColabError:
                pass
            time.sleep(self.pause * attempt)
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
            except ColabError as exc:
                if exc.kind in ('signin', 'missing') or attempt == 3:
                    raise
                time.sleep(self.pause * (attempt + 1) / 2)

    def stream(self, name, script, log):
        """Run a script on the machine and return the live process; its cell stays busy, which keeps the machine alive."""
        return subprocess.Popen(self.argv('exec', '-s', name, '--timeout', '0', '-f', script), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=log, text=True, bufsize=1, env=self.env())
