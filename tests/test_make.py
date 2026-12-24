"""`fleet make` from the caller's side to the machine and back. Only Google's command and the model itself are stand-ins."""
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_case import MakeCase  # noqa: E402

if sys.platform != 'win32':
    from harness_runtime.make import api, entries  # noqa: E402
    from harness_runtime.make.line import Line  # noqa: E402
    from harness_runtime.make.store import Store  # noqa: E402
    from harness_runtime.make.turns import Turns  # noqa: E402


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

    def test_a_model_that_cannot_start_gets_a_second_machine_and_then_says_why(self):
        for serve, state, machines in (('broken once', 'done', 2), ('broken', 'failed', 4)):
            with self.subTest(serve):
                self.models(pretend={'serve': serve})
                jobs = [self.submit() for _ in range(3)]
                self.run_line()
                self.assertEqual([self.job(j)['state'] for j in jobs], [state] * 3)
                self.assertEqual(self.granted(), machines)
                self.assertNothingLeftOn()
        self.assertIn('no such model', self.job(jobs[0])['error'])
        self.assertIn('the 2nd machine in a row', self.job(jobs[0])['error'])

    def test_files_and_answers_keep_the_order_and_the_names_they_came_with(self):
        sources = []
        for i in range(12):
            sources.append(self.base / f'chapter {i}.txt')
            sources[-1].write_text(str(i))
        self.models(pretend={'inputs': [0, 20]})
        job = self.submit(inputs=[str(p) for p in sources], options={'count': 1})
        self.run_line()
        seen = Path(self.job(job)['files'][0]).read_text().splitlines()[1:]
        self.assertEqual([line.split(':')[1] for line in seen], [str(i) for i in range(12)])
        self.assertEqual(self.job(job)['called'][:2], ['chapter 0.txt', 'chapter 1.txt'])


