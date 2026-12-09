"""Tests for portable cross-app SessionStart (`decisions_hook.py`) and Stop (`stop_gate.py`) hooks."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DECISIONS_HOOK = ROOT / 'scripts' / 'decisions_hook.py'
STOP_GATE = ROOT / 'scripts' / 'stop_gate.py'


class DecisionsHookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / 'state'
        self.state.mkdir()
        self.decisions = self.state / 'decisions.md'
        self.lessons = self.state / 'top-lessons.md'
        self.decisions.write_text('# Decisions\n- Always verify real output.\n', encoding='utf-8')
        self.lessons.write_text(
            '# Top lessons\n\n- [3x, 2026-12-09] Run tests after the final edit.\n',
            encoding='utf-8',
        )
        self.env = {
            **os.environ,
            'HARNESS_DECISIONS': str(self.decisions),
            'HARNESS_LESSONS': str(self.lessons),
            'HARNESS_NO_HINDSIGHT': '1',
            'PYTHONDONTWRITEBYTECODE': '1',
        }

    def run_hook(self, *args, payload=None):
        stdin_text = json.dumps(payload) if payload is not None else ''
        return subprocess.run(
            [sys.executable, str(DECISIONS_HOOK), *args],
            input=stdin_text,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def test_claude_antigravity_and_opencode_formats(self):
        c = self.run_hook('--format', 'claude', payload={'cwd': str(ROOT)})
        self.assertEqual(c.returncode, 0, c.stderr)
        c_doc = json.loads(c.stdout)
        self.assertEqual(c_doc['hookSpecificOutput']['hookEventName'], 'SessionStart')
        ctx = c_doc['hookSpecificOutput']['additionalContext']
        self.assertIn('Always verify real output.', ctx)
        self.assertIn('Run tests after the final edit.', ctx)
        self.assertIn('PROMOTE READY', ctx)

        a = self.run_hook('--format', 'antigravity', payload={'workspacePaths': [str(ROOT)]})
        self.assertEqual(a.returncode, 0, a.stderr)
        a_doc = json.loads(a.stdout)
        a_msg = a_doc['injectSteps'][0]['systemMessage']['systemMessage']
        self.assertIn('Always verify real output.', a_msg)
        self.assertIn('PROMOTE READY', a_msg)

        o = self.run_hook('--format', 'opencode', payload={'cwd': str(ROOT)})
        self.assertEqual(o.returncode, 0, o.stderr)
        o_doc = json.loads(o.stdout)
        self.assertIn('Always verify real output.', o_doc['context'])
        self.assertIn('FLEET WATCH PANE', o_doc['context'])
        self.assertIn('conversationId=<root-id>', o_doc['context'])

    def test_recent_evolve_shipped_line_is_surfaced(self):
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
        (self.state / 'evolve').mkdir()
        (self.state / 'evolve' / 'log.md').write_text(
            f'- {stamp} SHIPPED: v3.1.0 abc12345: tightened verification\n',
            encoding='utf-8',
        )
        res = self.run_hook('--format', 'opencode', payload={'cwd': str(ROOT)})
        self.assertEqual(res.returncode, 0, res.stderr)
        ctx = json.loads(res.stdout)['context']
        self.assertIn('RECENT HARNESS UPDATE', ctx)
        self.assertIn('v3.1.0', ctx)


class StopGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.proj = self.root / 'proj'
        self.proj.mkdir()
        (self.proj / '.git').mkdir()
        self.state_dir = self.root / 'stop-state'
        self.env = {
            **os.environ,
            'STOP_GATE_STATE_DIR': str(self.state_dir),
            'PYTHONDONTWRITEBYTECODE': '1',
        }

    def run_gate(self, fmt, payload):
        res = subprocess.run(
            [sys.executable, str(STOP_GATE), '--format', fmt],
            input=json.dumps(payload),
            env=self.env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_inactive_without_contract(self):
        self.assertEqual(self.run_gate('antigravity', {'cwd': str(self.proj), 'conversationId': 'c1'}), {})
        self.assertEqual(self.run_gate('claude', {'cwd': str(self.proj), 'session_id': 's1'}), {})
        self.assertEqual(self.run_gate('opencode', {'cwd': str(self.proj), 'conversationId': 'o1'}), {'blocked': False})

    def test_active_contract_blocks_across_formats_and_caps_at_two(self):
        harness = self.proj / '.harness'
        harness.mkdir()
        contract = harness / 'contract.json'
        contract.write_text(json.dumps({
            'active': True,
            'verify_cmd': 'exit 1',
            'features': [{'id': 'F1', 'desc': 'passes check', 'passes': False}],
        }), encoding='utf-8')

        ag1 = self.run_gate('antigravity', {
            'cwd': str(self.proj), 'conversationId': 'c-ag',
            'terminationReason': 'NO_TOOL_CALL', 'continuationActive': False,
        })
        self.assertEqual(ag1['decision'], 'continue')
        self.assertIn('1/2', ag1['reason'])

        ag2 = self.run_gate('antigravity', {
            'cwd': str(self.proj), 'conversationId': 'c-ag',
            'terminationReason': 'NO_TOOL_CALL', 'continuationActive': True,
        })
        self.assertEqual(ag2['decision'], 'continue')
        self.assertIn('2/2', ag2['reason'])

        ag3 = self.run_gate('antigravity', {
            'cwd': str(self.proj), 'conversationId': 'c-ag',
            'terminationReason': 'NO_TOOL_CALL', 'continuationActive': True,
        })
        self.assertEqual(ag3, {})

        cl1 = self.run_gate('claude', {'cwd': str(self.proj), 'session_id': 'c-cl', 'stop_hook_active': False})
        self.assertEqual(cl1['decision'], 'block')
        self.assertIn('1/2', cl1['reason'])

        oc1 = self.run_gate('opencode', {'cwd': str(self.proj), 'conversationId': 'c-oc'})
        self.assertTrue(oc1['blocked'])
        self.assertIn('1/2', oc1['reason'])

        # Passing contract allows clean stop
        contract.write_text(json.dumps({
            'active': True,
            'verify_cmd': 'true',
            'features': [{'id': 'F1', 'desc': 'passes check', 'passes': True}],
        }), encoding='utf-8')
        self.assertEqual(self.run_gate('antigravity', {'cwd': str(self.proj), 'conversationId': 'c-ok'}), {})
        self.assertEqual(self.run_gate('opencode', {'cwd': str(self.proj), 'conversationId': 'c-ok'}), {'blocked': False})

    def test_unsafe_verify_cmd_is_refused(self):
        harness = self.proj / '.harness'
        harness.mkdir()
        for bad in ('rm -rf /', 'git push --force origin main', 'cat .env'):
            (harness / 'contract.json').write_text(json.dumps({'active': True, 'verify_cmd': bad}), encoding='utf-8')
            out = self.run_gate('claude', {'cwd': str(self.proj), 'session_id': 'unsafe'})
            self.assertEqual(out['decision'], 'block', bad)
            self.assertIn('Refused unsafe contract verify_cmd', out['reason'])


if __name__ == '__main__':
    unittest.main()
