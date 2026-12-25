"""What the self-improvement editor is told about real sessions: the meter's own report, short and without titles."""
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts'), str(ROOT / 'tests')]
import evolve_evidence  # noqa: E402
from harness_runtime.efficiency import losses, report  # noqa: E402
from test_efficiency import Book  # noqa: E402


class SessionLossesTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name, value in (('_oom_kills', lambda *_: []), ('_freezes', lambda: [])):  # the machine's own logs
            self.enterContext(mock.patch.object(losses, name, value))

    def history(self, name):
        return mock.patch.dict('os.environ', {'OPENCODE_DB': str(self.folder / name)})

    def test_the_loss_is_named_and_no_session_title_leaves(self):
        book, began = Book(self.folder / 'opencode.db'), int(time.time()) - 3600
        book.session('lead')
        book.session('chore', 'lead', 'runner')
        for n in range(10):
            book.step('chore', began + n * 60, output=1_000_000)
        book.link.commit()
        with self.history('opencode.db'):
            self.assertIn('title of', report.text(report.measure(48)))
            told = evolve_evidence._session_losses_summary()
        self.assertIn('big model on a small job', told)
        self.assertNotIn('title of', told)

    def test_a_long_report_is_cut(self):
        with mock.patch.object(report, 'measure', lambda hours: hours), \
                mock.patch.object(report, 'text', lambda hours: f'{hours} hours ' + 'x' * 3000):
            told = evolve_evidence._session_losses_summary()
        self.assertTrue(told.startswith('48 hours '))
        self.assertEqual(len(told), 1500)

    def test_a_history_that_cannot_be_read_says_so(self):
        with self.history('none.db'):
            self.assertEqual(evolve_evidence._session_losses_summary(), 'Session losses unavailable.')


if __name__ == '__main__':
    unittest.main()
