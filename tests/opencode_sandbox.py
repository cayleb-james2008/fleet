"""A sealed OpenCode for tests: the real program, a fake local model, no account, no spend, none of the real sessions."""
from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
from urllib.error import URLError
from urllib.request import Request, urlopen

FLEET = Path(__file__).resolve().parents[1]
SCRATCH = Path.home() / 'Work' / 'scratch'
SUMMARY = ('## Objective\n- Build it.\n\n## Requirements\n- User asked to load `the-iter-above-all` with arguments `/fleet`.\n\n'
           '## Decisions\n- (none)\n\n## Work State\n### Completed\n- (none)\n\n### Active\n- (none)\n\n### Blocked\n- (none)\n\n'
           '## Next Move\n1. (none)\n\n## Relevant Files\n(none)\n\n## Important Context\n- (none)')


def spare_port() -> int:
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


class FakeModel(BaseHTTPRequestHandler):
    """Answers OK, sums up when asked to, starts a helper on DELEGATE:<agent> and runs a slow command on SLEEP."""
    received: list[dict] = []

    def log_message(self, *args):
        pass

    @staticmethod
    def call(tool: str, arguments: str) -> dict:
        return {'role': 'assistant', 'tool_calls': [{'index': 0, 'id': 'call_1', 'type': 'function', 'function': {'name': tool, 'arguments': arguments}}]}

    def do_POST(self):
        self.received.append(json.loads(self.rfile.read(int(self.headers.get('content-length', '0')))))
        last = json.dumps(self.received[-1]['messages'][-1])
        delta = {'role': 'assistant', 'content': SUMMARY if 'structured summary' in last else 'OK'}
        if 'DELEGATE' in last:
            agent = last.split('DELEGATE:')[1].split()[0].strip('"\\') if 'DELEGATE:' in last else 'general'
            brief = json.dumps({'agent': agent, 'description': 'One slice', 'prompt': '/fleet WORKER_BRIEF do the slice'})
            delta = self.call('subagent', brief)
        elif 'SLEEP' in last:
            delta = self.call('execute', json.dumps({'code': 'await tools.shell({ command: "sleep 3" }); return "rested"'}))
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        common = {'id': 'chatcmpl-test', 'object': 'chat.completion.chunk', 'created': 1, 'model': 'test'}
        for delta, finish in ((delta, None), ({}, 'tool_calls' if 'tool_calls' in delta else 'stop')):
            part = {**common, 'choices': [{'index': 0, 'delta': delta, 'finish_reason': finish}]}
            self.wfile.write(('data: ' + json.dumps(part) + '\n\n').encode())
        self.wfile.write(b'data: [DONE]\n\n')


