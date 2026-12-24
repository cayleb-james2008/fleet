"""`fleet make` from the caller's side to the machine and back. Only Google's command and the model itself are stand-ins."""
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_case import ROOT, MakeCase  # noqa: E402

if sys.platform != 'win32':
    from harness_runtime.make import api, entries, machines  # noqa: E402
    from harness_runtime.make.colab import Colab  # noqa: E402
    from harness_runtime.make.store import Store  # noqa: E402

class WorkTests(MakeCase):
    def test_a_job_comes_back_as_files_with_a_receipt(self):
        source = self.base / 'style.TXT'
        source.write_text('blue')
        job = self.submit(inputs=[str(source)], name='fox', options={'count': 2})
        source.write_text('changed after it was handed in')
        self.run_line()
        done = self.job(job)
        self.assertEqual(done['state'], 'done', done)
        self.assertEqual([Path(p).name for p in done['files']], ['fox-1.txt', 'fox-2.txt'])
        self.assertEqual(Path(done['files'][0]).read_text(), 'a fox\n1.txt:blue')
        said = api.report(done)
        self.assertEqual((said['model'], said['where'], said['state']), ('pretend', 'Google Colab', 'done'))
        self.assertIn('RTX PRO 6000', said['gpu'])
        self.assertGreater(said['units'], 0)
        self.assertGreater(said['seconds']['total'], 0)
        self.assertNothingLeftOn()
        machine = Store(self.root).receipts('machines')[0]
        self.assertEqual((machine['gpu'], machine['jobs'], machine['rate_per_hour'], machine['confirmed_gone']), ('G4', 1, 9.0, True))

    def test_jobs_of_one_type_share_one_machine_and_load_the_model_once(self):
        jobs = [self.submit(f'fox {i}', name='fox') for i in range(4)]
        self.run_line()
        self.assertEqual([self.job(j)['state'] for j in jobs], ['done'] * 4)
        self.assertEqual(len(self.calls('new')), 1)
        self.assertEqual(len(self.calls('stop')), 1)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ['fox.txt', 'fox_2.txt', 'fox_3.txt', 'fox_4.txt'], 'nothing is overwritten')
        rows = Store(self.root).receipts('jobs')
        self.assertEqual([r['first_on_machine'] for r in rows], [True, False, False, False])
        bill = Store(self.root).receipts('machines')[0]['units']
        self.assertLessEqual(sum(r['units'] for r in rows), bill + 0.01)

    def test_a_job_that_arrives_while_the_machine_works_uses_the_same_machine(self):
        first = self.submit(options={'seconds': 1.5})
        runner = threading.Thread(target=self.run_line)
        runner.start()
        time.sleep(1.2)
        second = self.submit('late fox')
        runner.join(30)
        self.assertEqual([self.job(first)['state'], self.job(second)['state']], ['done', 'done'])
        self.assertEqual(len(self.calls('new')), 1)
        self.assertNothingLeftOn()

    def test_one_bad_job_does_not_take_the_others_down(self):
        bad, good = self.submit('please fail'), self.submit('fox')
        self.run_line()
        self.assertEqual(self.job(good)['state'], 'done')
        self.assertEqual(self.job(bad)['state'], 'failed')
        self.assertIn('asked for a failure', self.job(bad)['error'])
        self.assertNothingLeftOn()

    def test_a_model_that_cannot_start_says_why_and_stops_the_machine(self):
        self.models(pretend={'serve': 'broken'})
        job = self.submit()
        self.run_line()
        self.assertEqual(self.job(job)['state'], 'failed')
        self.assertIn('no such model', self.job(job)['error'])
        self.assertNothingLeftOn()


