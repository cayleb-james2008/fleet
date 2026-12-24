"""No machine that bills is ever forgotten, whoever dies and whatever Google answers. And the owner's own notebook is never touched."""
import os
import signal
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_case import MakeCase  # noqa: E402

if sys.platform != 'win32':
    from harness_runtime.make import api  # noqa: E402
    from harness_runtime.make.store import Store  # noqa: E402
    from harness_runtime.make.turns import Turns  # noqa: E402


class MoneyTests(MakeCase):
    def setUp(self):
        super().setUp()
        self.models({'give_up_s': 30}, pretend={})
        self.machine('opened in a browser', by='the owner', endpoint='mine')  # listed as [?], just like a machine of ours whose record was lost
        self.addCleanup(lambda: self.assertIn('mine', self.on(), "the owner's own notebook was shut down"))

    def ours(self):
        return [m for m in self.on().values() if m['by'] == 'fleet']

    def kill(self, runner):
        os.killpg(runner.pid, signal.SIGKILL)
        runner.wait()

    # -- the runner dies -----------------------------------------------------------
    def test_a_runner_killed_at_work_costs_no_machine_and_no_job(self):
        job = self.submit(options={'seconds': 2.0})
        runner = self.start_real_runner()
        self.wait_for(job, 'running')
        self.kill(runner)
        self.assertEqual(len(self.ours()), 1, 'nobody knows this machine at this point')
        self.run_line()
        self.assertEqual(self.job(job)['state'], 'done')
        self.assertTrue(Store(self.root).receipts('machines')[0]['cut_off'], 'what it cost is written down')
        self.assertNothingLeftOn()

    def test_a_machine_that_comes_after_its_runner_was_killed_is_found_and_used(self):
        for needed in (True, False):
            with self.subTest(needed=needed):
                self.plan(G4='ok', grant_s=1.5)
                asked, had, job = len(self.rows('reached.log')), self.granted(), self.submit()
                runner = self.start_real_runner()
                self.until(lambda: len(self.rows('reached.log')) > asked)  # killed any sooner, Google would not know of the request
                self.kill(runner)
                self.assertEqual(self.ours(), [], 'Google has not given it yet')
                if not needed:
                    Store(self.root).save({**self.job(job), 'state': 'failed'})
                self.run_line()
                self.assertEqual((self.job(job)['state'], self.granted() - had), ('done' if needed else 'failed', 1))
                self.assertNothingLeftOn()
        self.assertEqual(len(Store(self.root).receipts('machines')), 2, 'both are written down')

    def test_a_job_handed_in_while_a_runner_is_told_to_end_gets_a_new_one(self):
        self.submit(options={'seconds': 20.0})
        self.plan(G4='ok', stop_s=2)
        runner = self.start_real_runner()
        self.until(lambda: any(self.job(j)['state'] == 'running' for j in Store(self.root).live()))
        os.kill(runner.pid, signal.SIGTERM)
        self.until(lambda: not Store(self.root).is_open('pretend'))
        with mock.patch.object(api, 'start_runner') as start:
            api.submit(self.root, 'picture', 'a new fox', out=str(self.out))
        self.assertIsNone(runner.poll(), 'the old one is still shutting its machine down')
        start.assert_called_once()

    def test_a_runner_told_to_end_first_shuts_its_machine_down(self):
        for moment, grant_s in (('while Google looks for a card', 1.5), ('at work', 0)):
            with self.subTest(moment):
                self.plan(G4='ok', grant_s=grant_s)
                asked, job = len(self.calls('new')), self.submit(options={'seconds': 20.0})
                runner = self.start_real_runner()
                self.until(lambda: len(self.calls('new')) > asked if grant_s else self.job(job)['state'] == 'running')
                os.kill(runner.pid, signal.SIGTERM)
                runner.wait(25)
                self.assertEqual(self.job(job)['state'], 'waiting')
                self.assertNothingLeftOn()
                Store(self.root).save({**self.job(job), 'state': 'failed'})

    # -- Google's answers -----------------------------------------------------------
    def test_a_machine_whose_answer_got_lost_is_used_and_not_paid_twice(self):
        self.plan(G4='ok', client_timeout=0.3, answer_s=5)
        job = self.submit()
        self.run_line()
        self.assertEqual((self.job(job)['state'], self.granted()), ('done', 1))
        self.assertNothingLeftOn()

    def test_no_other_card_is_asked_for_while_one_may_still_come(self):
        self.plan(G4='ok', A100='ok', client_timeout=0.2, grant_s=1.5)
        job = self.submit()
        runner = self.start()
        self.until(lambda: self.calls('new'))
        self.until(lambda: 'gave no clear answer' in self.job(job)['note'])
        self.plan(G4='ok', A100='ok')
        runner.join(30)
        self.assertEqual([c[c.index('--gpu') + 1] for c in self.calls('new')], ['G4'], 'the one that came late is as good as any')
        self.assertEqual(self.job(job)['state'], 'done')
        self.assertNothingLeftOn()

    def test_no_second_machine_while_the_first_will_not_stop(self):
        for trouble in ('lie', 'fail'):
            with self.subTest(trouble):
                self.models({'give_up_s': 0.5}, pretend={})
                self.plan(G4='ok', stop=trouble)
                before = self.granted()
                first, second = self.submit(), None
                self.run_line()
                self.assertEqual(self.job(first)['state'], 'done')
                self.assertFalse(Store(self.root).receipts('machines')[-1]['confirmed_gone'])
                second = self.submit()
                self.run_line()
                self.assertIn('Google has not said yet what became of the last machine', self.job(second)['note'])
                self.assertEqual((self.granted() - before, len(self.ours())), (1, 1))
                self.plan(G4='ok')
                self.run_line()
                self.assertEqual(self.job(second)['state'], 'done')
                self.assertNothingLeftOn()

    def test_a_rate_that_another_machine_disturbed_is_not_booked(self):
        job, usage = self.submit(), api.Colab.usage
        with mock.patch.object(api.Colab, 'usage', lambda colab: {**usage(colab), 'machines': 3 if self.ours() else 1}):
            self.run_line()
        self.assertIsNone(self.job(job)['units'])
        self.assertIsNone(Store(self.root).receipts('machines')[0]['rate_per_hour'])
        self.assertEqual(self.job(job)['state'], 'done')

    # -- fleet make stop --------------------------------------------------------------
    def test_stop_ends_a_working_line_and_what_waits(self):
        running = self.submit(options={'seconds': 20.0})
        self.start_real_runner()
        self.wait_for(running, 'running')
        said = api.stop(self.root)
        self.assertEqual((len(said['stopped']), sorted(said)), (1, ['stopped']))
        self.assertEqual((self.job(running)['state'], self.job(running)['error']), ('failed', 'Stopped while it was running.'))
        self.assertNothingLeftOn()

    def test_stop_finds_machines_nobody_is_left_to_know_of(self):
        self.plan(G4='ok', grant_s=1.5)
        job = self.submit()
        runner = self.start_real_runner()
        self.until(lambda: self.calls('new'))
        self.kill(runner)
        said = api.stop(self.root)
        self.assertEqual((said['stopped'], list(said['not_confirmed'])), ([], ['pretend']))
        self.assertIn('Run fleet make stop again', said['next'])
        self.assertEqual(self.job(job)['error'], 'Stopped before it ran.')
        self.until(self.ours)
        self.assertEqual(len(api.stop(self.root)['stopped']), 1)
        self.assertNothingLeftOn()

    def test_a_note_about_a_machine_that_never_came_goes_away(self):
        Turns(Store(self.root), 'pretend').hold(name='fleet-x', gpu='G4', asked=0)
        self.assertEqual(api.stop(self.root), {'stopped': ['fleet-x']})
        self.assertEqual(self.markers(), [])

    def test_nothing_new_is_taken_in_while_stop_is_at_work(self):
        store, ready, over = Store(self.root), threading.Event(), threading.Event()

        def stopping():
            with store.lock('stopping'):
                ready.set()
                over.wait(10)
        thread = threading.Thread(target=stopping)
        thread.start()
        ready.wait(10)
        with self.assertRaisesRegex(ValueError, 'Hand the job in again in a minute'):
            self.submit()
        over.set()
        thread.join()
        self.assertEqual(self.submit()['state'], 'waiting')

    def test_a_line_that_nobody_works_is_taken_up_again_to_shut_its_machine_down(self):
        self.machine('fleet-x')
        Turns(Store(self.root), 'pretend').hold(name='fleet-x', endpoint='e1', gpu='G4')
        with mock.patch.object(api, 'start_runner') as start:
            said = api.overview(self.root)
        start.assert_called_once_with(self.root, 'pretend')
        self.assertEqual(said['machines'], [{'model': 'pretend', 'gpu': 'G4', 'runner': 'starting again, to shut it down'}])
        self.run_line()
        self.assertNothingLeftOn()


if __name__ == '__main__':
    unittest.main()
