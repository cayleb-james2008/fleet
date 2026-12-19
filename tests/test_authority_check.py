"""authority_check must fail closed: a missing target or an unscanned (symlinked/missing) gate file is a finding."""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import authority_check as ac  # noqa: E402


class GateHashesTests(unittest.TestCase):
    def test_symlink_and_missing_files_are_problems_not_skips(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / 'real.py'
            real.write_text('note = "never do this"\n', encoding='utf-8')
            link = root / 'link.py'
            link.symlink_to(real)
            gates, _lines, problems = ac.gate_hashes([real, link, root / 'missing.py'])
            self.assertEqual(len(gates), 1, gates)
            self.assertTrue(any('symlink' in p for p in problems), problems)
            self.assertTrue(any('missing' in p for p in problems), problems)


class CheckTests(unittest.TestCase):
    def run_check(self, targets, code_gates):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'AGENTS.md').write_text('# Rules\n', encoding='utf-8')
            real = root / 'gate.py'
            real.write_text('note = "never do this"\n', encoding='utf-8')
            link = root / 'link.py'
            link.symlink_to(real)
            targets = [(link if p == 'LINK' else root / p, kind, limit) for p, kind, limit in targets]
            code_gates = [link if p == 'LINK' else root / p for p in code_gates]
            buf = io.StringIO()
            with mock.patch.multiple(ac, TARGETS=targets, CODE_GATES=code_gates, ADAPTERS=[],
                                     CANONICAL=root / 'AGENTS.md', BASELINE=root / 'no-baseline.json',
                                     permission_entries=lambda: {}), redirect_stdout(buf):
                code = ac.check(False, False, False)
            return code, buf.getvalue()

    def test_a_missing_target_is_a_finding(self):
        code, out = self.run_check([('gone.md', 'notes', 100)], [])
        self.assertEqual(code, 1, out)
        self.assertIn('missing', out)

    def test_a_symlinked_code_gate_file_is_a_finding(self):
        code, out = self.run_check([], ['LINK'])
        self.assertEqual(code, 1, out)
        self.assertIn('symlink', out)


if __name__ == '__main__':
    unittest.main()
