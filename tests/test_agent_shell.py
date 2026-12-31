"""The agent shell: a command does in its memory box what it does in plain bash."""
import os, shutil, socket, subprocess, sys, unittest
from pathlib import Path
from base import Home, ROOT

SHELL = ROOT / 'agent-shell/bash'
SYSTEMD = bool(shutil.which('systemd-run')) and Path('/run/systemd/system').is_dir()
USER_SESSION = SYSTEMD and Path(os.environ.get('XDG_RUNTIME_DIR') or '/nowhere', 'systemd/private').exists()

# What agents write every day.
COMMANDS = (
    'A=set; echo "$A ${A} ${A:-x} ${#A} ${NOPE:-none}"',
    'false | true; echo "${PIPESTATUS[0]}${PIPESTATUS[1]}"',
    'STEPS=(one two); echo "${STEPS[@]}"; for f in a.png b.jpg; do echo "${f%.*}"; done',
    '[[ $$ =~ ^[0-9]+$ ]] && echo a process number',
    'echo "$HOME ${HOME}"; HOME=/x; echo "${HOME}"',
    "echo 'single ${X} $$' \"100% \\$5\"; printf '%s\\n' 'two\nlines'",
    "cat <<'EOF'\n${KEEP} $KEEP $$\nEOF",
    'cat; exit 7',
    'echo wrong >&2; kill -TERM $$; sleep 1',
)


@unittest.skipUnless(SYSTEMD, 'needs systemd')
class Handover(Home):
    def setUp(self):
        super().setUp(); self.bin = self.home / 'bin'; self.bin.mkdir(); os.environ.update(PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}", XDG_RUNTIME_DIR=str(self.home))

    def fake(self, body): f = self.bin / 'systemd-run'; f.write_text(f'#!/bin/sh\n{body}\n'); f.chmod(0o755)

    def test_the_command_arrives_as_it_was_written(self):
        command = 'A=1; echo "${A} $$"'; self.fake('printf "%s\\n" "$@"'); (self.home / 'systemd').mkdir()
        with socket.socket(socket.AF_UNIX) as session:
            session.bind(str(self.home / 'systemd/private'))  # what the shell takes for a user session
            sent = subprocess.run([SHELL, '-c', command], capture_output=True, text=True, timeout=30, env={**os.environ, 'FLEET_BOX': '', 'FLEET_BOX_OFF': '0'}).stdout.splitlines()
        self.assertIn('--expand-environment=no', sent[:sent.index('--')]); self.assertEqual(sent[sent.index('--') + 1:], ['/usr/bin/bash', '-c', command])

    def test_an_older_systemd_gets_no_option_it_does_not_know(self):
        import contextlib, io
        self.fake('echo "     --scope    Run this as a scope"'); (self.bin / 'systemctl').write_text('#!/bin/sh\n'); (self.bin / 'systemctl').chmod(0o755); os.environ['XDG_CONFIG_HOME'] = str(self.home / 'config')
        with contextlib.redirect_stdout(io.StringIO()): shell = self.use('install.shell').install(self.use('install.journal').Journal(self.home / 'backup', False))
        text = Path(shell).read_text(); self.assertIn('--slice=agents.slice', text); self.assertNotIn('--expand-environment=no', text); self.assertTrue(os.access(shell, os.X_OK))


class Search(Home):
    def test_the_fleet_command_is_found_from_an_app_that_lacks_its_folder(self):
        def path(given): return subprocess.run([SHELL, '-c', 'echo "$PATH"'], capture_output=True, text=True, timeout=30, env={'HOME': str(self.home), 'PATH': given, 'FLEET_BOX_OFF': '1'}).stdout.strip()
        ours = f'{self.home}/.local/bin'
        self.assertEqual(path('/usr/bin:/bin'), f'/usr/bin:/bin:{ours}'); self.assertEqual(path(f'{ours}:/usr/bin'), f'{ours}:/usr/bin')


@unittest.skipUnless(USER_SESSION, 'needs a systemd user session')
class Boxed(unittest.TestCase):
    def test_the_box_changes_nothing_about_what_a_command_does(self):
        env = {**os.environ, 'FLEET_BOX': '', 'FLEET_BOX_OFF': '0'}
        def run(shell, command): done = subprocess.run([shell, '-c', command], input='one\ntwo\n', capture_output=True, text=True, env=env, timeout=30); return done.stdout, done.stderr, done.returncode
        self.assertIn('agents.slice', run(SHELL, 'cat /proc/self/cgroup')[0])
        for command in COMMANDS:
            with self.subTest(command): self.assertEqual(run(SHELL, command), run('/usr/bin/bash', command))


if __name__ == '__main__': unittest.main()