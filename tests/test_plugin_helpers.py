"""The OpenCode plugin starts its Python helpers in isolated mode with their output thrown away, so a helper that
crashes on start is silent: the watch pane never came up by itself from 9 to 22 December 2026. Each one must at least start."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

FLEET = Path(__file__).resolve().parents[1]


def helpers() -> list[Path]:
    source = (FLEET / 'opencode-plugin' / 'src' / 'index.ts').read_text(encoding='utf-8')
    spawned = re.findall(r'spawn\("python3", \["-I", join\(FLEET_ROOT, ([^)]+)\)', source)
    return [Path(*re.findall(r'"([^"]+)"', parts)) for parts in spawned]


class PluginHelpersTest(unittest.TestCase):
    def test_every_helper_starts_in_isolated_mode_from_any_folder(self):
        self.assertIn(Path('harness.py'), helpers())
        for helper in helpers():
            with self.subTest(helper=str(helper)), tempfile.TemporaryDirectory() as elsewhere:
                run = subprocess.run([sys.executable, '-I', str(FLEET / helper), '--help'], cwd=elsewhere,
                                     capture_output=True, text=True, timeout=60)
                self.assertEqual(run.returncode, 0, run.stderr[-400:])


if __name__ == '__main__':
    unittest.main()
