"""Tests for Code-Mode Forge + Feedback MCP tools and harness.py CLI wiring."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

import harness  # noqa: E402
from harness_runtime import forge, mcp_server  # noqa: E402


class McpForgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / 'state'
        self.state.mkdir()

    def _rpc(self, name, arguments):
        return mcp_server.handle(
            str(self.state),
            {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': arguments}},
        )

    def test_tools_list_exposes_code_mode_forge_and_feedback(self):
        res = mcp_server.handle(str(self.state), {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
        names = {t['name'] for t in res['result']['tools']}
        expected = {
            'forge_search', 'forge_list', 'forge_scaffold', 'forge_verify',
            'forge_run', 'forge_feedback', 'forge_stats',
            'feedback_record', 'feedback_summary',
        }
        self.assertTrue(expected <= names)

    def test_schema_validation_rejects_bad_integer_and_array_args(self):
        for name, args in (
            ('forge_search', {'query': 'x', 'limit': True}),
            ('forge_search', {'query': 'x', 'limit': 0}),
            ('forge_search', {'query': 'x', 'limit': 99}),
            ('forge_run', {'name': 'demo', 'args': 'not-a-list'}),
            ('forge_run', {'name': 'demo', 'args': [123]}),
            ('feedback_summary', {'days': 0}),
            ('feedback_summary', {'days': False}),
        ):
            with self.subTest(name=name, args=args):
                out = self._rpc(name, args)['result']
                self.assertTrue(out['isError'], out)

    def test_mcp_forge_full_lifecycle_and_feedback_routing(self):
        sc = self._rpc('forge_scaffold', {
            'name': 'demo-check',
            'template': 'tool-cli',
            'description': 'Demo forged tool for MCP tests',
            'domain': 'code',
            'action_tier': 'read',
        })
        self.assertFalse(sc['result']['isError'], sc)

        ver = self._rpc('forge_verify', {'name': 'demo-check'})
        self.assertFalse(ver['result']['isError'], ver)
        self.assertTrue(json.loads(ver['result']['content'][0]['text'])['ok'])

        lst = self._rpc('forge_list', {'include_drafts': True})
        self.assertFalse(lst['result']['isError'], lst)
        listed = json.loads(lst['result']['content'][0]['text'])
        self.assertTrue(any(item['name'] == 'demo-check' for item in listed))

        # Running before promotion fails cleanly with isError=True
        unpromoted = self._rpc('forge_run', {'name': 'demo-check', 'args': ['--json']})
        self.assertTrue(unpromoted['result']['isError'])

        forge.promote('demo-check', state_root=self.state)

        srch = self._rpc('forge_search', {'query': 'demo-check', 'limit': 5})
        self.assertFalse(srch['result']['isError'], srch)
        self.assertTrue(any(item['name'] == 'demo-check' for item in json.loads(srch['result']['content'][0]['text'])))

        run_res = self._rpc('forge_run', {'name': 'demo-check', 'args': ['--json']})
        self.assertFalse(run_res['result']['isError'], run_res)
        self.assertEqual(json.loads(run_res['result']['content'][0]['text'])['exit_code'], 0)

        stats = self._rpc('forge_stats', {'name': 'demo-check'})
        self.assertFalse(stats['result']['isError'], stats)

        fb = self._rpc('forge_feedback', {
            'name': 'demo-check',
            'note': 'describe flag returns zero',
            'kind': 'positive',
            'args': ['--describe'],
            'expect_exit': 0,
        })
        self.assertFalse(fb['result']['isError'], fb)

        # Record feedback via MCP across 1x -> 2x (lesson) -> 3x (proposal)
        env_patch = {
            'HARNESS_LESSONS': str(self.state / 'top-lessons.md'),
            'HARNESS_PROPOSALS': str(self.state / 'proposals.md'),
            'FLEET_VAULT': str(self.root / 'missing-vault'),
        }
        with mock.patch.dict(os.environ, env_patch):
            r1 = self._rpc('feedback_record', {'kind': 'friction', 'area': 'cli', 'summary': 'missing --json flag'})
            self.assertFalse(r1['result']['isError'], r1)
            self.assertEqual(json.loads(r1['result']['content'][0]['text'])['count'], 1)
            r2 = self._rpc('feedback_record', {'kind': 'friction', 'area': 'cli', 'summary': 'missing --json flag'})
            self.assertEqual(json.loads(r2['result']['content'][0]['text'])['routed_to'], 'lesson')
            r3 = self._rpc('feedback_record', {'kind': 'friction', 'area': 'cli', 'summary': 'missing --json flag'})
            self.assertEqual(json.loads(r3['result']['content'][0]['text'])['routed_to'], 'proposal')

        summary = self._rpc('feedback_summary', {'days': 30})
        self.assertFalse(summary['result']['isError'], summary)
        sdata = json.loads(summary['result']['content'][0]['text'])
        self.assertEqual(sdata['total'], 1)

    def test_harness_cli_routes_forge_feedback_and_audit_skills(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return mock.Mock(returncode=0)

        with mock.patch.object(harness.subprocess, 'run', fake_run):
            self.assertEqual(harness.main(['--state', str(self.state), 'forge', 'list']), 0)
            self.assertEqual(harness.main(['--state', str(self.state), 'feedback', 'summary']), 0)
            self.assertEqual(harness.main(['audit', '--skills', '--json', '.']), 0)

        self.assertTrue(calls[0][1].endswith('scripts/forge.py'))
        self.assertIn('--state', calls[0])
        self.assertEqual(calls[0][-1], 'list')
        self.assertTrue(calls[1][1].endswith('scripts/feedback.py'))
        self.assertEqual(calls[1][-1], 'summary')
        self.assertTrue(calls[2][1].endswith('scripts/env_audit.py'))
        self.assertEqual(calls[2][2:], ['--skills', '--json', '--', '.'])


if __name__ == '__main__':
    unittest.main()
