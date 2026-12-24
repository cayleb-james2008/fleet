"""How `fleet make` is asked for things: the agent tool over the real server, wrong calls, which model a job goes to, and the numbers."""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_case import ROOT, MakeCase  # noqa: E402

if sys.platform != 'win32':
    from harness_runtime.make import api, entries, measured  # noqa: E402
    from harness_runtime.make.colab import Colab, ColabError, clean  # noqa: E402
    from harness_runtime.make.store import Store, place  # noqa: E402


class CallerTests(MakeCase):
    def test_wrong_calls_are_refused_with_the_right_ones_named(self):
        for kw, words in (({'inputs': ['/no/such/file']}, 'not found'), ({'options': {'sede': 1}}, 'Options: count=1'),
                          ({'options': {'seed': 'x'}}, 'must be a whole number'), ({'options': {'count': 1.5}}, 'must be a whole number'), ({'model': 'nope'}, 'Models: '), ({'name': '../x'}, 'name may only'),
                          ({'prompt': ' '}, 'needs a prompt')):
            with self.subTest(kw), self.assertRaisesRegex(ValueError, words):
                self.submit(**kw)

    def test_agent_tool_end_to_end_over_the_real_server(self):
        code = ('import sys; sys.path[:0] = [%r]\nfrom pathlib import Path\nfrom harness_runtime.make import api, machines, tool\ntool.WAIT_S = 0.5\n'
                'machines.VM = Path(%r)\nimport threading\nfrom harness_runtime.make.line import Line\nimport signal; signal.signal = lambda *a: None\n'
                'api.start_runner = lambda root, model: threading.Thread(target=Line(root, model).run).start()\n'
                'from harness_runtime.mcp_server import serve\nserve(Path(%r))') % (str(ROOT), str(self.base / 'vm'), str(self.root))
        server = subprocess.Popen([sys.executable, '-c', code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                  env={**os.environ, 'HARNESS_RESEARCH_DISABLED': '1'})
        self.addCleanup(server.stdout.close)
        self.addCleanup(server.stdin.close)
        self.addCleanup(server.kill)

        def ask(number, args, name='make'):
            server.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': number, 'method': 'tools/call', 'params': {'name': name, 'arguments': args}}) + '\n')
            server.stdin.flush()

        def answer():
            doc = json.loads(server.stdout.readline())
            return doc['id'], json.loads(doc['result']['content'][0]['text']) if not doc['result']['isError'] else doc['result']['content'][0]['text']
        ask(1, {'type': 'picture', 'prompt': 'a fox', 'out': str(self.out), 'name': 'fox', 'options': {'seconds': 1.0}})
        ask(2, {}, 'lessons_list')
        self.assertEqual(answer()[0], 2, 'a waiting picture must not hold up other tools')
        first = answer()[1]
        self.assertIn(first['state'], ('waiting', 'running'))
        self.assertIn(first['job'], first['next'])
        for number in range(3, 60):
            ask(number, {'job': first['job']})
            said = answer()[1]
            if said['state'] == 'done':
                break
        self.assertEqual(said['files'], [str(self.out / 'fox.txt')])
        ask(99, {'type': 'picture', 'prompt': 'a fox', 'out': 'here'})
        self.assertEqual(answer()[1], 'use full paths, not here')
        ask(100, {})
        self.assertIn('picture', answer()[1]['makes'])

    def test_the_owner_signs_in_at_a_terminal_and_a_stale_code_is_no_dead_end(self):
        import pty
        self.plan(CPU='ok', signed_in=False, code='fresh')
        self.models(pretend={'accept': 'https://example.com/license'})
        opened = self.base / 'opened'
        browser = self.base / 'browser'
        browser.write_text(f'#!/bin/sh\necho "$1" >> {opened}\n')
        browser.chmod(0o755)
        ours, theirs = pty.openpty()
        self.addCleanup(os.close, ours)
        child = subprocess.Popen([sys.executable, str(ROOT / 'harness.py'), '--state', str(self.root), 'make', 'signin'], stdin=theirs, stdout=theirs,
                                 stderr=theirs, env={**os.environ, 'BROWSER': f'{browser} %s'}, start_new_session=True)
        self.addCleanup(child.kill)
        os.close(theirs)
        said = ''
        for until, typed in (('Press Enter', ''), ('Code: ', 'stale'), ('invalid_grant', ''), ('Code: ', 'fresh'), ('signed in.', None), ('Press Enter to open that page', 's')):
            while until not in said:
                said += os.read(ours, 4096).decode()
            said = said.split(until, 1)[1]
            if typed is not None:
                os.write(ours, f'{typed}\n'.encode())
        # The shipped models ask for their licenses too; this owner has agreed to all of them.
        while 'All set' not in said:
            said += os.read(ours, 4096).decode()
            if 'Press Enter to open that page' in said:
                said = said.split('Press Enter to open that page', 1)[1]
                os.write(ours, b's\n')
        self.assertEqual(child.wait(10), 0)
        self.assertEqual(opened.read_text().split(), ['https://accounts.google.com/o/oauth2/auth?x=1'] * 2)

    def test_tokens_never_reach_a_message(self):
        with self.assertRaises(ColabError) as caught, mock.patch.object(time, 'sleep'):
            colab = Colab(self.root / 'make')
            colab.new('fleet-x', 'G4')
            colab.download('fleet-x', 'content/none', self.base / 'x')
        self.assertNotIn('SECRET123', str(caught.exception))
        self.assertIn('[hidden]', clean('?colab-runtime-proxy-token=abc.def-1&x=1'))

    def test_numbers_come_only_from_finished_colab_jobs(self):
        for i in range(3):
            self.submit(f'fox {i}')
        self.submit('fail')
        self.run_line()
        row, = measured.numbers(self.root, month_units=1000)
        self.assertEqual((row['type'], row['gpu'], row['results'], row['units_per_hour']), ('picture', 'G4', 3, 9.0))
        self.assertGreater(row['startup_s'], 0)


class HandInTests(MakeCase):
    """What is wrong with a job is said when it is handed in: past that point it costs a machine to find out."""

    def file(self, name, content):
        path = self.base / name
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return str(path)

    def test_files_the_model_cannot_read_are_refused(self):
        self.models(picture={'inputs': [0, 3], 'files': 'picture'}, text={'type': 'text', 'inputs': [0, 3], 'files': 'text', 'needs_prompt': False},
                    voice={'type': 'voice', 'inputs': [0, 1], 'files': 'sound'})
        for model, name, content, words in (
                ('picture', 'empty.png', '', 'is empty'), ('picture', 'page.png', '<html>404</html>', 'is not a picture file'),
                ('voice', 'fox.png', b'\x89PNG\r\n\x1a\n0000IHDR', 'is not a sound file'), ('text', 'scan.txt', b'\xff\xfe\x00', 'not a text file in UTF-8'),
                ('text', 'rows.jsonl', '{"id": 1}\n{"id": 2\n', 'line 2 is not JSON'), ('text', 'rows.csv', 'only,names\n', 'at least one row')):
            with self.subTest(name), self.assertRaisesRegex(ValueError, words):
                self.submit(model=model, inputs=[self.file(name, content)])
        for model, name, content in (('picture', 'a.webp', b'RIFF0000WEBPVP8 '), ('voice', 'a.wav', b'RIFF0000WAVEfmt '), ('voice', 'a.mp3', b'\xff\xfb\x90d000'),
                                     ('text', 'a.jsonl', '\ufeff{"id": 1}\n\n"plain"\n'), ('text', 'a.csv', 'q\n"two\nlines"\n')):
            with self.subTest(name):
                self.assertEqual(self.submit(model=model, inputs=[self.file(name, content)])['state'], 'waiting')
        with self.assertRaisesRegex(ValueError, 'text needs a prompt'):
            self.submit('', model='text')
        self.assertEqual(self.submit('', model='text', inputs=[self.file('b.jsonl', '{"id": 1}')])['prompt'], '')

    def test_options_are_checked_and_brought_into_shape(self):
        self.models(pretend={'options': {'seed': 1, 'strength': 1.0, 'schema': '', 'words': '', 'fast': False}, 'json': ['schema']})
        for given, words in (({'seed': 2 ** 32}, 'between -1 and 4294967295'), ({'strength': 'nan'}, 'must be a number'), ({'seed': 10 ** 400}, 'whole number'),
                             ({'schema': '{"type"'}, 'not valid JSON'), ({'schema': '[1]'}, 'must be a JSON object'), ({'words': ['a']}, 'must be text')):
            with self.subTest(given), self.assertRaisesRegex(ValueError, words):
                self.submit(options=given)
        said = self.submit(options={'seed': None, 'strength': 2, 'schema': {'type': 'object'}, 'fast': 'yes'})['options']
        self.assertEqual(said, {'seed': 1, 'strength': 2.0, 'schema': '{"type": "object"}', 'words': '', 'fast': True})

    def test_the_folder_and_the_name_have_to_work(self):
        for out, words in ((self.base / 'fox.png', 'not a file'), (Path(self.file('taken', 'x')), 'nothing can be saved'), (Path('/proc/fox'), 'nothing can be saved')):
            with self.subTest(out), mock.patch.object(api, 'start_runner'), self.assertRaisesRegex(ValueError, words):
                api.submit(self.root, 'picture', 'a fox', out=str(out))
        self.assertEqual(self.submit(name='fox.png')['name'], 'fox', 'the ending comes from what is made')
        self.assertEqual(self.submit(name='Dr. Fox v1.5')['name'], 'Dr. Fox v1.5')
        with self.assertRaisesRegex(ValueError, 'half of an emoji'):
            self.submit('a fox \ud83e')

    def test_jobs_run_in_the_order_they_were_handed_in(self):
        jobs = [self.submit(f'fox {i}')['id'] for i in range(20)]
        self.assertEqual([j['id'] for j in Store(self.root).live()], jobs)

    def test_finished_jobs_do_not_slow_a_line_down(self):
        done = self.submit()
        self.run_line()
        waiting, store = self.submit(), Store(self.root)
        with mock.patch.object(store, 'load', wraps=store.load) as load:
            self.assertEqual([j['id'] for j in store.live()], [waiting['id']])
        load.assert_called_once()
        self.assertEqual(self.job(done)['state'], 'done')


class ChoiceTests(MakeCase):
    BOOK = {'defaults': {'music': ['band', 'singer'], 'picture': ['editor', 'painter']},
            'models': {'band': {'type': 'music', 'options': {'seconds': 30.0}}, 'singer': {'type': 'music', 'options': {'seconds': 30.0, 'lyrics': ''}},
                       'editor': {'type': 'picture', 'inputs': [1, 3]}, 'painter': {'type': 'picture', 'inputs': [0, 4]}}}

    def test_the_first_model_that_fits_the_job_is_used(self):
        for kind, files, given, wanted in (('music', 0, [], 'band'), ('music', 0, ['lyrics'], 'singer'), ('music', 0, ['nonsense'], 'band'),
                                           ('picture', 0, [], 'painter'), ('picture', 2, [], 'editor'), ('picture', 4, [], 'painter'), ('picture', 9, [], 'editor')):
            with self.subTest(kind=kind, files=files, given=given):
                self.assertEqual(entries.pick(self.BOOK, kind, files=files, given=given)[0], wanted)

    def test_values_outside_the_models_limits_are_refused_before_a_machine_starts(self):
        self.models(pretend={'options': {'count': 1, 'format': 'mp3', 'seed': -1}, 'limits': {'count': [1, 4]}, 'choices': {'format': ['mp3', 'flac']}})
        for options, words in (({'count': 9}, 'between 1 and 4, not 9'), ({'format': 'wav'}, 'one of mp3, flac, not wav')):
            with self.subTest(options), self.assertRaisesRegex(ValueError, words):
                self.submit(options=options)
        self.assertFalse((self.cloud / 'calls.log').exists())

    def test_text_longer_than_the_model_reads_is_refused(self):
        self.models(pretend={'options': {'lyrics': '', 'seed': 1}, 'longest': 20})
        self.submit('a song', options={'lyrics': 'la la la'})
        with self.assertRaisesRegex(ValueError, 'at most 20 characters of prompt and options together, this is 26'):
            self.submit('a song', options={'lyrics': 'la la la la la la la'})

    def test_a_random_seed_is_written_down_so_a_result_can_be_made_again(self):
        self.models(pretend={'options': {'seed': -1}})
        job = self.submit()
        self.run_line()
        said = api.report(self.job(job))
        self.assertEqual((said['seed'], said['details']), (job['options']['seed'], {'note': 'made it'}))
        seeds = {self.submit()['options']['seed'] for _ in range(5)}
        self.assertEqual(len(seeds), 5)
        self.assertGreaterEqual(min(seeds), 0)
        self.assertEqual(self.submit(options={'seed': 7})['options']['seed'], 7)

    def test_choices_for_an_option_the_model_does_not_have_do_no_harm(self):
        self.models(pretend={'choices': {'format': ['png']}})
        self.assertEqual(self.submit()['state'], 'waiting')

    def test_a_result_keeps_the_number_of_its_line(self):
        made = self.base / 'made'
        made.mkdir()
        for name in ('001.wav', '003.wav', 'voice.flac'):
            (made / name).write_text(name)
        self.assertEqual([Path(p).name for p in place(sorted(made.iterdir()), self.out, 'boss')], ['boss-1.wav', 'boss-3.wav', 'boss-voice.flac'])

    def test_a_lighter_version_has_to_say_how_much_memory_it_needs(self):
        for wrong in ({'vram_gb': 14}, [{'fill': {}}]):
            with self.subTest(wrong), self.assertRaisesRegex(ValueError, "model 'pretend': lighter is a list"):
                self.models(pretend={'lighter': wrong})
                self.submit()

    def test_a_smaller_card_gets_the_lighter_files(self):
        self.models(pretend={'vram_gb': 60, 'fill': {'MODEL': 'full', 'VAE': 'same'}, 'lighter': [{'vram_gb': 20, 'fill': {'MODEL': 'small'}}, {'vram_gb': 14, 'fill': {'MODEL': 'tiny'}}]})
        for plan, card, fill in (({'G4': 'ok'}, 'G4', 'full same'), ({'L4': 'ok'}, 'L4', 'small same'), ({'T4': 'ok'}, 'T4', 'tiny same')):
            with self.subTest(card):
                self.plan(**plan)
                job = self.submit()
                self.run_line()
                done = self.job(job)
                self.assertEqual(done['gpu'].split()[0], card)
                self.assertIn(fill, Path(done['files'][0]).read_text())


if __name__ == '__main__':
    unittest.main()
