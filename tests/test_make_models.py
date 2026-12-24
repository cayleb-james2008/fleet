"""The shipped model list, and the code that runs on the machine as far as it goes without a GPU."""
import http.server
import importlib.util
import json
import re
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
VM = Path(__file__).resolve().parents[1] / 'harness_runtime/make/vm'
sys.path.insert(0, str(VM))

if sys.platform != 'win32':
    import comfy_run  # noqa: E402
    import engine_comfy  # noqa: E402
    import engine_script  # noqa: E402
    import script_llm  # noqa: E402
    import weights  # noqa: E402
    import worker  # noqa: E402

    from harness_runtime.make import entries, machines, tool  # noqa: E402


def shipped():
    with tempfile.TemporaryDirectory() as nothing_private:
        return entries.load(nothing_private)['models']


@unittest.skipIf(sys.platform == 'win32', 'fleet make needs Linux or macOS')
class EntryTests(unittest.TestCase):
    def test_every_entry_is_small_whole_and_pinned(self):
        for name, entry in shipped().items():
            with self.subTest(name):
                self.assertTrue((VM / f'engine_{entry["engine"]}.py').is_file())
                self.assertTrue(entry['engine'] != 'script' or (VM / f'script_{entry["script"]}.py').is_file())
                self.assertTrue(entries.gpus_for(entry) or entry.get('local'), 'runs nowhere')
                self.assertLessEqual(len(json.dumps(entry)), 3000, 'an entry stays small')
                for version in filter(None, (entry, entry.get('lighter'))):
                    for source in version.get('weights', {}):
                        self.assertRegex(source, r'^([\w.-]+/[\w.-]+@|https://\S+/)[0-9a-f]{40}$', 'weights are pinned to one commit')
                entries.options_for(name, entry, {})

    def test_every_graph_is_wired_and_filled_for_every_number_of_files(self):
        for name, entry in shipped().items():
            if entry['engine'] != 'comfy':
                continue
            low, high = entries.takes(entry)
            for card in entries.gpus_for(entry):
                version = entries.fitted(entry, entries.GPUS[card])
                files = {Path(target).name for *_, target in weights.wanted(version)}
                for count in range(low, high + 1):
                    with self.subTest(name, card=card, files=count):
                        values = {**version.get('fill', {}), 'PROMPT': 'a "quoted" fox', **{k.upper(): v for k, v in entries.options_for(name, entry, {}).items()},
                                  'COUNT': count, 'CUTOUT': False, **{f'IN{i}_IMAGE': f'{i}.png' for i in range(1, count + 1)}}
                        graph = json.loads((machines.GRAPHS / engine_comfy.graph_for(entry['graph'], count)).read_text())
                        ready = comfy_run.fill(comfy_run.prune(graph, values), values)
                        self.assertNotIn('{{', json.dumps(ready))
                        for node in ready.values():
                            for value in node['inputs'].values():
                                if isinstance(value, list):
                                    self.assertIn(value[0], ready, 'a wire that leads nowhere')
                                elif isinstance(value, str) and value.endswith('.safetensors'):
                                    self.assertIn(value, files, 'a model file nobody downloads')
                        self.assertTrue(any(node['class_type'].startswith('Save') for node in ready.values()), 'nothing is saved')

    def test_what_agents_are_shown_stays_short(self):
        self.assertLessEqual(len(tool.ABOUT), 700)


