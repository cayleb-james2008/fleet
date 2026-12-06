import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / 'harness.py'
INSTALLER = ROOT / 'scripts' / 'install-skills.py'


def execute(*args, input=None):
    return subprocess.run([sys.executable, str(ENTRY), *map(str, args)], input=input, text=True, capture_output=True, timeout=20)


class IntegrationTests(unittest.TestCase):
    def test_mcp_handshake_library_and_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source'; source.mkdir()
            (source / 'SKILL.md').write_text('A capability, not executable code')
            requests = [
                {'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-06-18','capabilities':{},'clientInfo':{'name':'test','version':'1'}}},
                {'jsonrpc':'2.0','method':'notifications/initialized'},
                {'jsonrpc':'2.0','id':2,'method':'tools/list'},
                {'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'library_propose','arguments':{'kind':'skill','name':'test-skill','version':'1.0','source':str(source),'provenance':'local test','author':'reviewer'}}},
                {'jsonrpc':'2.0','id':4,'method':'tools/call','params':{'name':'library_list','arguments':{}}},
                {'jsonrpc':'2.0','id':5,'method':'tools/call','params':{'name':'library_get','arguments':{'kind':'skill'}}},
                {'jsonrpc':'2.0','id':6,'method':'no-such-method'},
            ]
            env = os.environ.copy(); env['HARNESS_RESEARCH_DISABLED'] = '1'
            proc = subprocess.run([sys.executable, str(ENTRY), '--state', str(root / 'data'), 'mcp'], input=''.join(json.dumps(r)+'\n' for r in requests), text=True, capture_output=True, timeout=20, env=env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            replies = {r['id']:r for r in map(json.loads, proc.stdout.splitlines())}
            self.assertEqual(replies[1]['result']['protocolVersion'], '2025-06-18')
            self.assertIn('library_propose', [t['name'] for t in replies[2]['result']['tools']])
            propose = next(t for t in replies[2]['result']['tools'] if t['name'] == 'library_propose')
            # The local library rejects a draft without an author, so the advertised schema must require it.
            self.assertIn('author', propose['inputSchema']['required'])
            draft = json.loads(replies[3]['result']['content'][0]['text'])
            self.assertEqual(draft['state'], 'draft')
            self.assertEqual(json.loads(replies[4]['result']['content'][0]['text']), [])
            self.assertTrue(replies[5]['result']['isError'])
            self.assertEqual(replies[6]['error']['code'], -32601)
            review = execute('--state', root / 'data', 'library', 'review', draft['draft_id'], '--reviewer', 'person', '--notes', 'Reviewed')
            self.assertEqual(review.returncode, 0, review.stderr)
            publish = execute('--state', root / 'data', 'library', 'publish', draft['draft_id'])
            self.assertEqual(publish.returncode, 0, publish.stderr)
            export = execute('--state', root / 'data', 'library', 'export', 'skill', 'test-skill', root / 'exported')
            self.assertEqual(export.returncode, 0, export.stderr)
            self.assertEqual((root / 'exported' / 'SKILL.md').read_text(), 'A capability, not executable code')

    def test_install_runtime_and_opencode_without_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            cmd = [sys.executable, str(INSTALLER), '--project', str(project), '--opencode']
            preview = subprocess.run([*cmd, '--dry-run'], capture_output=True, text=True, timeout=20)
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertFalse((project / '.agents').exists())
            installed = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            self.assertEqual(installed.returncode, 0, installed.stderr)
            config = json.loads((project / '.opencode' / 'opencode.json').read_text())
            runtime = Path(config['mcp']['servers']['fleet']['command'][1])
            self.assertTrue(runtime.is_file())
            skill = project / '.agents' / 'skills' / 'build-and-verify' / 'SKILL.md'
            self.assertTrue(skill.exists())
            skill.write_text('local change')
            repeat = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            self.assertNotEqual(repeat.returncode, 0)
            self.assertEqual(skill.read_text(), 'local change')
            result = subprocess.run([sys.executable, str(runtime), '--state', str(project / 'state'), 'status', '--json'], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['research_interval_hours'], 72)

    def test_installer_removes_incomplete_copy_after_failure(self):
        import runpy
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            def fail_copy(src, dst, **kwargs):
                (Path(dst) / 'partial').write_text('partial')
                raise OSError('simulated interrupted copy')
            with patch.object(sys, 'argv', [str(INSTALLER), '--project', str(project)]), patch('shutil.copytree', side_effect=fail_copy):
                with self.assertRaises(OSError): runpy.run_path(str(INSTALLER), run_name='__main__')
            self.assertFalse((project / '.agents' / 'unified-agent-harness').exists())
            self.assertEqual(list((project / '.agents' / 'skills').iterdir()), [])

    def test_hindsight_transport_failure_is_plain(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env['HINDSIGHT_API_URL'] = 'http://127.0.0.1:1'
            env['HINDSIGHT_BANK_ID'] = 'test'
            env.pop('HINDSIGHT_API_KEY', None)
            result = subprocess.run([sys.executable, str(ENTRY), '--state', tmp, 'memory', 'recall'], input='test', capture_output=True, text=True, timeout=20, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('could not be reached', result.stderr)
            self.assertNotIn('Traceback', result.stderr)

    def test_research_acknowledge_removes_only_exact_reviewed_finding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); research_dir = root / 'research'; research_dir.mkdir()
            state = {'schema_version':1, 'sources':{}, 'pending_changes':[{'source_id':'source-a','release':{'sha256':'a' * 64}}, {'source_id':'source-b','release':{'sha256':'b' * 64}}]}
            (research_dir / 'research-state.json').write_text(json.dumps(state))
            result = execute('--state', root, 'research', 'acknowledge', '--source-id', 'source-a', '--sha256', 'a' * 64)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['acknowledged'], 1)
            updated = json.loads((research_dir / 'research-state.json').read_text())
            self.assertEqual([x['source_id'] for x in updated['pending_changes']], ['source-b'])

    def test_memory_scope_does_not_fall_back_to_a_different_bank(self):
        from unittest.mock import patch
        from harness_runtime.core import hindsight_client
        with patch.dict(os.environ, {'HINDSIGHT_API_URL':'http://127.0.0.1:8888', 'HINDSIGHT_BANK_ID':'default-bank', 'HINDSIGHT_PERSONAL_BANK_ID':'private-bank'}, clear=True):
            self.assertEqual(hindsight_client('personal').bank_id, 'private-bank')
            with self.assertRaisesRegex(ValueError, 'HINDSIGHT_SHARED_BANK_ID'):
                hindsight_client('shared')

    def test_remote_registry_is_used_by_harness_without_identity_spoofing(self):
        import threading
        from unittest.mock import patch
        from harness_runtime.core import registry
        from harness_runtime.registry_http import RegistryHTTPServer
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'skill'; source.mkdir(); (source / 'SKILL.md').write_text('Shared work')
            contributor = 'c' * 40; reviewer = 'r' * 40
            server = RegistryHTTPServer(root / 'remote.sqlite3', {contributor:{'identity':'employee','role':'contributor'}, reviewer:{'identity':'reviewer','role':'reviewer'}})
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            self.addCleanup(thread.join, 3); self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
            url = 'http://127.0.0.1:' + str(server.server_address[1])
            with patch.dict(os.environ, {'HARNESS_REGISTRY_URL':url, 'HARNESS_REGISTRY_TOKEN':contributor}, clear=True):
                store = registry(root / 'local')
                draft = store.create_draft('skill','shared-work','1.0',source,'test evidence','fake-name')
                self.assertEqual(draft['author'], 'employee')
                self.assertEqual(len(store.list_drafts()), 1)
            with patch.dict(os.environ, {'HARNESS_REGISTRY_URL':url, 'HARNESS_REGISTRY_TOKEN':reviewer}, clear=True):
                store = registry(root / 'local')
                reviewed = store.review(draft['draft_id'], 'fake-reviewer', 'looked at frozen draft')
                self.assertEqual(reviewed['reviewer'], 'reviewer')
                store.publish(draft['draft_id'])
                store.export('skill', 'shared-work', root / 'received')
            self.assertEqual((root / 'received' / 'SKILL.md').read_text(), 'Shared work')
            self.assertFalse((root / 'local' / 'library.sqlite3').exists())

    def test_worker_dispatches_to_explicit_host_neutral_runner(self):
        from unittest.mock import patch
        from harness_runtime.core import review_callback
        from harness_runtime import research, maintenance
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); directory=root / 'research'
            source={'id':'sample','name':'Sample','repository':'example/project','url':'https://api.github.com/repos/example/project/releases/latest'}
            release={'tag_name':'v1','name':'v1','published_at':'2026-12-01T00:00:00Z','html_url':'https://github.com/example/project/releases/tag/v1','body':'Public news','draft':False,'prerelease':False}
            report=research.run_cycle(directory, now=datetime(2026,12,5,tzinfo=timezone.utc), sources=[source], fetcher=lambda *_:(json.dumps(release).encode(), {}))
            runner=root / 'runner.py'
            runner.write_text('import sys,json\nj=json.load(sys.stdin)\nprint(json.dumps({"schema_version":1,"job_id":j["job_id"],"outcome":"no_change","summary":"Nothing to change.","evidence":[],"proposed_skill_changes":[]}))\n')
            with patch.dict(os.environ, {'HARNESS_REVIEWER_COMMAND':json.dumps([sys.executable, str(runner)])}, clear=True):
                callback=review_callback(root)
                self.assertIsNotNone(callback)
                callback(report)
            records=list(maintenance.list_reviews(directory)['jobs'].values())
            self.assertEqual(records[0]['status'], 'completed')
            self.assertFalse(records[0]['review']['applied'])
            self.assertEqual(len(research._load(directory / 'research-state.json')['pending_changes']), 1)

    def test_library_service_cli_starts_with_environment_credentials(self):
        import ast
        import queue
        import threading
        from harness_runtime.registry_http import RegistryHTTPClient
        with tempfile.TemporaryDirectory() as tmp:
            token = 't' * 40
            env = os.environ.copy(); env['HARNESS_REGISTRY_CREDENTIALS'] = json.dumps({token:{'identity':'reader','role':'reader'}})
            proc = subprocess.Popen([sys.executable, str(ENTRY), '--state', tmp, 'library', 'serve', '--port', '0'], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=env)
            try:
                results=queue.Queue()
                threading.Thread(target=lambda: results.put(proc.stderr.readline()), daemon=True).start()
                line=results.get(timeout=8)
                self.assertTrue(line.startswith('Registry serving on '), line)
                address=ast.literal_eval(line.removeprefix('Registry serving on ').strip())
                self.assertEqual(RegistryHTTPClient(f'http://127.0.0.1:{address[1]}',token).list_revisions(), [])
            finally:
                proc.terminate(); proc.wait(timeout=8); proc.stderr.close()

    def test_builtin_review_runner_from_worker_to_local_provider(self):
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from unittest.mock import patch
        from harness_runtime.core import review_callback
        from harness_runtime import research, maintenance
        from datetime import datetime, timezone
        observed=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def do_POST(self):
                request=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                observed.append(request)
                job=json.loads(request['messages'][1]['content'])
                review={'schema_version':1,'job_id':job['job_id'],'outcome':'no_change','summary':'No proposed change.','evidence':[],'proposed_skill_changes':[]}
                body=json.dumps({'choices':[{'message':{'content':json.dumps(review)}}]}).encode()
                self.send_response(200); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
        service=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=service.serve_forever,daemon=True); thread.start()
        self.addCleanup(thread.join, 3); self.addCleanup(service.server_close); self.addCleanup(service.shutdown)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); directory=root / 'research'
            source={'id':'sample','name':'Sample','repository':'example/project','url':'https://api.github.com/repos/example/project/releases/latest'}
            release={'tag_name':'v1','name':'v1','published_at':'2026-12-01T00:00:00Z','html_url':'https://github.com/example/project/releases/tag/v1','body':'Public','draft':False,'prerelease':False}
            report=research.run_cycle(directory, now=datetime(2026,12,5,tzinfo=timezone.utc), sources=[source], fetcher=lambda *_:(json.dumps(release).encode(), {}))
            settings={'HARNESS_REVIEW_API_URL':f'http://127.0.0.1:{service.server_port}/v1/chat/completions','HARNESS_REVIEW_MODEL':'hy4-flash','HARNESS_REVIEW_API_KEY':'synthetic-key'}
            with patch.dict(os.environ, settings, clear=True):
                review_callback(root)(report)
            records=list(maintenance.list_reviews(directory)['jobs'].values())
            self.assertEqual(records[0]['status'], 'completed')
            self.assertFalse(records[0]['review']['applied'])
            self.assertEqual(observed[0]['model'], 'hy4-flash')
            self.assertNotIn('synthetic-key',json.dumps(observed))

    def test_mcp_shutdown_cancels_inflight_reviewer(self):
        import time
        from datetime import datetime, timezone
        from harness_runtime import research
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); directory=root / 'state' / 'research'
            source={'id':'sample','name':'Sample','repository':'example/project','url':'https://api.github.com/repos/example/project/releases/latest'}
            release={'tag_name':'v1','name':'v1','published_at':'2026-12-01T00:00:00Z','html_url':'https://github.com/example/project/releases/tag/v1','body':'Public','draft':False,'prerelease':False}
            research.run_cycle(directory, now=datetime.now(timezone.utc), sources=[source], fetcher=lambda *_:(json.dumps(release).encode(), {}))
            state_file=directory / 'research-state.json'; state=json.loads(state_file.read_text())
            for default in research.DEFAULT_SOURCES: state['sources'][default['id']]={'next_attempt_at':'2099-01-01T00:00:00Z'}
            state_file.write_text(json.dumps(state))
            started=root / 'started'; finished=root / 'finished'; runner=root / 'runner.py'
            runner.write_text('from pathlib import Path\nimport time\nPath('+repr(str(started))+').write_text("started")\ntime.sleep(4)\nPath('+repr(str(finished))+').write_text("finished")\n')
            env=os.environ.copy()
            for key in list(env):
                if key.startswith('HARNESS_'): env.pop(key)
            env['HARNESS_REVIEWER_COMMAND']=json.dumps([sys.executable,str(runner)])
            proc=subprocess.Popen([sys.executable,str(ENTRY),'--state',str(root / 'state'),'mcp'], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
            try:
                deadline=time.monotonic()+6
                while not started.exists() and time.monotonic()<deadline: time.sleep(.03)
                self.assertTrue(started.exists(), 'reviewer did not start')
                proc.stdin.close(); proc.wait(timeout=6)
                time.sleep(.2)
                self.assertFalse(finished.exists(), 'reviewer continued after the server stopped')
                self.assertEqual(proc.returncode, 0)
            finally:
                if proc.poll() is None: proc.kill(); proc.wait()
                if not proc.stdin.closed: proc.stdin.close()
                proc.stderr.close()

    def test_hindsight_missing_configuration_is_not_faked(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            for name in ('HINDSIGHT_API_URL', 'HINDSIGHT_BANK_ID', 'HINDSIGHT_API_KEY'): env.pop(name, None)
            env['XDG_CONFIG_HOME'] = tmp
            result = subprocess.run([sys.executable, str(ENTRY), '--state', tmp, 'memory', 'recall'], input='where was it?', capture_output=True, text=True, timeout=20, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('HINDSIGHT_API_URL', result.stderr)
            self.assertEqual(result.stdout, '')
