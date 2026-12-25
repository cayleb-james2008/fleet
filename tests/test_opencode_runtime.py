"""Run real OpenCode hooks against a local synthetic model (no account or spend).

Run explicitly: python3 tests/test_opencode_runtime.py
The existing Fleet preview must be healthy so this test does not start a service.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.request import Request, urlopen

FLEET = Path(__file__).resolve().parents[1]
SCRATCH = Path.home() / 'Work' / 'scratch'


def spare_port() -> int:
    for port in range(18500, 18600):
        with socket.socket() as probe:
            try:
                probe.bind(('127.0.0.1', port))
                return port
            except OSError:
                pass
    raise RuntimeError('no loopback test port available')


class RuntimeTest(unittest.TestCase):
    def test_projects_compaction_and_delegated_child(self):
        if not shutil.which('opencode'):
            self.skipTest('OpenCode is not installed')
        try:
            with urlopen('http://127.0.0.1:18430/api/health', timeout=2) as response:
                if not json.load(response).get('ok'):
                    self.skipTest('Fleet preview not healthy')
        except OSError:
            self.skipTest('Fleet preview is down; do not start it as a test side effect')
        SCRATCH.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='fleet-opencode-test-', dir=SCRATCH) as temporary:
            base = Path(temporary)
            for folder in ('config', 'data', 'cache', 'state', 'home', 'swarm', 'projects/open-ro/playbook/presets'):
                (base / folder).mkdir(parents=True, exist_ok=True)
            # The preview is already running; a live local PID prevents a second
            # sync process from being started by the plugin in this isolated test.
            (base / 'swarm/sync.pid').write_text(str(os.getpid()))
            (base / 'decisions.md').write_text('Synthetic decisions for local testing.\n')
            (base / 'lessons.md').write_text('Synthetic lessons for local testing.\n')
            skill_dir = base / 'home/.agents/skills'
            skill_dir.mkdir(parents=True)
            (skill_dir / 'reference-to-roblox-model').symlink_to(Path.home() / '.agents/skills/reference-to-roblox-model')
            projects = base / 'projects'
            fixtures = {'untitled-anime-card-game-v2': ('untitled-anime-card-game.md', 'UACG_TEST_MARKER'),
                        'anime-card-legends': ('anime-card-legends.md', 'ACL_TEST_MARKER')}
            for game, (name, marker) in fixtures.items():
                (projects / game).mkdir()
                actual_preset = Path.home() / 'Work/projects/open-ro/playbook/presets' / name
                (projects / 'open-ro/playbook/presets' / name).write_text(actual_preset.read_text() + '\n' + marker + '\n')
                subprocess.run(['git', 'init', '-q', str(projects / game)], check=True, timeout=5)
                (projects / game / 'fixture').write_text('fixture')
                subprocess.run(['git', '-C', str(projects / game), 'add', 'fixture'], check=True, timeout=5)
                subprocess.run(['git', '-C', str(projects / game), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'fixture'], check=True, timeout=5)
                subprocess.run(['git', '-C', str(projects / game), 'worktree', 'add', '-q', '--detach', str(base / ('worker-' + game))], check=True, timeout=5)
            received = []
            state = {'delegated': False, 'skill_called': False}
            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass
                def do_POST(self):
                    body = json.loads(self.rfile.read(int(self.headers.get('content-length', '0'))))
                    received.append(body)
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream')
                    self.end_headers()
                    def send(part):
                        self.wfile.write(('data: ' + json.dumps(part) + '\n\n').encode())
                    common = {'id': 'chatcmpl-test', 'object': 'chat.completion.chunk', 'created': 1, 'model': 'test'}
                    if not state['delegated'] and 'DELEGATE_LOCAL_TEST' in json.dumps(body.get('messages', [])):
                        state['delegated'] = True
                        tool = {'index': 0, 'id': 'call_local', 'type': 'function', 'function': {'name': 'subagent', 'arguments': json.dumps({'agent': 'explore', 'description': 'Verify preset delivery', 'prompt': 'Reply LOCAL_CHILD_MARKER.'})}}
                        delta, finish = {'role': 'assistant', 'tool_calls': [tool]}, 'tool_calls'
                    elif not state['skill_called'] and 'CALL_MODEL_SKILL' in json.dumps(body.get('messages', [])):
                        state['skill_called'] = True
                        tool = {'index': 0, 'id': 'call_skill', 'type': 'function', 'function': {'name': 'skill', 'arguments': json.dumps({'id': 'reference-to-roblox-model'})}}
                        delta, finish = {'role': 'assistant', 'tool_calls': [tool]}, 'tool_calls'
                    else:
                        delta, finish = {'role': 'assistant', 'content': 'OK'}, 'stop'
                    send({**common, 'choices': [{'index': 0, 'delta': delta, 'finish_reason': None}]})
                    send({**common, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': finish}]})
                    self.wfile.write(b'data: [DONE]\n\n')
            model = ThreadingHTTPServer(('127.0.0.1', spare_port()), Handler)
            threading.Thread(target=model.serve_forever, daemon=True).start()
            model_port = model.server_address[1]
            server_port = spare_port()
            password = secrets.token_urlsafe(18)
            plugin = Path(os.environ.get('FLEET_TEST_PLUGIN', FLEET / 'opencode-plugin'))
            config = {'model': 'fixture/test', 'providers': {'fixture': {'package': '@opencode/ai/providers/openai-compatible', 'settings': {'baseURL': f'http://127.0.0.1:{model_port}/v1', 'apiKey': 'fixture'}, 'models': {'test': {'limit': {'context': 32768, 'output': 1024}}}}}, 'plugins': [str(plugin)]}
            env = {'PATH': os.environ['PATH'], 'LANG': 'C.UTF-8', 'XDG_CONFIG_HOME': str(base/'config'), 'XDG_DATA_HOME': str(base/'data'), 'XDG_CACHE_HOME': str(base/'cache'), 'XDG_STATE_HOME': str(base/'state'), 'OPENCODE_TEST_HOME': str(base/'home'), 'OPENCODE_DB': str(base/'test.db'), 'OPENCODE_PASSWORD': password, 'OPENCODE_CONFIG_CONTENT': json.dumps(config), 'OPENCODE_DISABLE_MODELS_FETCH': '1', 'OPENCODE_DISABLE_AUTOUPDATE': '1', 'FLEET_OPENCODE_SWARM_ROOT': str(base/'swarm'), 'FLEET_PROJECTS_ROOT': str(projects), 'HARNESS_DECISIONS': str(base/'decisions.md'), 'HARNESS_LESSONS': str(base/'lessons.md'), 'HARNESS_NO_HINDSIGHT': '1', 'TMPDIR': str(base)}
            process = subprocess.Popen(['opencode', 'serve', '--hostname', '127.0.0.1', '--port', str(server_port)], cwd=projects/'anime-card-legends', env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            auth = 'Basic ' + base64.b64encode(('opencode:' + password).encode()).decode()
            def api(path, data=None):
                payload = None if data is None else json.dumps(data).encode()
                request = Request(f'http://127.0.0.1:{server_port}' + path, data=payload, headers={'Content-Type':'application/json', 'Authorization':auth})
                with urlopen(request, timeout=15) as response:
                    raw = response.read()
                    return json.loads(raw) if raw else {}
            def create(game, **more):
                directory = projects/game if isinstance(game, str) else game
                result = api('/api/session', {'location': {'directory': str(directory)}, **more})['data']
                self.assertEqual(result.get('location', {}).get('directory'), str(directory))
                return result['id']
            def prompt(session, text):
                api('/api/session/' + session + '/prompt', {'text': text})
                api('/api/experimental/session/' + session + '/wait', {})
            def assert_marker(requests, correct, other, moved=False):
                self.assertTrue(requests)
                for body in requests:
                    data = json.dumps(body)
                    self.assertIn('GAME PRODUCTION PRESET (', data)
                    self.assertTrue(correct in data, f'missing {correct}; other marker present: {other in data}; location unknown: {"PROJECT LOCATION UNKNOWN" in data}')
                    if moved:  # the host says "supersedes the previous value" further down
                        self.assertGreater(data.rindex(correct), data.rfind(other), f'the newest sheet is {other}')
                    else:
                        self.assertFalse(other in data, f'wrong project marker {other}')
                    # The live preset's own heading proves the whole file arrived; method wording changes with the owner's art decisions.
                    name = 'untitled-anime-card-game.md' if correct == 'UACG_TEST_MARKER' else 'anime-card-legends.md'
                    heading = (projects / 'open-ro/playbook/presets' / name).read_text().splitlines()[0]
                    self.assertIn(json.dumps(heading)[1:-1], data)
                    self.assertIn('Pinterest', data)
            try:
                for attempt in range(60):
                    try:
                        session = create('anime-card-legends', title='Local test')
                        break
                    except URLError:
                        if process.poll() is not None or attempt == 59:
                            raise
                        time.sleep(.15)
                start = len(received)
                prompt(session, 'DELEGATE_LOCAL_TEST')
                children = api('/api/session?parentID=' + session).get('data', [])
                if isinstance(children, dict):
                    children = children.get('sessions', [])
                self.assertTrue(state['delegated'])
                self.assertEqual(len(children), 1)
                skill_start = len(received)
                prompt(session, 'CALL_MODEL_SKILL')
                self.assertTrue(state['skill_called'])
                skill_messages = json.dumps(received[skill_start:]).lower()
                self.assertIn('reference-to-roblox-model', skill_messages)
                self.assertIn('material-labeled uvs, texture painting and a quality check', skill_messages)
                self.assertIn('if the available tools cannot create and inspect this guide', skill_messages)
                api('/api/experimental/session/' + children[0]['id'] + '/wait', {})
                delegation = received[start:]
                child_requests = [item for item in delegation if 'LOCAL_CHILD_MARKER' in json.dumps(item.get('messages', []))]
                assert_marker(child_requests, 'ACL_TEST_MARKER', 'UACG_TEST_MARKER')
                start = len(received)
                api('/api/session/' + session + '/compact', {})
                api('/api/experimental/session/' + session + '/wait', {})
                assert_marker(received[start:], 'ACL_TEST_MARKER', 'UACG_TEST_MARKER')
                start = len(received)
                prompt(session, 'Continue after compaction.')
                assert_marker(received[start:], 'ACL_TEST_MARKER', 'UACG_TEST_MARKER')
                other = create('untitled-anime-card-game-v2', title='Other local test')
                start = len(received)
                prompt(other, 'Reply OK.')
                assert_marker(received[start:], 'UACG_TEST_MARKER', 'ACL_TEST_MARKER')
                api('/api/session/' + session + '/move', {'directory': str(projects/'untitled-anime-card-game-v2')})
                api('/api/experimental/session/' + session + '/wait', {})
                self.assertEqual(api('/api/session/' + session)['data']['location']['directory'], str(projects/'untitled-anime-card-game-v2'))
                start = len(received)
                prompt(session, 'Continue in the other project.')
                assert_marker(received[start:], 'UACG_TEST_MARKER', 'ACL_TEST_MARKER', moved=True)
                for game, (_, marker) in fixtures.items():
                    wrong = 'ACL_TEST_MARKER' if marker == 'UACG_TEST_MARKER' else 'UACG_TEST_MARKER'
                    worker = create(base / ('worker-' + game), title='Detached worker test')
                    state['delegated'] = False
                    start = len(received)
                    prompt(worker, 'DELEGATE_LOCAL_TEST')
                    children = api('/api/session?parentID=' + worker).get('data', [])
                    if isinstance(children, dict):
                        children = children.get('sessions', [])
                    self.assertEqual(len(children), 1)
                    api('/api/experimental/session/' + children[0]['id'] + '/wait', {})
                    child_requests = [item for item in received[start:] if 'LOCAL_CHILD_MARKER' in json.dumps(item.get('messages', []))]
                    assert_marker(child_requests, marker, wrong)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                model.shutdown()
                model.server_close()


if __name__ == '__main__':
    unittest.main()
