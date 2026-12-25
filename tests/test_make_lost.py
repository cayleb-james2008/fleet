"""Lines that drop, files that arrive damaged, models that hang or fall over: work that is done is not done twice, and one bad job hurts no other."""
import json
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_case import FAKES, MakeCase  # noqa: E402

if sys.platform != 'win32':
    from harness_runtime.make import feed, machines  # noqa: E402
    from harness_runtime.make.store import Store  # noqa: E402


class LostTests(MakeCase):
    def setUp(self):
        super().setUp()
        self.models({'give_up_s': 30}, pretend={})
        for name, seconds in (('ASK_S', 0.2), ('QUIET_S', 1.0), ('DEAD_S', 2.0), ('LOST_S', 6.0)):
            patch = mock.patch.object(feed, name, seconds)
            patch.start()
            self.addCleanup(patch.stop)

    def ran(self, prompt):
        return sum(row == f'run {prompt}' for row in self.rows('ran.log'))

    def states(self, *jobs):
        return [self.job(j)['state'] for j in jobs]

    # -- the connection ----------------------------------------------------------------
    def test_an_outage_costs_time_and_nothing_else(self):
        for cut in (True, False):  # the live line breaks, or it only falls silent
            with self.subTest(cut=cut):
                self.plan(G4='ok', cut=cut)
                before, prompt = self.granted(), f'fox {cut}'
                job = self.submit(prompt, options={'seconds': 1.5})
                runner = self.start()
                self.until(lambda: self.ran(prompt))
                self.network(False)
                time.sleep(3)
                self.network(True)
                runner.join(30)
                self.assertEqual((self.states(job), self.ran(prompt), self.granted() - before), (['done'], 1, 1))
                self.assertNothingLeftOn()

    def test_files_that_do_not_come_at_first_are_fetched_later(self):
        job = self.submit(options={'seconds': 1.0})
        runner = self.start()
        self.until(lambda: self.ran('a fox'))
        self.plan(G4='ok', fail_next={'download': 9})
        self.until(lambda: 'not arrived yet' in self.job(job)['note'])
        runner.join(30)
        self.assertEqual((self.states(job), self.ran('a fox'), self.granted()), (['done'], 1, 1))

    def test_damaged_files_are_sent_again(self):
        source = self.base / 'style.txt'
        source.write_text('blue')
        for way in ('upload', 'download'):
            with self.subTest(way):
                self.plan(G4='ok', damage_next=way)
                job = self.submit(inputs=[str(source)])
                self.run_line()
                self.assertEqual(self.states(job), ['done'])
                self.assertEqual(Path(self.job(job)['files'][0]).read_text(), 'a fox\n1.txt:blue')

    def test_a_machine_that_google_took_away_is_replaced(self):
        job = self.submit(options={'seconds': 1.0})
        runner = self.start()
        self.until(lambda: self.job(job).get('started'))
        self.switch_off()
        (self.cloud / 'machines.json').write_text('{}')
        runner.join(30)
        self.assertEqual((self.states(job), self.ran('a fox')), (['done'], 2))
        self.assertEqual(self.job(job)['tries'], 1)

    def test_reports_the_live_line_skipped_are_read_from_the_file(self):
        machine = machines.Machine(self.base / 'room')
        self.addCleanup(machine.close)
        said = [json.dumps({'event': 'beat', 'n': n}) for n in range(1, 6)]
        for n in (1, 2, 2, 5):
            machine._take(said[n - 1], live=True)
        self.assertEqual((machine.seen, machine.gap), (2, True), 'the fifth has to wait for the third')
        machine.fetch = lambda remote, local: Path(local).write_text('\n'.join([*said, '{"half a li']))
        self.assertEqual((machine.catch_up(), machine.seen, machine.gap), (3, 5, False))
        taken = []
        while (event := machine.next_event(0)):
            taken.append(event['n'])
        self.assertEqual(taken, [1, 2, 3, 4, 5])

        def offline(remote, local):
            raise machines.ColabError('error', 'no network')
        machine.fetch = offline
        self.assertIsNone(machine.catch_up(), 'not being able to ask is no news')

    # -- jobs that take others down ------------------------------------------------------
    def test_only_the_job_that_brings_machines_down_is_given_up(self):
        bad, *good = [self.submit(prompt) for prompt in ('crash', 'fox', 'owl', 'hen')]
        self.run_line()
        self.assertEqual(self.states(bad, *good), ['failed', 'done', 'done', 'done'])
        self.assertIn('twice', self.job(bad)['error'])
        self.assertEqual((self.granted(), [self.ran(p) for p in ('crash', 'fox', 'owl', 'hen')]), (2, [2, 1, 1, 1]))
        self.assertGreater(Store(self.root).receipts('jobs')[-1]['finished'], 0, 'what failed is booked too')
        self.assertNothingLeftOn()

    def test_what_was_finished_before_a_crash_is_brought_home_not_made_again(self):
        self.plan(G4='ok', download_s=1.5)  # longer than a machine may be silent
        jobs = [self.submit('fox', options={'seconds': 1.5}), self.submit('owl'), self.submit('crash')]
        self.run_line()
        self.assertEqual(self.states(*jobs), ['done', 'done', 'failed'])
        self.assertEqual(([self.ran(p) for p in ('fox', 'owl', 'crash')], self.granted()), ([1, 1, 2], 2))

    def test_a_model_that_falls_over_is_loaded_again_on_the_same_machine(self):
        big, fox = self.submit('too big'), self.submit('fox')
        self.run_line()
        self.assertEqual(self.states(big, fox), ['failed', 'done'])
        self.assertEqual((self.granted(), sum(row == 'setup' for row in self.rows('ran.log'))), (1, 2))

    def test_a_job_that_cannot_be_sent_does_not_hold_up_the_line(self):
        source = self.base / 'big.txt'
        source.write_text('x' * 200_000)
        self.plan(G4='ok', upload_max=100_000)
        big, fox = self.submit(inputs=[str(source)]), self.submit('fox')
        self.run_line()
        self.assertEqual(self.states(big, fox), ['failed', 'done'])
        self.assertIn('could not be sent to the machine', self.job(big)['error'])
        self.assertEqual(self.granted(), 1)

    def test_a_folder_that_went_away_does_not_cost_the_result(self):
        job, fox = self.submit(name='owl'), self.submit('fox', name='fox')
        self.out.rmdir()
        self.out.write_text('a file where the folder was')
        self.run_line()
        self.assertEqual(self.states(job, fox), ['failed', 'failed'])
        said = self.job(job)['error']
        self.assertIn(f'It is made, but could not be saved in {self.out}', said)
        kept = Path(said.split('The files are in ')[1].rstrip('.'))
        self.assertEqual([p.read_text() for p in kept.iterdir()], ['a fox'])
        self.assertEqual(self.ran('a fox'), 1)

    # -- limits ----------------------------------------------------------------------------
    def test_a_model_that_hangs_while_it_loads_does_not_keep_a_machine(self):
        self.models({'give_up_s': 30, 'setup_max_s': 1.5}, pretend={'serve': 'hangs'})
        jobs = [self.submit() for _ in range(2)]
        self.run_line()
        self.assertEqual((self.states(*jobs), self.granted()), (['failed', 'failed'], 2))
        self.assertIn('the model was not ready after', self.job(jobs[1])['error'].lower())
        self.assertNothingLeftOn()

    def test_a_job_that_hangs_is_stopped_and_the_next_one_gets_a_fresh_machine(self):
        self.models({'give_up_s': 30}, pretend={'job_max_s': 1})
        slow, fox = self.submit('slow', options={'seconds': 60.0}), self.submit('fox')
        self.run_line()
        self.assertEqual((self.states(slow, fox), self.granted(), self.ran('slow')), (['failed', 'done'], 2, 1))
        self.assertGreater(self.job(slow)['units'], 0)

    def test_results_come_home_while_the_rest_is_still_being_sent(self):
        self.plan(G4='ok', upload_s=0.3)
        jobs = [self.submit(f'fox {i}') for i in range(8)]
        self.run_line()
        self.assertEqual(self.states(*jobs), ['done'] * 8)
        self.assertLess(self.job(jobs[0])['finished'], self.job(jobs[-1])['sent'])

    def test_an_old_machine_finishes_its_job_and_takes_no_new_one(self):
        self.models({'give_up_s': 30, 'machine_max_s': 3}, pretend={})
        first, second = self.submit('fox', options={'seconds': 3.0}), self.submit('owl')
        self.run_line()
        self.assertEqual((self.states(first, second), self.ran('fox'), self.ran('owl'), self.granted()), (['done', 'done'], 1, 1, 2))
        self.assertNothingLeftOn()


