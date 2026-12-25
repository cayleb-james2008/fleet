"""The meter finds planted losses in a made-up history, prices them, and says nothing about a clean one."""
from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
import efficiency  # noqa: E402
from harness_runtime.efficiency import history, losses, price, report  # noqa: E402

NOW = 1_800_000_000


class Book:
    """Writes the few tables the reader knows, the way OpenCode does."""

    def __init__(self, path: Path):
        self.path, self.link, self.count = path, sqlite3.connect(path), 0
        self.link.executescript('''create table session_v2(id, parent_id, title, agent, directory, time_created);
            create table session_message(id, session_id, type, seq, time_created, data);
            create table session_part(id, session_id, message_id, type, data);''')

    def session(self, name, parent=None, agent='mahoraga', began=NOW):
        self.link.execute('insert into session_v2 values(?,?,?,?,?,?)', (name, parent, f'title of {name}', agent, '/w', began * 1000))

    def step(self, session, at, model='opus', read=40_000, write=1000, output=500, kind='assistant', plan=None, calls=(), provider='claude-agent'):
        self.count += 1
        data = {'time': {'completed': (at + 10) * 1000}, 'model': {'providerID': provider, 'id': model},
                'tokens': {'input': 0, 'output': output, 'reasoning': 0, 'cache': {'read': read, 'write': write}}}
        if plan is not None:
            data['native'] = {'rateLimit': {'unifiedWindows': {'seven_day': {'utilization': plan}}}}
        self.link.execute('insert into session_message values(?,?,?,?,?,?)', (f'm{self.count}', session, kind, self.count, at * 1000, json.dumps(data)))
        for n, call in enumerate(calls):
            state = {'status': 'error' if call.get('error') else 'completed', 'input': {'code': call.get('code', '')}, 'error': call.get('error'),
                     'content': [{'type': 'text', 'text': call.get('text', '')}]}
            body = {'type': 'tool', 'name': 'execute', 'state': state, 'time': {'ran': (at + 1) * 1000, 'completed': (at + call.get('takes', 5)) * 1000}}
            self.link.execute('insert into session_part values(?,?,?,?,?)', (f'p{self.count}-{n}', session, f'm{self.count}', 'tool', json.dumps(body)))

    def says(self, session, at, text, sender=None):
        data = {'text': text, **({'metadata': {'sessionOrigin': {'sessionID': sender}}} if sender else {})}
        self.count += 1
        self.link.execute('insert into session_message values(?,?,?,?,?,?)', (f'm{self.count}', session, 'user', self.count, at * 1000, json.dumps(data)))

    def losses(self):
        self.link.commit()
        with mock.patch.object(losses, '_oom_kills', lambda *_: []), mock.patch.object(losses, '_freezes', lambda: []):
            return {loss.cause: loss for loss in losses.find(history.read(0, NOW * 2, path=self.path))[1]}


class MeterTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.book = Book(self.folder / 'opencode.db')
        self.book.session('lead')

    def steps(self, session, first, count, every=60, **more):
        for n in range(count):
            self.book.step(session, first + n * every, **more)

    def test_a_clean_history_has_no_losses(self):
        self.book.says('lead', NOW, 'build it')
        self.steps('lead', NOW, 30, read=20_000)
        self.book.session('chore', 'lead', 'runner')
        self.steps('chore', NOW, 30, read=20_000, model='haiku')
        self.assertEqual(self.book.losses(), {})

    def test_a_pause_of_over_an_hour_pays_for_the_session_again(self):
        self.book.step('lead', NOW, read=200_000)
        self.book.says('lead', NOW + 3999, 'go on')
        self.book.step('lead', NOW + 4000, read=0, write=202_000)
        self.book.step('lead', NOW + 4060, read=202_000)
        loss = self.book.losses()['prompt cache lost']
        self.assertAlmostEqual(loss.dollars, 201_000 * 4.8 / 1e6)
        self.assertIn('1 times', loss.what)
        self.assertIn('1 of them after a pause', loss.what)

    def test_a_memory_cut_is_no_lost_cache(self):
        self.book.step('lead', NOW, read=200_000)
        self.book.step('lead', NOW + 60, read=200_000, kind='compaction')
        self.book.step('lead', NOW + 120, read=0, write=60_000)
        self.assertNotIn('prompt cache lost', self.book.losses())

    def test_a_chore_on_the_big_model_costs_the_difference(self):
        self.book.session('chore', 'lead', 'runner')
        self.steps('chore', NOW, 10, read=0, write=0, output=1_000_000)
        self.assertAlmostEqual(self.book.losses()['big model on a small job'].dollars, 10 * (20 - .5))

    def test_a_builder_on_its_own_model_is_no_loss(self):
        self.book.session('build', 'lead', 'general')
        self.steps('build', NOW, 10, read=20_000, model='sonnet')
        self.assertEqual(self.book.losses(), {})

    def test_only_reviewers_started_by_helpers_count(self):
        self.book.session('mine', 'lead', 'verifier')
        self.book.session('build', 'lead', 'general')
        self.book.session('theirs', 'build', 'grader')
        for name in ('mine', 'theirs'):
            self.steps(name, NOW, 3, read=0, output=1_000_000)
        found = self.book.losses()['reviewers started by helpers']
        self.assertEqual(found.count, 1)
        self.assertIn('1 of 2', found.what)

    def test_work_after_wrap_up_counts_until_new_work(self):
        self.book.says('lead', NOW, 'okay please just wrap up')
        self.book.says('lead', NOW + 60, 'continue')
        self.book.says('lead', NOW + 90, 'wrap up is not what I meant, says the other session', sender='other')
        self.steps('lead', NOW + 600, 2, read=0)      # inside the half hour a wrap-up may take
        self.steps('lead', NOW + 3600, 5, read=0)
        self.book.says('lead', NOW + 7200, 'now add a shop')
        self.steps('lead', NOW + 7300, 4, read=0)
        found = self.book.losses()['work after "wrap up"']
        self.assertEqual(found.count, 1)
        self.assertAlmostEqual(found.dollars, 5 * (500 * 20 + 1000 * 5) / 1e6)

    def test_waiting_ends_with_a_job_not_with_the_owner(self):
        self.steps('lead', NOW, 1, read=0)
        self.steps('lead', NOW + 3600, 1, read=0)     # nobody spoke: it waited for a job
        self.book.says('lead', NOW + 7200, 'next')
        self.steps('lead', NOW + 7201, 1, read=0)     # the owner was away
        found = self.book.losses()['waiting with nothing else running']
        self.assertEqual(found.count, 1)
        self.assertAlmostEqual(found.hours, 1, places=1)

    def test_text_that_is_long_repeated_or_refused(self):
        page = 'x' * 50_000
        self.book.step('lead', NOW, read=0, calls=[{'text': page}])
        self.book.step('lead', NOW + 60, read=0, calls=[{'text': page}, {'error': 'Blocked: no'}])
        found = self.book.losses()
        self.assertEqual(found['the same thing read again'].count, 1)
        self.assertEqual(found['long printouts'].count, 2)
        self.assertEqual(found['refused or failed calls'].count, 1)

    def test_a_heavy_start_is_priced_over_the_whole_session(self):
        self.steps('lead', NOW, 100, read=44_000, write=0)
        found = self.book.losses()['start-up text']
        self.assertAlmostEqual(found.dollars, 12_000 * (5 + .2 * 100) / 1e6)

    def test_a_kill_costs_the_time_until_work_goes_on(self):
        self.steps('lead', NOW, 2, read=0)
        self.steps('lead', NOW + 7300, 2, read=0)
        self.book.link.commit()
        book = losses.Ledger(history.read(0, NOW * 2, path=self.book.path))
        found = losses.app_kills(book, lambda *_: [NOW + 100])
        self.assertEqual((found.count, round(found.hours, 1)), (1, 2.0))

    def test_a_standstill_costs_every_session_at_work(self):
        self.book.session('other')
        self.book.session('later')
        for name in ('lead', 'other'):
            self.steps(name, NOW, 10, read=0)
        self.steps('later', NOW + 90_000, 1, read=0)
        self.book.link.commit()
        book = losses.Ledger(history.read(0, NOW * 2, path=self.book.path))
        found = losses.server_froze(book, [{'at': NOW + 300, 'seconds': 90}, {'at': NOW - 9000, 'seconds': 50}])
        self.assertEqual((found.count, round(found.hours, 3), len(found.by)), (1, 0.05, 2))

    def test_a_session_already_under_way_does_not_count_as_a_start(self):
        self.book.session('older', began=NOW - 90_000)
        self.steps('older', NOW, 5, read=300_000)
        self.steps('lead', NOW, 5, read=20_000)
        self.book.link.commit()
        with mock.patch.object(losses, '_oom_kills', lambda *_: []), mock.patch.object(losses, '_freezes', lambda: []):
            found = losses.start_up_text(losses.Ledger(history.read(NOW - 60, NOW * 2, path=self.book.path)))
        self.assertEqual(found.count, 0)
        self.assertIn('starts 21K', found.what)

    def test_a_point_is_measured_from_the_plans_own_meter(self):
        for n in range(11):
            self.book.step('lead', NOW + n, read=0, write=0, output=1_000_000, plan=n / 100)  # 20 dollars a step, 1% each
        self.book.link.commit()
        steps = history.read(0, NOW * 2, path=self.book.path).steps
        self.assertAlmostEqual(price.dollars_per_point(steps), 20)
        self.assertEqual(price.dollars_per_point(steps[:3]), price.DOLLARS_PER_POINT)

    def test_other_providers_cost_no_points(self):
        self.steps('lead', NOW, 5, provider='opencode-go', model='kimi')
        self.assertEqual(sum(price.dollars(s) for s in history.read(0, NOW * 2, path=self.book.path).steps), 0)

    def test_the_command_and_the_line_for_new_sessions(self):
        self.book.session('chore', 'lead', 'runner')
        self.steps('chore', NOW - 20_000, 250, output=100_000)
        self.book.link.commit()
        with mock.patch.dict('os.environ', {'OPENCODE_DB': str(self.book.path), 'HARNESS_HOME': str(self.folder / 'state')}), \
                mock.patch.object(efficiency.time, 'time', lambda: NOW), mock.patch.object(losses, '_oom_kills', lambda *_: []), \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(efficiency.main([]), 0)
            self.assertEqual(efficiency.main(['--line']), 0)
            self.assertEqual(efficiency.main(['--json', '--session', 'lead']), 0)
        self.assertIn('big model on a small job', out.getvalue())
        saved = json.loads((self.folder / 'state' / 'efficiency.json').read_text())
        self.assertTrue(saved['line'].startswith('EFFICIENCY, last 24 hours'))
        self.assertLess(len(saved['line']), 480)

    def test_no_history_is_said_plainly(self):
        with mock.patch.dict('os.environ', {'OPENCODE_DB': str(self.folder / 'none.db')}), mock.patch('sys.stderr', io.StringIO()) as said:
            self.assertEqual(efficiency.main([]), 1)
        self.assertIn('no OpenCode history', said.getvalue())

    def test_a_history_it_cannot_read_is_named(self):
        for name, content in (('empty.db', b''), ('text.db', b'not a database, only words')):
            path = self.folder / name
            path.write_bytes(content)
            with mock.patch.dict('os.environ', {'OPENCODE_DB': str(path)}), mock.patch('sys.stderr', io.StringIO()) as said:
                self.assertEqual(efficiency.main([]), 1)
            self.assertIn(f'{path} cannot be read', said.getvalue())


if __name__ == '__main__':
    unittest.main()