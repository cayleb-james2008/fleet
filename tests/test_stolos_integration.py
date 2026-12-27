"""Stolos (Fleet IDE) integration tests: install/dry-run/restore, status health check, guard probe & efficiency parser."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
import guard_probes  # noqa: E402
from harness_runtime.efficiency import history, losses, stolos_history  # noqa: E402

FAKE = '#!/bin/sh\nexit 0\n'


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/api/health':
            body = json.dumps({'ok': True, 'name': 'fleet-ide', 'version': '0.15.0'}).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args):
        pass


def _snapshot(root: Path) -> dict[str, tuple[str, str]]:
    out = {}
    for p in sorted(root.rglob('*')):
        rel = str(p.relative_to(root))
        if p.is_symlink():
            out[rel] = ('link', os.readlink(p))
        elif p.is_file():
            out[rel] = ('file', p.read_text(encoding='utf-8'))
    return out


class StolosIntegrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / 'home'
        self.home.mkdir()
        self.bin = self.base / 'bin'
        self.bin.mkdir()
        (self.bin / 'fleet-ide').write_text(FAKE, encoding='utf-8')
        (self.bin / 'fleet-ide').chmod(0o755)
        self.stolos_data = self.home / '.local' / 'share' / 'fleet-ide'
        self.stolos_data.mkdir(parents=True)
        (self.stolos_data / 'state.json').write_text(
            json.dumps({'version': 1, 'projects': [], 'sessions': [], 'settings': {'vaultPath': str(self.home / 'vault')}}),
            encoding='utf-8',
        )
        self.env = {
            'HOME': str(self.home),
            'PATH': f'{self.bin}:{self.home}/.local/bin:/usr/bin:/bin',
            'FLEET_IDE_DATA': str(self.stolos_data),
            'PYTHONDONTWRITEBYTECODE': '1',
        }

    def _run(self, script: str, *args: str, env_extra: dict[str, str] | None = None):
        return subprocess.run(
            [sys.executable, str(ROOT / 'scripts' / script), *args],
            env={**self.env, **(env_extra or {})},
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_install_stolos_dry_run_apply_and_restore(self):
        before = _snapshot(self.home)
        dry = self._run('install.py', '--apps', 'stolos', '--no-memory', '--dry-run', '--backup-dir', str(self.base / 'dry'))
        self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
        self.assertEqual(_snapshot(self.home), before)

        backup = self.base / 'backup'
        done = self._run('install.py', '--apps', 'stolos', '--no-memory', '--backup-dir', str(backup))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        mcp = json.loads((self.home / '.agents' / 'mcp.json').read_text(encoding='utf-8'))
        self.assertIn('fleet', mcp['mcpServers'])
        self.assertIn('harness.py', ' '.join(mcp['mcpServers']['fleet']['args']))
        state = json.loads((self.stolos_data / 'state.json').read_text(encoding='utf-8'))
        self.assertEqual(state['settings']['tools']['fleet'], 'always')

        undone = self._run('install.py', '--restore', str(backup))
        self.assertEqual(undone.returncode, 0, undone.stdout + undone.stderr)
        self.assertEqual(_snapshot(self.home), before)

    def test_status_reports_stolos_health_and_missing_mcp(self):
        done = self._run('install.py', '--apps', 'stolos', '--no-memory', '--backup-dir', str(self.base / 'b1'))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

        server = HTTPServer(('127.0.0.1', 0), _HealthHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)

        res = self._run('status.py', '--json', env_extra={'FLEET_IDE_PORT': str(port)})
        report = json.loads(res.stdout)
        by_name = {c['name']: c for c in report['checks']}
        self.assertEqual(by_name['stolos']['status'], 'ok', by_name['stolos'])
        self.assertIn('up v0.15.0', by_name['stolos']['detail'])
        harness_ids = [h['id'] for h in report['harnesses']]
        self.assertIn('stolos', harness_ids)

        (self.home / '.agents' / 'mcp.json').write_text('{"mcpServers": {}}', encoding='utf-8')
        missing = self._run('status.py', env_extra={'FLEET_IDE_PORT': str(port)}).stdout
        self.assertRegex(missing, r'stolos\s+MISSING\s+fleet MCP not configured')

    def test_guard_probe_checks_stolos_wiring(self):
        self._run('install.py', '--apps', 'stolos', '--no-memory', '--backup-dir', str(self.base / 'b2'))
        with mock.patch.dict(os.environ, self.env):
            res = guard_probes.check_stolos()
        self.assertTrue(res['ok'], res)

        (self.home / '.agents' / 'mcp.json').unlink()
        with mock.patch.dict(os.environ, self.env):
            bad = guard_probes.check_stolos()
        self.assertFalse(bad['ok'], bad)
        self.assertIn('fleet MCP', bad['detail'])

    def test_stolos_efficiency_parser_reads_jsonl_and_feeds_losses(self):
        t0 = 1_800_000_000
        (self.stolos_data / 'state.json').write_text(
            json.dumps({
                'version': 1,
                'projects': [{'id': 'p1', 'path': '/w/demo', 'name': 'demo', 'addedAt': t0 * 1000}],
                'sessions': [{
                    'id': 'ses_demo',
                    'projectId': 'p1',
                    'fxSessionId': None,
                    'title': 'Fix build',
                    'createdAt': t0 * 1000,
                    'updatedAt': (t0 + 60) * 1000,
                    'status': 'idle',
                    'connection': 'claude',
                    'model': 'claude-opus-4-6',
                    'turns': 1,
                }],
            }),
            encoding='utf-8',
        )
        sess_dir = self.stolos_data / 'sessions'
        sess_dir.mkdir(parents=True)
        events = [
            {'seq': 1, 'at': t0 * 1000, 'sessionId': 'ses_demo', 'type': 'user.message', 'data': {'turnId': 't1', 'text': 'Fix the build'}},
            {'seq': 2, 'at': (t0 + 1) * 1000, 'sessionId': 'ses_demo', 'type': 'turn.started', 'data': {'turnId': 't1'}},
            {'seq': 3, 'at': (t0 + 2) * 1000, 'sessionId': 'ses_demo', 'type': 'tool.call', 'data': {
                'tool': {'toolCallId': 'c1', 'name': 'shell', 'kind': 'execute', 'status': 'failed', 'rawInput': {'command': 'npm test'}, 'rawOutput': 'ERR'},
            }},
            {'seq': 4, 'at': (t0 + 15) * 1000, 'sessionId': 'ses_demo', 'type': 'helper', 'data': {'name': 'verifier', 'role': 'verifier', 'task': 'review diff'}},
            {'seq': 5, 'at': (t0 + 20) * 1000, 'sessionId': 'ses_demo', 'type': 'turn.ended', 'data': {
                'turnId': 't1', 'stopReason': 'end_turn',
                'usage': {'inputTokens': 50000, 'outputTokens': 1200, 'cachedReadTokens': 40000, 'cachedWriteTokens': 2000},
            }},
        ]
        (sess_dir / 'ses_demo.jsonl').write_text('\n'.join(json.dumps(e) for e in events) + '\n', encoding='utf-8')

        parsed = stolos_history.read(t0 - 60, t0 + 120, calls=True, root=self.stolos_data)
        self.assertIn('ses_demo', parsed.sessions)
        self.assertIn('ses_demo:helper:verifier', parsed.sessions)
        self.assertEqual(len(parsed.messages), 1)
        self.assertEqual(len(parsed.steps), 1)
        self.assertEqual(parsed.steps[0].fresh, 10000)
        self.assertEqual(parsed.steps[0].cache_read, 40000)
        self.assertEqual(parsed.steps[0].output, 1200)
        self.assertEqual(len(parsed.calls), 1)
        self.assertEqual(parsed.calls[0].error, 'ERR')

        # Also works seamlessly through history.read() when OpenCode DB does not exist.
        merged = history.read(t0 - 60, t0 + 120, path=self.base / 'missing-opencode.db', include_stolos=True, stolos_root=self.stolos_data)
        self.assertEqual(len(merged.steps), 1)
        with mock.patch.object(losses, '_oom_kills', lambda *_: []), mock.patch.object(losses, '_freezes', lambda: []):
            ledger, found = losses.find(merged)
        self.assertIsInstance(found, list)
        self.assertEqual(len(ledger.by_session['ses_demo']), 1)

    def test_stolos_parser_rejects_malformed_field_types(self):
        t0 = 1_800_000_000
        (self.stolos_data / 'state.json').write_text(
            json.dumps({
                'version': 1,
                'projects': [{'id': 'p1', 'path': '/w/bad'}],
                'sessions': [{'id': 'ses_bad', 'projectId': 'p1', 'title': 'Malformed', 'createdAt': 'bad'}],
            }),
            encoding='utf-8',
        )
        sess_dir = self.stolos_data / 'sessions'
        sess_dir.mkdir(parents=True)
        lines = [
            json.dumps({'at': 'bad', 'type': 'user.message', 'data': {'turnId': 't1', 'text': 'ignored'}}),
            json.dumps({'at': [123], 'type': 'turn.started', 'data': {'turnId': 't1'}}),
            json.dumps({'at': True, 'type': 'user.message', 'data': {'text': 'bool ts'}}),
            json.dumps({'at': {'ms': 1}, 'type': 'turn.started', 'data': {'turnId': 't_dict'}}),
            '{"at": NaN, "type": "user.message", "data": {"text": "nan ts"}}',
            '{"at": Infinity, "type": "turn.started", "data": {"turnId": "t_inf"}}',
            '{"at": ' + str((t0 + 5) * 1000) + ', "type": "turn.ended", "data": {"turnId": "t1", "usage": {"inputTokens": Infinity, "outputTokens": NaN, "cachedReadTokens": true, "cachedWriteTokens": [123]}}}',
            json.dumps({'at': (t0 + 10) * 1000, 'type': 'user.message', 'data': {'turnId': 't2', 'text': 'still works'}}),
            json.dumps({'at': (t0 + 11) * 1000, 'type': 'turn.started', 'data': {'turnId': 't2'}}),
            json.dumps({'at': (t0 + 15) * 1000, 'type': 'turn.ended', 'data': {'turnId': 't2', 'usage': {'inputTokens': 300, 'outputTokens': 50}}}),
        ]
        (sess_dir / 'ses_bad.jsonl').write_text('\n'.join(lines) + '\n', encoding='utf-8')

        parsed = stolos_history.read(t0 - 60, t0 + 120, calls=True, root=self.stolos_data)
        self.assertEqual(parsed.sessions['ses_bad'].began, 0.0)
        self.assertEqual([m.text for m in parsed.messages], ['still works'])
        by_id = {s.id: s for s in parsed.steps}
        self.assertEqual((by_id['ses_bad:t1'].fresh, by_id['ses_bad:t1'].output, by_id['ses_bad:t1'].cache_read, by_id['ses_bad:t1'].cache_write), (0, 0, 0, 0))
        self.assertEqual(by_id['ses_bad:t1'].start, t0 + 5)
        self.assertEqual((by_id['ses_bad:t2'].fresh, by_id['ses_bad:t2'].output), (300, 50))
        with mock.patch.object(losses, '_oom_kills', lambda *_: []), mock.patch.object(losses, '_freezes', lambda: []):
            ledger, found = losses.find(parsed)
        self.assertIsInstance(found, list)
        self.assertEqual(len(ledger.by_session['ses_bad']), 2)

        for bad in (True, False, None, 'bad', '', '12345', [123], {'a': 1}, -1, float('inf'), float('-inf'), float('nan'), 10 ** 400):
            self.assertIsNone(stolos_history._parse_ts(bad), repr(bad))
        self.assertEqual(stolos_history._parse_ts(t0 * 1000), float(t0))
        self.assertIsNotNone(stolos_history._parse_ts('2026-12-27T14:00:00Z'))
        for bad in (True, False, None, 'bad', [1], {}, -5, float('inf'), float('-inf'), float('nan')):
            self.assertEqual(stolos_history._num({'k': bad}, 'k'), 0, repr(bad))

        # Non-list projects/sessions in state.json should not raise TypeError.
        (self.stolos_data / 'state.json').write_text(json.dumps({'projects': 123, 'sessions': True}), encoding='utf-8')
        self.assertIn('ses_bad', stolos_history.read(t0 - 60, t0 + 120, root=self.stolos_data).sessions)


if __name__ == '__main__':
    unittest.main()
