"""The local memory service must work by default, loopback only, without keys, and change nothing on a dry run."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
import hindsight_setup  # noqa: E402
from harness_runtime import core  # noqa: E402


class SetupTests(unittest.TestCase):
    def env(self, tmp):
        names = ('HINDSIGHT_API_URL', 'HINDSIGHT_BANK_ID', 'HINDSIGHT_API_KEY')
        env = {k: v for k, v in os.environ.items() if k not in names}
        env.update(HOME=tmp, XDG_CONFIG_HOME=str(Path(tmp) / 'cfg'), XDG_DATA_HOME=str(Path(tmp) / 'data'))
        return mock.patch.dict(os.environ, env, clear=True)

    def test_client_reads_the_local_config_when_nothing_is_set(self):
        with tempfile.TemporaryDirectory() as tmp, self.env(tmp):
            with self.assertRaisesRegex(ValueError, 'hindsight_setup'):
                core.hindsight_client()
            folder = Path(tmp) / 'cfg' / 'unified-harness'
            folder.mkdir(parents=True)
            (folder / 'hindsight.json').write_text(json.dumps({'url': 'http://127.0.0.1:1', 'bank': 'b'}))
            self.assertIsNotNone(core.hindsight_client())
            with self.assertRaises(ValueError):
                core.hindsight_client('shared')

    def test_dry_run_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, self.env(tmp):
            self.assertEqual(hindsight_setup.setup(dry_run=True), 0)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_a_copied_home_never_reaches_the_real_service(self):
        with tempfile.TemporaryDirectory() as tmp, self.env(tmp), \
                mock.patch.object(hindsight_setup, 'healthy', return_value=False), \
                mock.patch.object(hindsight_setup.subprocess, 'run') as run, \
                mock.patch.object(hindsight_setup.subprocess, 'Popen') as popen:
            self.assertEqual(hindsight_setup.setup(), 0)
            self.assertFalse(hindsight_setup.ensure_background())
            run.assert_not_called()
            popen.assert_not_called()
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_service_is_loopback_only_and_keyless_by_default(self):
        lines = hindsight_setup.env_lines(hindsight_setup.load_config({'config': Path('/nonexistent')}))
        self.assertIn('HINDSIGHT_API_HOST=127.0.0.1', lines)
        self.assertIn('HINDSIGHT_API_LLM_PROVIDER=none', lines)
        self.assertFalse([x for x in lines if 'KEY' in x])

    def test_llm_needs_a_key_first_and_the_key_stays_out_of_the_config(self):
        with tempfile.TemporaryDirectory() as tmp, self.env(tmp):
            self.assertEqual(hindsight_setup.main(['--llm', 'opencode-go']), 1)
            self.assertFalse((Path(tmp) / 'cfg').exists())
        lines = hindsight_setup.env_lines({'url': 'http://127.0.0.1:18888', 'llm': hindsight_setup.PRESETS['opencode-go']})
        self.assertIn('HINDSIGHT_API_LLM_MODEL=deepseek-v4.1-flash', lines)
        self.assertFalse([x for x in lines if 'API_KEY' in x])

    def test_a_session_start_sets_memory_up_once_an_hour_and_never_over_a_manual_setup(self):
        with tempfile.TemporaryDirectory() as tmp, self.env(tmp), \
                mock.patch.object(hindsight_setup, 'healthy', return_value=False), \
                mock.patch.object(hindsight_setup, 'own_home', return_value=True), \
                mock.patch.object(hindsight_setup.subprocess, 'Popen') as popen:
            self.assertTrue(hindsight_setup.ensure_background())
            self.assertFalse(hindsight_setup.ensure_background())
            self.assertEqual(popen.call_count, 1)
            with mock.patch.dict(os.environ, {'HINDSIGHT_API_URL': 'http://x'}):
                self.assertFalse(hindsight_setup.ensure_background(retry_seconds=0))
        with tempfile.TemporaryDirectory() as tmp, self.env(tmp), \
                mock.patch.object(hindsight_setup, 'healthy', return_value=True), \
                mock.patch.object(hindsight_setup.subprocess, 'Popen') as popen:
            self.assertFalse(hindsight_setup.ensure_background())
            popen.assert_not_called()


if __name__ == '__main__':
    unittest.main()
