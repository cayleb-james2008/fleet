"""Models that bring a script of their own: how the script is run, and a batch of questions."""
import hashlib
import http.server
import json
import sys
import tarfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_case import VM, ScriptCase  # noqa: E402

sys.path.insert(0, str(VM))

if sys.platform != 'win32':
    import engine_script  # noqa: E402
    import script_llm  # noqa: E402
    import worker  # noqa: E402


@unittest.skipIf(sys.platform == 'win32', 'fleet make needs Linux or macOS')
class EngineTests(ScriptCase):
    def engine(self, script, **config):
        (self.root / 'host.py').write_text((VM / 'host.py').read_text())
        (self.root / 'script_echo.py').write_text(script)
        with mock.patch('builtins.print'):
            one = engine_script.Engine(worker.Worker(self.root, {'script': 'echo', 'python_path': sys.executable, 'keep': str(self.root / 'keep'), **config}))
        one.worker.emit = lambda *a, **k: None
        self.addCleanup(one.close)
        return one

    def job(self, engine, prompt):
        for folder in ('in', 'out'):
            (self.root / folder).mkdir(exist_ok=True)
        return engine.run({'prompt': prompt}, self.root / 'in', self.root / 'out')

    def test_a_script_loads_once_and_one_bad_job_does_not_end_it(self):
        engine = self.engine('loads = 0\ndef load(config):\n    global loads\n    loads += 1\n    print("noise from the model")\n'
                             'def make(job, files, out):\n    print("more noise")\n    if job["prompt"] == "bad": raise ValueError("no such voice")\n'
                             '    return {"loads": loads, "said": job["prompt"]}\n')
        engine.setup()
        self.assertEqual(self.job(engine, 'one'), {'loads': 1, 'said': 'one'})
        with self.assertRaisesRegex(RuntimeError, 'no such voice'):
            self.job(engine, 'bad')
        self.assertEqual(self.job(engine, 'two'), {'loads': 1, 'said': 'two'})
        self.assertIn('noise from the model', engine.worker.tail())

    def test_a_script_that_dies_says_why(self):
        with self.assertRaisesRegex(RuntimeError, 'out of memory'):
            self.engine('def load(config): raise RuntimeError("out of memory")').setup()
        with self.assertRaisesRegex(RuntimeError, 'last words'):
            self.engine('import os, sys\ndef load(config):\n    print("last words", flush=True)\n    os._exit(3)').setup()

    def test_an_environment_is_kept_until_its_recipe_changes(self):
        for command, runs in (('echo x >> count', 1), ('echo x >> count', 1), ('echo y >> count', 2)):
            engine = self.engine('def load(config): pass', before=[command])
            engine.setup()
            self.assertEqual(len((self.root / 'keep/count').read_text().split()), runs)

    def test_a_script_that_was_killed_is_loaded_again(self):
        engine = self.engine('import os\nloads = 0\ndef load(config):\n    print("loading")\ndef make(job, files, out):\n'
                             '    if job["prompt"] == "too big": os._exit(137)\n    return {"said": job["prompt"]}\n')
        engine.setup()
        with self.assertRaisesRegex(RuntimeError, 'the model ended, mostly for lack of memory'):
            self.job(engine, 'too big')
        self.assertFalse(engine.alive())
        engine.start()
        self.assertEqual(self.job(engine, 'fox'), {'said': 'fox'})