class FallbackTests(MakeCase):
    def test_a_smaller_card_is_used_when_the_big_one_is_taken_and_the_model_fits(self):
        self.plan(G4='busy', A100='refused', L4='ok', T4='ok')
        job = self.submit()
        self.run_line()
        done = self.job(job)
        self.assertEqual((done['state'], done['gpu'].split()[0]), ('done', 'L4'))
        self.assertEqual(done['how'], 'G4: none free. A100: not available to this account. So it ran on L4.')

    def test_a_card_the_model_does_not_fit_on_is_never_asked_for(self):
        self.models(pretend={'vram_gb': 60})
        self.plan(G4='busy', A100='ok', L4='ok')
        job = self.submit()
        self.run_line()
        self.assertEqual({c[c.index('--gpu') + 1] for c in self.calls('new')}, {'G4', 'H100'})
        self.assertEqual(self.job(job)['state'], 'waiting')

    def test_the_dearest_card_is_asked_for_last(self):
        self.plan(H100='ok')
        job = self.submit()
        self.run_line()
        self.assertEqual(self.job(job)['how'], 'G4: none free. A100: none free. L4: none free. So it ran on H100.')

    def test_a_card_smaller_than_its_name_is_given_back(self):
        self.models(pretend={'vram_gb': 60, 'gpus': ['A100']})
        with mock.patch.dict(entries.GPUS, {'A100': 80}):
            self.plan(A100='ok')
            job = self.submit()
            self.run_line()
        self.assertIn('got a 40 GB card, this model needs 60', self.job(job)['note'])
        self.assertNothingLeftOn()

    def test_this_computer_steps_in_when_google_has_nothing(self):
        self.models(pretend={'local': {'ram_gb': 1}})
        self.plan()
        job = self.submit()
        self.run_line()
        done = self.job(job)
        self.assertEqual((done['state'], done['where'], done['units']), ('done', 'this computer', 0))
        self.assertTrue(done['how'].endswith('So it ran on this computer.'))

    def test_a_job_with_nowhere_to_go_keeps_its_place_and_runs_later(self):
        self.models(pretend={'local': {'ram_gb': 10 ** 6}})
        self.plan(G4='busy')
        job = self.submit()
        self.run_line()
        held = self.job(job)
        self.assertEqual(held['state'], 'waiting')
        self.assertIn('In line. G4: none free.', held['note'])
        self.assertIn('the job needs 1000000', held['note'])
        self.plan(G4='ok')
        self.run_line()
        self.assertEqual(self.job(job)['state'], 'done')

    def test_asking_after_a_job_wakes_a_line_that_gave_up(self):
        self.plan()
        job = self.submit()
        self.run_line()
        self.assertIn('Stopped asking for now', self.job(job)['note'])
        self.plan(G4='ok')
        with mock.patch.object(api, 'start_runner') as start:
            for _ in range(3):
                api.wait(self.root, job['id'], 0)
            start.assert_called_once_with(self.root, 'pretend')
        self.run_line()
        self.assertEqual(api.wait(self.root, job['id'], 0)['state'], 'done')

    def test_lines_share_one_answer_about_a_card_that_is_taken(self):
        self.models({'retry_s': 30, 'give_up_s': 0}, pretend={}, other={})
        self.plan()
        for model in ('pretend', 'other'):
            job = self.submit(model=model)
            self.run_line(model)
            self.assertIn('G4: none free. A100: none free. L4: none free. H100: none free.', self.job(job)['note'])
        self.assertEqual([c[c.index('--gpu') + 1] for c in self.calls('new')], ['G4', 'A100', 'L4', 'H100'])

    def test_a_second_runner_leaves_when_one_has_the_line(self):
        self.models({'retry_s': 2, 'give_up_s': 1}, pretend={'gpus': ['G4']})
        self.plan()
        self.submit()
        first = threading.Thread(target=self.run_line)
        first.start()
        self.addCleanup(first.join)
        while not Store(self.root).is_open('pretend'):
            time.sleep(0.01)
        began = time.time()
        self.run_line()
        self.assertLess(time.time() - began, 1)

    def test_a_missing_sign_in_is_said_in_words_the_owner_can_act_on(self):
        self.plan(signed_in=False)
        job = self.submit()
        self.run_line()
        self.assertIn('fleet make signin', self.job(job)['note'])
        self.assertEqual(self.job(job)['state'], 'waiting')