@unittest.skipUnless(shutil.which('opencode'), 'OpenCode is not installed')
class SealedOpenCode(unittest.TestCase):
    skills = {'fleet': 'test', 'the-iter-above-all': 'test'}  # id -> description
    twice = ()  # skills that are in OpenCode's own folder too, as Omarchy installs the first of its family

    def setUp(self):
        try:
            with urlopen('http://127.0.0.1:18430/api/health', timeout=2) as response:
                if not json.load(response).get('ok'):
                    self.skipTest('Fleet preview not healthy')
        except OSError:
            self.skipTest('Fleet preview is down; do not start it as a test side effect')
        SCRATCH.mkdir(parents=True, exist_ok=True)
        folder = tempfile.TemporaryDirectory(prefix='fleet-sealed-opencode-', dir=SCRATCH)
        self.addCleanup(folder.cleanup)
        base = Path(folder.name)
        for name in ('config/opencode/commands', 'data', 'cache', 'state', 'swarm', 'project'):
            (base / name).mkdir(parents=True)
        (base / 'config/opencode/agents').mkdir()
        for name in ('architect', 'verifier', 'runner'):  # as fleet setup links them
            shutil.copy(FLEET / f'agents/{name}.md', base / 'config/opencode/agents')
        (base / 'swarm/sync.pid').write_text(str(os.getpid()))  # a live pid: the plugin starts no second sync process
        for name, description in self.skills.items():
            (base / f'config/opencode/commands/{name}.md').write_text(
                f'---\ndescription: test\n---\nLoad the `{name}` skill and follow it. Arguments: $ARGUMENTS\n')
            (base / f'home/.agents/skills/{name}').mkdir(parents=True)
            (base / f'home/.agents/skills/{name}/SKILL.md').write_text(f'---\nname: {name}\ndescription: {description}\n---\nBody.\n')
        for name in self.twice:
            shutil.copytree(base / f'home/.agents/skills/{name}', base / f'config/opencode/skills/{name}')
        FakeModel.received = self.received = []
        model = ThreadingHTTPServer(('127.0.0.1', 0), FakeModel)
        threading.Thread(target=model.serve_forever, daemon=True).start()
        self.addCleanup(model.server_close)
        self.addCleanup(model.shutdown)
        password, self.port = secrets.token_urlsafe(18), spare_port()
        plugin = os.environ.get('FLEET_TEST_PLUGIN', str(FLEET / 'opencode-plugin'))
        served = {'package': '@opencode/ai/providers/openai-compatible',
                  'settings': {'baseURL': f'http://127.0.0.1:{model.server_address[1]}/v1', 'apiKey': 'fixture'}}
        limit = {'limit': {'context': 65536, 'output': 1024}}
        # "plan" stands in for the Claude plan, whose real provider starts its own program
        config = {'model': 'fixture/test', 'plugins': [plugin], 'compaction': {'auto': False, 'keep': {'tokens': 0}},
                  'providers': {'fixture': {**served, 'models': {'test': limit}}, 'plan': {**served, 'models': dict.fromkeys(('opus', 'sonnet', 'haiku'), limit)}}}
        env = {'PATH': os.environ['PATH'], 'HOME': str(base / 'home'), 'LANG': 'C.UTF-8', 'TMPDIR': str(base), 'OPENCODE_TEST_HOME': str(base / 'home'),
               'OPENCODE_DB': str(base / 'test.db'), 'OPENCODE_PASSWORD': password, 'OPENCODE_CONFIG_CONTENT': json.dumps(config),
               'OPENCODE_DISABLE_MODELS_FETCH': '1', 'OPENCODE_DISABLE_AUTOUPDATE': '1', 'HARNESS_NO_HINDSIGHT': '1',
               'HARNESS_SKILL_REFRESH': '0', 'FLEET_HELPER_PROVIDER': 'plan', 'FLEET_OPENCODE_SWARM_ROOT': str(base / 'swarm'),
               **{f'XDG_{name.upper()}_HOME': str(base / name) for name in ('config', 'data', 'cache', 'state')}}
        self.auth = 'Basic ' + base64.b64encode(f'opencode:{password}'.encode()).decode()
        self.project = base / 'project'
        server = subprocess.Popen(['opencode', 'serve', '--hostname', '127.0.0.1', '--port', str(self.port)],
                                  cwd=self.project, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait, 10)
        self.addCleanup(server.terminate)
        for _ in range(100):
            try:
                self.api('/api/info')
                return
            except URLError:
                self.assertIsNone(server.poll(), 'the test server stopped')
                time.sleep(.15)
        self.fail('the test server did not start')

    def api(self, path, data=None):
        request = Request(f'http://127.0.0.1:{self.port}{path}', data=None if data is None else json.dumps(data).encode(),
                          headers={'Content-Type': 'application/json', 'Authorization': self.auth})
        with urlopen(request, timeout=20) as response:
            raw = response.read()
        return json.loads(raw) if raw else {}

    def session(self, model: dict | None = None) -> str:
        body = {'title': 'test', 'location': {'directory': str(self.project)}, **({'model': model} if model else {})}
        return self.api('/api/session', body)['data']['id']

    def turn(self, session: str, action: str, **body) -> str:
        """Run one turn and return the messages of the last request the model received."""
        self.api(f'/api/session/{session}/{action}', body)
        self.api(f'/api/experimental/session/{session}/wait', {})
        return json.dumps(self.received[-1]['messages'])

    def helper(self, session: str) -> dict:
        """The helper this session started, once it exists."""
        for _ in range(60):  # helpers run in the background
            rows = [row for row in self.api(f'/api/session?parentID={session}')['data'] if row.get('parentID') == session]
            if rows:
                return rows[0]
            time.sleep(.1)
        self.fail('no helper was started')