@unittest.skipIf(sys.platform == 'win32', 'fleet make needs Linux or macOS')
class MachineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_loaders_without_a_file_go_and_take_only_their_own_followers_along(self):
        graph = {'a': {'class_type': 'LoadImage', 'inputs': {'image': '{{IN1_IMAGE}}'}}, 'b': {'class_type': 'LoadImage', 'inputs': {'image': '{{IN2_IMAGE}}'}},
                 'size': {'class_type': 'Math', 'inputs': {'expression': 'a', 'a': 5}}, 'b small': {'class_type': 'Scale', 'inputs': {'image': ['b', 0], 'to': ['size', 0]}},
                 'both': {'class_type': 'Encode', 'inputs': {'one': ['a', 0], 'two': ['b small', 0], 'text': '{{PROMPT}}'}}}
        self.assertEqual(set(comfy_run.prune(graph, {'IN1_IMAGE': 'x.png'})), {'a', 'size', 'both'})
        self.assertEqual(comfy_run.prune(graph, {'IN1_IMAGE': 'x.png'})['both']['inputs'], {'one': ['a', 0], 'text': '{{PROMPT}}'})
        self.assertEqual(comfy_run.prune(graph, {'IN1_IMAGE': 'x', 'IN2_IMAGE': 'y'}), graph)

    def test_weights_can_be_one_file_a_renamed_file_or_a_whole_repo(self):
        config = {'weights': {'a/b@c1': ['split_files/vae/x.safetensors', 'deep/y.bin => loras/z.bin'], 'a/c@c2': ['* => voice'], 'a/d@c3': ['*']}}
        rows = weights.wanted(config, listing=lambda repo, revision: ['config.json', 'sub/model.bin'])
        self.assertEqual([row[3] for row in rows], ['vae/x.safetensors', 'loras/z.bin', 'voice/config.json', 'voice/sub/model.bin', 'config.json', 'sub/model.bin'])
        self.assertEqual(rows[1][:3], ('a/b', 'c1', 'deep/y.bin'))
        self.assertEqual(weights.wanted({'weights': {'https://host/repo/c4': ['x.bin => loras/x.bin']}}), [('https://host/repo/c4', None, 'x.bin', 'loras/x.bin')])

    def test_a_machine_that_ran_another_model_keeps_what_both_need(self):
        said = []
        worker = types.SimpleNamespace(root=self.root, config={'on_colab': True, 'comfy': 'v1', 'comfy_home': str(self.root / 'ComfyUI'), 'before': ['patch it'], 'pip': [],
                                       'nodes': {'https://x/pack': 'c1'}, 'weights': {'a/b@c1': ['vae/new.safetensors']}}, sh=lambda command, **k: said.append(command), say=lambda text: None)
        engine = engine_comfy.Engine(worker)
        for name, size in (('vae/old.safetensors', 2), ('vae/new.safetensors', 2), ('configs/plain.yaml', 0)):
            path = engine.home / 'models' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'x' * size * 10 ** 6)
        self.assertEqual(weights.fetch(worker, engine.home / 'models'), 0)
        self.assertEqual(sorted(p.name for p in (engine.home / 'models').rglob('*.*')), ['new.safetensors', 'plain.yaml'])
        engine.install()
        self.assertEqual(said[0][:3], ['git', 'clone', '-q'])
        self.assertIn('--branch', said[0], 'ComfyUI itself comes first')
        said.clear()
        (engine.home / 'main.py').write_text('')
        engine.install()
        self.assertEqual([c if isinstance(c, str) else c[-2] for c in said], ['https://x/pack', '-q', 'patch it'], 'ComfyUI is there; the pack and the patch are not')
        said.clear()
        (engine.home / 'custom_nodes/pack').mkdir(parents=True)
        engine.install()
        self.assertEqual(said, ['patch it'])
        worker.config['on_colab'] = False
        engine.install()
        self.assertEqual(said, ['patch it'], "the owner's own ComfyUI is left as it is")

    @unittest.skipUnless(importlib.util.find_spec('PIL'), 'needs Pillow, which the machine has')
    def test_a_cut_out_picture_keeps_its_edges_or_gets_a_white_ground(self):
        from PIL import Image
        cut, solid = self.root / 'cut.png', self.root / 'solid.png'
        picture = Image.new('RGBA', (4, 4), (10, 20, 30, 255))
        picture.save(solid)
        picture.putpixel((0, 0), (0, 0, 0, 0))
        picture.save(cut)
        self.assertEqual((engine_comfy.see_through(cut), engine_comfy.see_through(solid)), (True, False))
        with Image.open(engine_comfy.on_white(cut)) as flat:
            self.assertEqual((flat.mode, flat.getpixel((0, 0)), flat.getpixel((3, 3))), ('RGB', (255, 255, 255), (10, 20, 30)))

    # -- models with a script of their own -------------------------------------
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

    # -- a batch of questions --------------------------------------------------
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

    # -- a voice that is listened to -------------------------------------------
    def drama(self, heard):
        """The voice script with its model packages replaced: `heard` is what Whisper hears in one take after the other."""
        stubs = {name: mock.MagicMock() for name in ('numpy', 'soundfile', 'torch', 'fish_speech', 'fish_speech.utils', 'fish_speech.utils.schema')}
        with mock.patch.dict(sys.modules, stubs):
            sys.modules.pop('script_drama', None)
            import script_drama
        self.addCleanup(sys.modules.pop, 'script_drama', None)
        patch = mock.patch.dict(sys.modules, stubs)
        patch.start()
        self.addCleanup(patch.stop)
        takes = iter(heard)
        script_drama.engine = types.SimpleNamespace(inference=lambda request: [types.SimpleNamespace(code='final', audio=(44100, 'sound'))])
        script_drama.heard = lambda path: next(takes)
        script_drama.trimmed = lambda sound, rate: sound
        return script_drama

    def test_a_silent_or_garbled_take_is_done_again(self):
        line = 'Stand back, [shouting] it is going to blow!'
        self.assertEqual(self.drama(['', 'Stand back, it is going to blow.']).speak(line, [], 1, 'x.wav'), {'match': 1.0, 'takes': 2})
        self.assertEqual(self.drama(['mm', 'stand it is going to blow', '', 'stand back']).speak(line, [], 1, 'x.wav'), {'match': 0.91, 'takes': 4}, 'the best take is kept')

    def test_a_line_that_stays_unclear_is_named_and_costs_no_other(self):
        job = {'prompt': 'Stand back!\nXyzzy plugh!\nAlways.', 'options': {'seed': 1, 'format': 'wav'}}
        clip = self.root / 'voice.wav'
        clip.write_bytes(b'sound')
        said = self.drama(['a clip', 'stand back', *['mm'] * 4, 'always']).make(job, [clip], self.root)
        self.assertEqual((said['lines'], said['takes'], said['listen_to_lines']), (3, 6, [2]))
        with self.assertRaisesRegex(RuntimeError, 'every line came out unclear'):
            self.drama(['a clip', *['mm'] * 12]).make(job, [clip], self.root)

    def test_only_spoken_words_are_compared(self):
        match = self.drama([]).match
        self.assertEqual(match('<|speaker:0|> Ready? [laughs] <|speaker:1|> Always!', 'ready always'), 1.0)
        self.assertLess(match('Ready? Always!', 'something else entirely'), 0.4)
        self.assertGreater(match('Kaelith, no!', 'Kaylith, no.'), 0.8, 'Whisper spells an invented name its own way')
        self.assertLess(match('Stand back, it is going to blow!', 'Stand, it is going to blow.'), 0.93, 'a missing word')
        self.assertEqual(match('你好，世界！', '你好世界'), 1.0, 'no spaces between words')
        self.assertEqual(re.sub(r'\d', '', str(match('[sighs]', 'hm'))), '.', 'a line of nothing but a sigh has no words to check')


if __name__ == '__main__':
    unittest.main()