class FallbackTests(MakeCase):
    def test_a_smaller_card_is_used_when_the_big_one_is_taken_and_the_model_fits(self):
        self.plan(G4='busy', A100='refused', L4='ok', T4='ok')
        job = self.submit()
        self.run_line()
        done = self.job(job)
        self.assertEqual((done['state'], done['gpu'].split()[0]), ('done', 'L4'))
        self.assertEqual(done['how'], 'G4: none free. A100: not available to this account. So pretend ran on L4.')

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
        self.assertEqual(self.job(job)['how'], 'G4: none free. A100: none free. L4: none free. So pretend ran on H100.')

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
        self.assertTrue(done['how'].endswith('So pretend ran on this computer.'))

    def hand_on(self, *models):
        """Work the lines one after the other, as their own runners would."""
        with mock.patch.object(api, 'start_runner') as start:
            for model in models:
                self.run_line(model)
        return [call.args[1] for call in start.call_args_list]

    def test_a_job_that_names_no_model_goes_on_to_the_next_best_when_no_card_is_free(self):
        self.models(best={'vram_gb': 60, 'license': 'GPL'}, twin={'vram_gb': 60}, small={'vram_gb': 14}, tiny={'vram_gb': 12})
        self.plan(T4='ok')
        free, named = self.submit(options={'seed': 7}), self.submit(model='best')
        self.assertEqual([other['model'] for other in free['others']], ['small'], 'the others have no other cards to hope for')
        self.assertEqual(set(self.hand_on('best')), {'small'})
        moved = api.report(self.job(free))
        self.assertEqual((moved['model'], moved['state'], moved['license']), ('small', 'waiting', 'MIT'))
        self.assertEqual(moved['how'], 'No machine for best (G4: none free; H100: none free; This computer cannot run this model).')
        self.hand_on('small')
        done = api.report(self.job(free))
        self.assertEqual((done['state'], done['model'], done['gpu'].split()[0], done['seed']), ('done', 'small', 'T4', 7))
        self.assertTrue(done['how'].endswith('L4: none free. So small ran on T4.'), done['how'])
        self.assertEqual((self.job(named)['model'], self.job(named)['state']), ('best', 'waiting'), 'who names a model waits for it')
        self.assertNothingLeftOn()

    def test_a_model_that_cannot_do_the_job_is_no_next_best(self):
        self.models(best={'vram_gb': 60}, no_files={'vram_gb': 14, 'inputs': [0, 0]}, no_seed={'vram_gb': 14, 'options': {}}, here={'gpus': [], 'local': {'ram_gb': 1}})
        self.plan()
        source = self.base / 'a.txt'
        source.write_text('x')
        job = self.submit(inputs=[str(source)], options={'seed': 7})
        self.assertEqual([other['model'] for other in job['others']], ['here'])
        self.assertEqual(self.hand_on('best', 'here'), ['here'])
        self.assertEqual((self.job(job)['state'], self.job(job)['where']), ('done', 'this computer'))

    def test_trouble_that_would_stop_any_model_moves_no_job_to_a_weaker_one(self):
        cards = {'G4': 'ok', 'T4': 'ok'}
        for trouble, plan in (('not signed in', {'signed_in': False}), ('offline', {}), ("the owner's own notebook", {'limit': 1})):
            with self.subTest(trouble):
                self.models({'give_up_s': 0}, best={'vram_gb': 60}, small={'vram_gb': 14}, here={'gpus': [], 'local': {'ram_gb': 1}})
                self.plan(**cards, **plan)
                if 'limit' in plan:
                    self.machine('opened in a browser', by='the owner', gpu='T4', endpoint='mine')
                self.network(trouble != 'offline')
                job = self.submit()
                self.assertEqual([other['model'] for other in job['others']], ['small', 'here'])
                self.hand_on('best')
                self.assertEqual((self.job(job)['model'], self.job(job)['others']), ('here', []), 'this computer needs none of that')
                self.models({'give_up_s': 0}, best={'vram_gb': 60}, small={'vram_gb': 14})
                kept = self.submit()
                self.hand_on('best')
                self.assertEqual((self.job(kept)['model'], self.job(kept)['state']), ('best', 'waiting'))
                self.network(True)

    def test_a_model_taken_off_the_list_meanwhile_is_passed_over(self):
        self.models({'give_up_s': 0}, best={'vram_gb': 60}, small={'vram_gb': 20}, tiny={'vram_gb': 14})
        self.plan()
        job, real = self.submit(), entries.load
        without = lambda root: {**real(root), 'models': {k: v for k, v in real(root)['models'].items() if k != 'small'}}  # noqa: E731
        line = Line(self.root, 'best')
        with mock.patch.object(entries, 'load', without), mock.patch.object(api, 'start_runner'):
            line.run()
        self.assertEqual(self.job(job)['model'], 'tiny')

    def test_a_stop_catches_a_job_on_its_way_to_the_next_model(self):
        self.models(best={'vram_gb': 60}, small={'vram_gb': 14})
        self.plan(T4='ok')
        job, real, stopping = self.submit(), Store.save, []

        def save(store, one):
            if one['model'] == 'small' and not stopping:
                stopping.append(threading.Thread(target=api.stop, args=(self.root,)))
                stopping[0].start()
                time.sleep(0.5)  # a stop without a lock would be through by now, and this would put the job back in line
            return real(store, one)
        with mock.patch.object(Store, 'save', save), mock.patch.object(api, 'STOP_S', 2):
            self.hand_on('best')
            stopping[0].join()
        self.assertEqual((self.job(job)['state'], self.job(job)['error']), ('failed', 'Stopped before it ran.'))
        self.assertEqual(self.granted(), 0)

    def test_text_in_another_alphabet_does_not_go_to_a_voice_that_only_knows_english(self):
        self.models(best={'vram_gb': 60}, plain={'vram_gb': 14, 'english_only': True})
        for prompt, others in (('The gate is open: 5 °C!', ['plain']), ('門は開いている。', []), ('Das Tor ist geöffnet.', [])):
            self.assertEqual([other['model'] for other in self.submit(prompt)['others']], others, prompt)

    def test_a_job_does_not_move_on_while_a_machine_it_can_use_is_on(self):
        self.models({'give_up_s': 0}, best={'vram_gb': 60}, small={'vram_gb': 14})
        self.plan(limit=1)
        for gpu, model in (('G4', 'best'), ('T4', 'small')):
            with self.subTest(gpu):
                self.machine('m1', gpu=gpu)
                Turns(Store(self.root), 'pretend').hold(name='m1', endpoint='e1', gpu=gpu)
                job = self.submit()
                self.hand_on('best')
                self.assertEqual(self.job(job)['model'], model)

    def test_a_job_that_has_to_wait_is_told_what_could_do_it_here(self):
        self.models({'give_up_s': 0}, pretend={}, small={'gpus': [], 'local': {'ram_gb': 1}})
        self.plan()
        job = self.submit(model='pretend')
        self.run_line()
        self.assertIn('This computer cannot run this model, but it can run small. ', self.job(job)['note'])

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


if __name__ == '__main__':
    unittest.main()