class AloneTests(MakeCase):
    """The machine's own end, when nobody at the other end is left."""

    def worker(self, **config):
        sys.path.insert(0, str(FAKES))
        self.addCleanup(sys.path.remove, str(FAKES))
        import google_side
        self.machine('fleet-x')
        root = '/content/fleet/turn-1'
        code = f'import json, os, shutil, sys\nshutil.copytree({str(self.base / "vm")!r}, {root!r})\nsys.path.insert(0, {root!r})\nimport worker\nworker.PAUSES = (0, 0.1, 0.1)\n' \
               f'worker.main({root!r}, {({"engine": "pretend", "on_colab": True, "beat_s": 0.1, "idle_s": 0.3, "max_s": 60, "grace_s": 0, **config})!r})\n'
        with mock.patch.object(google_side, 'HOME', self.cloud):
            return google_side.start_cell('e1', code)

    def test_a_machine_nobody_talks_to_gives_itself_back_and_takes_no_silence_for_an_answer(self):
        self.plan(G4='ok', unassign_fails=1)
        self.worker()
        self.until(lambda: not self.on() and self.rows('ledger.jsonl'))  # the ledger is written a moment later
        self.assertEqual([row['why'] for row in self.rows('ledger.jsonl')], ['gave itself back'])
        self.assertEqual(len(self.rows('unassign.log')), 2)

    def test_a_model_that_hangs_with_nobody_watching_is_ended_too(self):
        self.worker(serve='hangs', setup_max_s=1)
        self.until(lambda: not self.on() and self.rows('ledger.jsonl'))
        self.assertEqual([row['why'] for row in self.rows('ledger.jsonl')], ['gave itself back'])

    def test_on_this_computer_it_ends_when_its_runner_is_gone(self):
        room = self.base / 'here'
        room.mkdir()
        settings = room / 'config.json'
        settings.write_text(json.dumps({'engine': 'pretend', 'on_colab': False, 'beat_s': 0.1, 'idle_s': 600, 'max_s': 600}))
        child = subprocess.Popen([sys.executable, str(self.base / 'vm' / 'worker.py'), str(room), str(settings)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(child.kill)
        self.assertIn('hello', child.stdout.readline())
        child.stdout.close()  # whoever started it is gone
        self.assertEqual(child.wait(10), 1)


if __name__ == '__main__':
    unittest.main()
