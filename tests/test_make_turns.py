"""One rented machine, several lines: who gets it next, and who has to shut it down when a runner dies halfway."""
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_case import MakeCase  # noqa: E402

if sys.platform != 'win32':
    from harness_runtime.make import turns  # noqa: E402
    from harness_runtime.make.line import Line  # noqa: E402
    from harness_runtime.make.machines import ColabMachine  # noqa: E402
    from harness_runtime.make.store import Store  # noqa: E402
    from harness_runtime.make.turns import Turns  # noqa: E402


class TurnTests(MakeCase):
    def setUp(self):
        super().setUp()
        self.plan(G4='ok', limit=1)
        self.models({'linger_s': 8, 'give_up_s': 30}, pretend={}, other={}, third={})
        self.store = Store(self.root)

    def start(self, model):
        thread = threading.Thread(target=self.run_line, args=(model,))
        thread.start()
        self.addCleanup(thread.join, 40)
        return thread

    def until(self, true, seconds=20):
        end = time.time() + seconds
        while not true():
            self.assertLess(time.time(), end, 'waited in vain')
            time.sleep(0.02)

    def granted(self):
        """How many machines Google really handed out."""
        return len(self.calls('new')) - self.refusals()

    def refusals(self):
        return sum('Allocation refused' in line for line in (self.cloud / 'refused.log').read_text().splitlines()) if (self.cloud / 'refused.log').exists() else 0

    def test_a_line_that_runs_dry_hands_its_machine_to_the_line_that_waits(self):
        first, second = self.submit('fox', options={'seconds': 1.5}), self.submit('owl', model='other')
        begun = time.time()
        one = self.start('pretend')
        self.until(lambda: self.job(first)['state'] == 'running')
        two = self.start('other')
        self.until(lambda: 'in use for pretend now' in self.job(second)['note'])
        self.assertIn('Google lets this account have 1 machine at a time', self.job(second)['note'])
        one.join(20)
        self.assertLess(time.time() - begun, 8, 'nobody lingers while another line waits')
        two.join(30)
        self.assertEqual([self.job(first)['state'], self.job(second)['state']], ['done', 'done'])
        self.assertEqual(self.job(second)['how'], 'A G4 was on already for pretend. So it ran on G4.')
        self.assertEqual(self.granted(), 1)
        self.assertEqual(len(self.calls('stop')), 1)
        rows = self.store.receipts('machines')
        self.assertEqual([(r['model'], r.get('passed_to'), r.get('confirmed_gone')) for r in rows], [('pretend', 'other', None), ('other', None, True)])
        self.assertEqual(rows[0]['name'], rows[1]['name'])
        self.assertLessEqual(rows[0]['ended'], rows[1]['started'] + 0.1, 'no second is billed twice')
        self.assertNothingLeftOn()

    def test_google_is_left_alone_while_the_one_machine_is_ours(self):
        first, second = self.submit(options={'seconds': 4.0}), self.submit(model='other')
        self.start('pretend')
        self.until(lambda: self.job(first)['state'] == 'running')
        self.start('other')
        self.until(lambda: 'in use for pretend' in self.job(second)['note'])
        asked = len(self.calls('new'))
        self.assertLessEqual(asked, 2, 'one refusal is enough to know')
        time.sleep(1.5)  # several rounds
        self.assertEqual(len(self.calls('new')), asked)
        self.until(lambda: self.job(second)['state'] == 'done', 30)

    def test_the_longest_wait_that_fits_goes_first(self):
        self.models(pretend={}, big={'vram_gb': 60}, third={}, other={}, no_l4={'gpus': ['G4']})
        for model in ('big', 'no_l4', 'third', 'other', 'third', 'pretend'):
            self.submit(model=model)
            time.sleep(0.11)  # jobs are told apart by tenths of a second
        machine = SimpleNamespace(where='colab', gpu='L4', card={'vram_gb': 22.5}, since=time.time())
        with mock.patch.object(Store, 'is_open', return_value=True):
            self.assertEqual(Turns(self.store, 'pretend').next_lines(machine, 14400), ['third', 'other'])
            machine.since -= 14000
            self.assertEqual(Turns(self.store, 'pretend').next_lines(machine, 14400), [], 'too old to start another model on')
        self.assertEqual(Turns(self.store, 'pretend').next_lines(machine, 14400), [], 'nobody is there to take it')

    def test_a_machine_whose_model_did_not_start_is_not_passed_on(self):
        self.models({'linger_s': 0.2, 'give_up_s': 30}, pretend={'serve': 'broken'}, other={})
        first, second = self.submit(), self.submit(model='other')
        with mock.patch.object(Store, 'is_open', return_value=True), mock.patch.object(ColabMachine, 'rest', return_value=True), mock.patch.object(Turns, 'give') as give:
            self.run_line()
        give.assert_not_called()  # a machine with something wrong would fail every line in turn
        self.assertEqual([self.job(first)['state'], self.job(second)['state']], ['failed', 'waiting'])
        self.assertNothingLeftOn()

    def test_an_offer_nobody_takes_ends_with_the_machine_shut_down(self):
        first, second = self.submit(), self.submit(model='other')
        with mock.patch.object(Store, 'is_open', return_value=True), mock.patch.object(turns, 'REACTS_S', 0.3):
            self.run_line()
        self.assertEqual([self.job(first)['state'], self.job(second)['state']], ['done', 'waiting'])
        self.assertEqual(list(self.store.lines.glob('*.offer')), [])
        self.assertNothingLeftOn()

    def on(self, name):
        (self.cloud / 'state.json').write_text(json.dumps({name: {'gpu': 'G4', 'endpoint': 'e1', 'pid': 0}}))

    def test_a_giver_that_died_does_not_shut_down_a_machine_that_was_taken(self):
        self.on('m1')
        for model in ('pretend', 'other'):
            Turns(self.store, model).hold('m1', 'e1')
        Line(self.root, 'pretend').recover()
        self.assertEqual(self.store.lines.joinpath('pretend.machine').exists(), False)
        self.assertEqual(Turns(self.store, 'third').others(), ['other'])
        self.assertIn('m1', json.loads((self.cloud / 'state.json').read_text()), 'the machine works for the other line')

    def test_a_giver_that_died_before_anyone_took_it_shuts_it_down(self):
        self.on('m1')
        Turns(self.store, 'pretend').hold('m1', 'e1')
        Turns(self.store, 'other').offer.write_text(json.dumps({'name': 'm1', 'endpoint': 'e1'}))
        Line(self.root, 'pretend').recover()
        self.assertEqual(Turns(self.store, 'other').take(), {})
        self.assertNothingLeftOn()

    def test_a_session_the_owner_opened_is_no_line_to_wait_for(self):
        self.models({'give_up_s': 0}, pretend={'gpus': ['G4']})
        self.on('my-notebook')
        job = self.submit()
        self.run_line()
        self.assertIn('G4: Google allows no more machines at a time', self.job(job)['note'])
        self.assertEqual(Turns(self.store, 'pretend').crowded(), [])


if __name__ == '__main__':
    unittest.main()