class CrashTests(MakeCase):
    def start_real_runner(self):
        code = ('import sys; sys.path[:0] = [%r]\nfrom pathlib import Path\nfrom harness_runtime.make import machines\nmachines.VM = Path(%r)\n'
                'from harness_runtime.make.line import Line\nLine(%r, "pretend").run()') % (str(ROOT), str(self.base / 'vm'), str(self.root))
        return subprocess.Popen([sys.executable, '-c', code], start_new_session=True)

    def wait_for(self, job, state, seconds=20):
        until = time.time() + seconds
        while time.time() < until:
            if self.job(job)['state'] == state:
                return
            time.sleep(0.05)
        self.fail(f'{self.job(job)} never became {state}')

    def test_a_killed_runner_leaves_no_machine_behind_and_the_job_still_finishes(self):
        job = self.submit(options={'seconds': 2.0})
        runner = self.start_real_runner()
        self.wait_for(job, 'running')
        runner.kill()
        runner.wait()
        self.assertEqual(len(json.loads((self.cloud / 'state.json').read_text())), 1, 'the machine is orphaned at this point')
        self.assertEqual(api.overview(self.root)['machines'][0]['runner'], 'gone: run fleet make stop')
        self.run_line()
        self.assertEqual(self.job(job)['state'], 'done')
        self.assertNothingLeftOn()

    def test_a_polite_kill_shuts_the_machine_down_on_the_way_out(self):
        job = self.submit(options={'seconds': 5.0})
        runner = self.start_real_runner()
        self.wait_for(job, 'running')
        runner.terminate()
        runner.wait(20)
        self.assertNothingLeftOn()
        self.assertEqual(self.job(job)['state'], 'waiting')

    def test_a_dropped_connection_does_not_lose_the_work(self):
        real, dropped = Colab.stream, []

        def fragile(colab, name, script, log):
            child = real(colab, name, script, log)
            threading.Timer(1.0, lambda: (dropped.append(1), child.kill())).start()
            return child
        job = self.submit(options={'seconds': 2.5})
        with mock.patch.object(Colab, 'stream', fragile):
            self.run_line()
        self.assertTrue(dropped)
        self.assertEqual(self.job(job)['state'], 'done')
        self.assertEqual(len(self.calls('new')), 1)
        self.assertNothingLeftOn()

    def test_a_machine_that_vanishes_puts_the_job_back_once_then_gives_up(self):
        real = Colab.stream

        def doomed(colab, name, script, log):
            child = real(colab, name, script, log)
            threading.Timer(1.0, lambda: colab.call('stop', '-s', name)).start()
            return child
        job = self.submit(options={'seconds': 30.0})
        with mock.patch.object(Colab, 'stream', doomed):
            self.run_line()
        self.assertEqual(self.job(job)['state'], 'failed')
        self.assertIn('the machine went away, twice', self.job(job)['error'])
        self.assertEqual(len(self.calls('new')), 2)

    def test_stop_shuts_everything_this_tool_started_and_nothing_else(self):
        running, waiting = self.submit(options={'seconds': 30.0}), None
        runner = self.start_real_runner()
        self.wait_for(running, 'running')
        doc = json.loads((self.cloud / 'state.json').read_text())
        doc['my-notebook'] = {'gpu': 'T4', 'endpoint': 'mine', 'pid': 0}
        (self.cloud / 'state.json').write_text(json.dumps(doc))
        api.stop(self.root)
        runner.wait(20)
        self.assertEqual(self.job(running)['error'], 'Stopped while it was running.')
        self.assertEqual(list(json.loads((self.cloud / 'state.json').read_text())), ['my-notebook'])

    def test_a_machine_nobody_talks_to_gives_itself_back(self):
        sys.path.insert(0, str(machines.VM))
        self.addCleanup(sys.path.remove, str(machines.VM))
        import worker
        config = {'engine': 'pretend', 'idle_s': 0.1, 'max_s': 60, 'on_colab': True, 'grace_s': 0}
        with mock.patch.object(worker, 'release') as release, mock.patch('builtins.print'):
            worker.main(self.base / 'lonely', config)
        release.assert_called_once()


if __name__ == '__main__':
    unittest.main()