@unittest.skipIf(sys.platform == 'win32', 'fleet make needs Linux or macOS')
class BatchTests(ScriptCase):
    def model_that_says(self, answer):
        asked = []

        class Model(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                asked.append(body)
                text, finish = answer(body['messages'][0]['content'], len(asked))
                blob = json.dumps({'choices': [{'message': {'content': text}, 'finish_reason': finish}]}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(blob)

            def log_message(self, *args):
                pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Model)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def needs_name(value, schema):
            if 'name' not in value:
                raise ValueError('name is missing')
        for name, value in (('address', f'http://127.0.0.1:{server.server_port}'), ('settings', {'at_once': 4, 'ask': {'min_p': 0.1}}), ('validate', needs_name)):
            patch = mock.patch.object(script_llm, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        return asked

    def batch(self, prompt, files=None, **options):
        out = self.root / 'answers'
        out.mkdir()
        paths = []
        for name, text in (files or {}).items():
            paths.append(self.root / name)
            paths[-1].write_text(text)
        said = script_llm.make({'prompt': prompt, 'options': {'effort': 'low', 'max_tokens': 50, 'temperature': 1.0, 'seed': 5, 'schema': '', **options}}, paths, out)
        made, = out.iterdir()
        return said, made

    def test_every_row_is_a_question_and_answers_keep_their_order(self):
        asked = self.model_that_says(lambda text, n: ('' if 'hopeless' in text else text.upper(), 'length' if 'hopeless' in text else 'stop'))
        said, made = self.batch('Name it.', {'1.jsonl': '{"id": 1, "prompt": "fox"}\n{"id": 2, "prompt": "hopeless"}\n', '2.csv': 'kind,hue\nowl,red\n', '3.txt': 'a whole\nstory'})
        rows = [json.loads(line) for line in made.read_text().splitlines()]
        self.assertEqual(said, {'questions': 4, 'unanswered': 1})
        self.assertEqual((rows[0]['id'], rows[0]['answer']), (1, 'NAME IT.\n\nFOX'))
        self.assertEqual((rows[1]['answer'], rows[1]['error']), (None, 'no answer within 50 tokens; raise max_tokens or lower effort'))
        self.assertEqual(len(asked), 4, 'running out of room again would only cost three times as much')
        self.assertEqual((rows[2]['kind'], rows[3]['file'], rows[3]['answer']), ('owl', '3.txt', 'NAME IT.\n\nA WHOLE\nSTORY'))
        self.assertEqual({(a['reasoning_effort'], a['min_p'], a['max_tokens']) for a in asked}, {('low', 0.1, 50)})

    def test_a_text_with_line_breaks_in_it_reaches_the_model_as_written(self):
        story = 'first line\n"second" line\u2028third'
        asked = self.model_that_says(lambda text, n: ('ok', 'stop'))
        cell = story.replace('"', '""')
        self.batch('', {'1.jsonl': json.dumps({'prompt': story}, ensure_ascii=False) + '\n', '2.csv': f'prompt,id\r\n"{cell}",1\r\n'})
        self.assertEqual([a['messages'][0]['content'] for a in asked], [story, story])

    def test_an_answer_that_does_not_fit_the_schema_is_asked_again(self):
        asked = self.model_that_says(lambda text, n: ('{"wrong": 1}' if n == 1 else '{"name": "Rook"}', 'stop'))
        _, made = self.batch('A name.', schema='{"type": "object"}')
        self.assertEqual((made.name, json.loads(made.read_text())), ('answer.json', {'name': 'Rook'}))
        self.assertEqual(len(asked), 2)
        self.assertNotEqual(asked[0]['seed'], asked[1]['seed'], 'the same dice would give the same answer')

    def test_a_batch_without_one_answer_fails_with_the_reason(self):
        self.model_that_says(lambda text, n: ('', 'length'))
        (self.root / 'answers').mkdir()
        with self.assertRaisesRegex(RuntimeError, 'no answer within 9 tokens'):
            script_llm.make({'prompt': 'x', 'options': {'effort': 'low', 'max_tokens': 9, 'temperature': 1, 'seed': 1}}, [], self.root / 'answers')

    def test_a_cut_connection_costs_one_try_and_not_the_batch(self):
        def answer(text, n):
            if 'cut' in text and n < 3 or 'dead' in text:
                raise ConnectionResetError  # the server closes the line without a word
            return text.upper(), 'stop'
        self.model_that_says(answer)
        with mock.patch.object(script_llm.time, 'sleep'), mock.patch.object(http.server.ThreadingHTTPServer, 'handle_error'):
            said, made = self.batch('', {'1.jsonl': '"fox"\n"cut"\n{"id": 3, "prompt": "dead"}\n4\n'})
        rows = [json.loads(line) for line in made.read_text().splitlines()]
        self.assertEqual(said, {'questions': 4, 'unanswered': 1})
        self.assertEqual([row['answer'] for row in rows], ['FOX', 'CUT', None, '4'])
        self.assertIn('the model gave no answer', rows[2]['error'])
        self.assertEqual((rows[0]['prompt'], rows[2]['id']), ('fox', 3), 'a plain line is its own prompt')

    def test_a_row_keeps_the_answer_it_came_with(self):
        self.model_that_says(lambda text, n: ('4', 'stop'))
        _, made = self.batch('', {'1.jsonl': '{"prompt": "2+2", "answer": "four"}\n'})
        self.assertEqual(json.loads(made.read_text()), {'prompt': '2+2', 'answer_given': 'four', 'answer': '4'})

    def test_answers_name_the_files_as_the_caller_knows_them(self):
        self.model_that_says(lambda text, n: ('ok', 'stop'))
        paths = [self.root / '01.txt', self.root / '02.txt']
        for path in paths:
            path.write_text('x')
        out = self.root / 'answers'
        out.mkdir()
        script_llm.make({'prompt': '', 'called': ['chapter one.txt', 'chapter two.txt'], 'options': {'effort': 'low', 'max_tokens': 9, 'temperature': 1, 'seed': 1}}, paths, out)
        self.assertEqual([json.loads(line)['file'] for line in (out / 'answers.jsonl').read_text().splitlines()], ['chapter one.txt', 'chapter two.txt'])

    def test_a_server_that_fell_over_is_started_again_once_and_asked_what_is_missing(self):
        fallen, asked = types.SimpleNamespace(poll=lambda: 1), []

        def ask(text, options, seed):
            asked.append(text)
            return {'answer': text} if len(asked) > 2 or text == 'a' else {'answer': None, 'error': 'gone'}
        with mock.patch.object(script_llm, 'server', fallen), mock.patch.object(script_llm, 'ask', ask), mock.patch.object(script_llm, 'load') as load:
            said, made = self.batch('', {'1.jsonl': '"a"\n"b"\n'})
        load.assert_called_once()
        self.assertEqual((said['unanswered'], asked[2:]), (0, ['b']))


@unittest.skipIf(sys.platform == 'win32', 'fleet make needs Linux or macOS')
class LlamaTests(ScriptCase):
    def test_only_the_file_that_was_checked_is_unpacked(self):
        import get_llama
        (self.root / 'llama-b1').mkdir()
        (self.root / 'llama-b1/llama-server').write_text('serves')
        with tarfile.open(self.root / 'llama.tar.gz', 'w:gz') as tar:
            tar.add(self.root / 'llama-b1', arcname='llama-b1')
        digest = hashlib.sha256((self.root / 'llama.tar.gz').read_bytes()).hexdigest()
        with mock.patch.object(get_llama, 'SOURCE', self.root.as_uri()), mock.patch.object(get_llama, 'FILES', {'llama.tar.gz': digest}):
            get_llama.main(self.root / 'llama')
            self.assertEqual((self.root / 'llama/llama-server').read_text(), 'serves')
            get_llama.FILES['llama.tar.gz'] = '0' * 64
            with self.assertRaisesRegex(SystemExit, 'not the file that was checked'):
                get_llama.main(self.root / 'other')
        self.assertFalse((self.root / 'other/llama-server').exists())


if __name__ == '__main__':
    unittest.main()
