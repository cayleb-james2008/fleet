"""The shipped model list, and how ComfyUI and its model files are set up on the machine, as far as that goes without a GPU."""
import importlib.util
import io
import json
import sys
import tarfile
import tempfile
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
    import weights  # noqa: E402

    from harness_runtime.make import entries, handin, machines, tool  # noqa: E402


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
                sizes = [version['vram_gb'] for version in entries.versions(entry)]
                self.assertEqual(sizes, sorted(set(sizes), reverse=True), 'the biggest version that fits is the first that fits')
                for version in entries.versions(entry):
                    for source in version.get('weights', {}):
                        self.assertRegex(source, r'^([\w.-]+/[\w.-]+@|https://\S+/)[0-9a-f]{40}$', 'weights are pinned to one commit')
                handin.options_for(name, entry, {})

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
                        values = {**version.get('fill', {}), 'PROMPT': 'a "quoted" fox', **{k.upper(): v for k, v in handin.options_for(name, entry, {}).items()},
                                  'COUNT': count, 'CUTOUT': False, **{f'IN{i}_IMAGE': f'{i}.png' for i in range(1, count + 1)}}
                        graph = json.loads((machines.GRAPHS / engine_comfy.graph_for(version['graph'], count)).read_text())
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

    def test_a_small_card_holds_an_option_down_and_says_so(self):
        (self.root / 'g.json').write_text('{"x": {"class_type": "SaveIt", "inputs": {"detail": "{{DETAIL}}", "faces": "{{FACES}}"}}}')
        entry = {'vram_gb': 24, 'graph': 'g.json', 'lighter': [{'vram_gb': 14, 'at_most': {'detail': 1024}}]}
        for memory, detail, told in ((24, 1536, {}), (15, 1024, {'lowered_for_this_card': {'detail': 1024}})):
            worker = types.SimpleNamespace(root=self.root, config=entries.fitted(entry, memory))
            (self.root / 'in').mkdir(exist_ok=True)
            with mock.patch.object(engine_comfy.comfy_run, 'run', return_value={'seconds': 1}) as run:
                said = engine_comfy.Engine(worker).run({'prompt': '', 'options': {'detail': 1536, 'faces': 9}}, self.root / 'in', self.root)
            self.assertEqual((run.call_args[0][2]['DETAIL'], run.call_args[0][2]['FACES'], said), (detail, 9, {'model_s': 1, **told}))

    def test_a_workflow_kept_elsewhere_travels_along_and_keeps_its_own_names(self):
        own = self.root / 'far away' / 'trellis.json'  # one of Fleet's graphs has the same name: the owner's own goes first
        own.parent.mkdir()
        own.write_text('{"a": {"class_type": "SaveIt", "inputs": {"from": "{{START_IMAGE}}", "by": "{{CONTROL_VIDEO}}"}}}')
        config = {'graph': {'2': str(own)}, 'input_names': ['START_IMAGE', 'CONTROL_VIDEO']}
        with tarfile.open(fileobj=io.BytesIO(machines.bundle(config))) as tar:
            tar.extractall(self.root / 'there', filter='data')
        self.assertTrue((self.root / 'there/worker.py').is_file())
        inputs = self.root / 'in'
        inputs.mkdir()
        (inputs / '1.gif').write_bytes(b'')
        (inputs / '2.mp4').write_bytes(b'')
        worker = types.SimpleNamespace(root=self.root / 'there', config=config)
        with mock.patch.object(engine_comfy.comfy_run, 'run', return_value={'seconds': 1}) as run, mock.patch.object(engine_comfy, 'see_through', return_value=False):
            engine_comfy.Engine(worker).run({'prompt': '', 'options': {}}, inputs, self.root)
        graph, values = run.call_args[0][1:3]
        self.assertEqual(graph, json.loads(own.read_text()))
        self.assertEqual((values['START_IMAGE'], values['CONTROL_VIDEO']), (str(inputs / '1.gif'), str(inputs / '2.mp4')))
        entry = {'type': 'video', 'inputs': [2, 2], **config}
        for name, start in (('still.png', b'\x89PNG'), ('moves.mp4', b'\0\0\0 ftyp')):
            (self.root / name).write_bytes(start)
        still, moves = self.root / 'still.png', self.root / 'moves.mp4'
        self.assertEqual(handin.check('own', entry, 'run', [still, moves], self.root / 'out', {}, 'jump.mp4')[2], 'jump')
        with self.assertRaisesRegex(ValueError, 'not a picture'):
            handin.check('own', entry, 'run', [moves, still], self.root / 'out', {}, '')
        with self.assertRaisesRegex(ValueError, 'every one of its 3'):
            entries.check('own', {'title': '', 'license': '', 'engine': 'comfy', 'vram_gb': 1, **entry, 'inputs': [1, 3]})
        own.unlink()
        with self.assertRaisesRegex(ValueError, 'far away'):
            handin.check('own', entry, 'run', [still, moves], self.root / 'out', {}, '')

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


if __name__ == '__main__':
    unittest.main()
