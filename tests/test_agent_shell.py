"""The agent shell setup: a real copy of the shell and its slice, written through the journal and put back by restore."""
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import agent_shell  # noqa: E402
import install_journal  # noqa: E402
import install_opencode  # noqa: E402

SYSTEMD = bool(shutil.which('systemd-run')) and Path('/run/systemd/system').is_dir()
USER_SESSION = SYSTEMD and Path(os.environ.get('XDG_RUNTIME_DIR') or '/nowhere', 'systemd/private').exists()

# What agents write every day. Each has to do in the box what it does in plain bash.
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


class AgentShellTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.home = self.base / 'home'
        self.home.mkdir()
        bin_dir = self.base / 'bin'
        bin_dir.mkdir()
        self.log = self.base / 'systemctl.log'
        self.bin = bin_dir
        self.fake('systemctl', f'echo "$@" >> "{self.log}"')
        # HOME is the throwaway folder and the fake systemctl comes first: nothing real is written or reloaded.
        env = mock.patch.dict(os.environ, {'HOME': str(self.home), 'XDG_RUNTIME_DIR': str(self.base),
                                           'PATH': f'{bin_dir}{os.pathsep}{os.environ["PATH"]}'})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('XDG_DATA_HOME', None)
        self.shell = self.home / '.local/share/unified-agent-harness/shell/bash'
        self.unit = self.home / '.config/systemd/user/agents.slice'
        self.config = self.home / '.config/opencode/opencode.jsonc'
        self.config.parent.mkdir(parents=True)
        self.config.write_text('{ // mine\n}\n')

    def fake(self, name, body):
        (self.bin / name).write_text(f'#!/bin/sh\n{body}\n')
        (self.bin / name).chmod(0o755)

    def install(self, backup='backup', configs=None):
        journal = install_journal.Journal(self.base / backup, False)
        out = io.StringIO()
        with redirect_stdout(out):
            agent_shell.install(journal, self.home, [self.config] if configs is None else configs)
        self.assertEqual(journal.failures, [])
        return journal, out.getvalue()

    def reloads(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    @unittest.skipUnless(SYSTEMD, 'needs systemd')
    def test_the_shell_is_an_executable_copy_and_the_slice_is_written(self):
        _, out = self.install()
        self.assertFalse(self.shell.is_symlink())
        self.assertFalse(self.shell.resolve().is_relative_to(ROOT))
        self.assertEqual(self.shell.read_bytes(), (ROOT / 'agent-shell/bash').read_bytes())
        self.assertTrue(os.access(self.shell, os.X_OK))
        self.assertEqual(self.unit.read_text(), (ROOT / 'agent-shell/agents.slice').read_text())
        self.assertEqual(self.reloads(), ['--user daemon-reload'])
        self.assertIn('MANUAL', out)

    @unittest.skipUnless(SYSTEMD, 'needs systemd')
    def test_a_second_run_changes_nothing(self):
        self.install()
        before = [(p.stat().st_mtime_ns, p.stat().st_mode, p.read_bytes()) for p in (self.shell, self.unit)]
        journal, _ = self.install('second')
        self.assertEqual(journal.entries, [])
        self.assertEqual([(p.stat().st_mtime_ns, p.stat().st_mode, p.read_bytes()) for p in (self.shell, self.unit)], before)
        self.assertEqual(self.reloads(), ['--user daemon-reload'])

    @unittest.skipUnless(SYSTEMD, 'needs systemd')
    def test_no_hint_once_a_config_names_the_shell(self):
        other = self.config.with_name('opencode.json')
        other.write_text(f'{{"shell": "{self.shell}"}}\n')
        _, out = self.install(configs=[other, self.config])
        self.assertNotIn('MANUAL', out)

    @unittest.skipUnless(SYSTEMD, 'needs systemd')
    def test_the_command_is_handed_over_as_it_was_written(self):
        command = 'A=1; echo "${A} $$"'
        self.fake('systemd-run', 'printf "%s\\n" "$@"')
        (self.base / 'systemd').mkdir()
        with socket.socket(socket.AF_UNIX) as session:
            session.bind(str(self.base / 'systemd/private'))  # what the shell takes for a user session
            sent = subprocess.run([ROOT / 'agent-shell/bash', '-c', command], capture_output=True, text=True, timeout=30,
                                  env={**os.environ, 'FLEET_BOX': '', 'FLEET_BOX_OFF': '0'}).stdout.splitlines()
        self.assertIn('--expand-environment=no', sent[:sent.index('--')])
        self.assertEqual(sent[sent.index('--') + 1:], ['/usr/bin/bash', '-c', command])

    @unittest.skipUnless(SYSTEMD, 'needs systemd')
    def test_an_older_systemd_gets_no_option_it_does_not_know(self):
        self.fake('systemd-run', 'echo "     --scope    Run this as a scope"')
        self.install()
        self.assertIn('--slice=agents.slice', self.shell.read_text())
        self.assertNotIn('--expand-environment=no', self.shell.read_text())

    def test_nothing_happens_without_systemd_run(self):
        with mock.patch.object(shutil, 'which', return_value=None):
            journal, out = self.install()
        self.assertEqual((journal.entries, out), ([], ''))
        self.assertFalse(self.shell.exists())
        self.assertFalse(self.unit.exists())
        self.assertEqual(self.reloads(), [])

    @unittest.skipUnless(SYSTEMD, 'needs systemd')
    def test_restore_puts_back_what_was_there(self):
        self.unit.parent.mkdir(parents=True)
        self.unit.write_text('[Slice]\n# mine\n')
        self.install()
        self.assertTrue(self.shell.is_file())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(install_journal.restore(self.base / 'backup', False), 0)
        self.assertEqual(self.unit.read_text(), '[Slice]\n# mine\n')
        self.assertFalse(self.shell.exists())

    @unittest.skipUnless(SYSTEMD, 'needs systemd')
    def test_the_opencode_step_hands_over_the_home_folder_and_the_configs_it_found(self):
        journal = install_journal.Journal(self.base / 'backup', False)
        out = io.StringIO()
        with redirect_stdout(out):
            install_opencode.link(journal, {'home': self.home, 'opencode': self.config.parent}, [], False)
        self.assertTrue(self.shell.is_file())
        self.assertTrue(self.unit.is_file())
        self.assertIn(f'give every agent command its own memory box, in {self.config}', out.getvalue())


@unittest.skipUnless(USER_SESSION, 'needs a systemd user session')
class BoxedCommandTests(unittest.TestCase):
    def test_the_box_changes_nothing_about_what_a_command_does(self):
        env = {**os.environ, 'FLEET_BOX': '', 'FLEET_BOX_OFF': '0'}

        def run(shell, command):
            done = subprocess.run([shell, '-c', command], input='one\ntwo\n', capture_output=True, text=True, env=env, timeout=30)
            return done.stdout, done.stderr, done.returncode

        self.assertIn('agents.slice', run(ROOT / 'agent-shell/bash', 'cat /proc/self/cgroup')[0])
        for command in COMMANDS:
            with self.subTest(command):
                self.assertEqual(run(ROOT / 'agent-shell/bash', command), run('/usr/bin/bash', command))


if __name__ == '__main__':
    unittest.main()
