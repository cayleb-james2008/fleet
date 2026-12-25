"""The agent shell setup: a real copy of the shell and its slice, written through the journal and put back by restore."""
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import shutil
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
        (bin_dir / 'systemctl').write_text(f'#!/bin/sh\necho "$@" >> "{self.log}"\n')
        (bin_dir / 'systemctl').chmod(0o755)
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


if __name__ == '__main__':
    unittest.main()
