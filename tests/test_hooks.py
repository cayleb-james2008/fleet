"""Tests for portable cross-app SessionStart (`decisions_hook.py`) and Stop (`stop_gate.py`) hooks."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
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

    def test_game_preset_is_selected_by_project_and_not_a_sibling(self):
        projects = Path(self.tmp.name) / 'projects'
        book = projects / 'open-ro' / 'playbook' / 'presets'
        book.mkdir(parents=True)
        (book / 'untitled-anime-card-game.md').write_text('UACG 740x1024 Pinterest', encoding='utf-8')
        (book / 'anime-card-legends.md').write_text('ACL 4x3 Pinterest', encoding='utf-8')
        self.env['FLEET_PROJECTS_ROOT'] = str(projects)
        for project, expected, excluded in (
            ('untitled-anime-card-game-v2', 'UACG 740x1024', 'ACL 4x3'),
            ('anime-card-legends', 'ACL 4x3', 'UACG 740x1024'),
        ):
            sub = projects / project / 'src'
            sub.mkdir(parents=True)
            result = self.run_hook('--format', 'opencode', payload={'cwd': str(sub)})
            ctx = json.loads(result.stdout)['context']
            self.assertIn(expected, ctx)
            self.assertNotIn(excluded, ctx)
        other = projects / 'another-game'
        other.mkdir()
        result = self.run_hook('--format', 'opencode', payload={'cwd': str(other)})
        self.assertNotIn('UACG 740x1024', json.loads(result.stdout)['context'])

    def test_missing_game_preset_is_visible_not_silent(self):
        projects = Path(self.tmp.name) / 'projects'
        game = projects / 'anime-card-legends'
        game.mkdir(parents=True)
        self.env['FLEET_PROJECTS_ROOT'] = str(projects)
        result = self.run_hook('--format', 'opencode', payload={'cwd': str(game)})
        self.assertIn('GAME PRESET MISSING', json.loads(result.stdout)['context'])

    def test_detached_game_worktrees_keep_their_own_preset(self):
        projects = Path(self.tmp.name) / 'projects'
        book = projects / 'open-ro' / 'playbook' / 'presets'
        book.mkdir(parents=True)
        self.env['FLEET_PROJECTS_ROOT'] = str(projects)
        for game, preset, marker, other in (
            ('untitled-anime-card-game-v2', 'untitled-anime-card-game.md', 'UACG_UNIQUE', 'ACL_UNIQUE'),
            ('anime-card-legends', 'anime-card-legends.md', 'ACL_UNIQUE', 'UACG_UNIQUE'),
        ):
            root = projects / game
            root.mkdir()
            (book / preset).write_text(marker, encoding='utf-8')
            subprocess.run(['git', 'init', '-q', str(root)], check=True, timeout=10)
            (root / 'fixture.txt').write_text('fixture', encoding='utf-8')
            subprocess.run(['git', '-C', str(root), 'add', 'fixture.txt'], check=True, timeout=10)
            subprocess.run(['git', '-C', str(root), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'fixture'], check=True, timeout=10)
            worktree = Path(self.tmp.name) / ('delegated-' + game)
            subprocess.run(['git', '-C', str(root), 'worktree', 'add', '--detach', '-q', str(worktree)], check=True, timeout=10)
            nested = worktree / 'nested'
            nested.mkdir()
            result = self.run_hook('--format', 'opencode', payload={'cwd': str(nested)})
            self.assertEqual(result.returncode, 0, result.stderr)
            context = json.loads(result.stdout)['context']
            self.assertIn(marker, context)
            self.assertNotIn(other, context)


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

    def loop(self, body, age=0):
        folder = self.proj / '.loop'
        folder.mkdir()
        (folder / 'verify').write_text(f'#!/bin/bash\n{body}\n')
        (folder / 'verify').chmod(0o755)
        (folder / 'STATE.md').write_text('status: running\n')
        os.utime(folder / 'STATE.md', (time.time() - age,) * 2)

    def test_a_loop_nobody_wrote_to_for_a_day_is_over(self):
        self.loop('exit 3', age=25 * 3600)
        payload = {'cwd': str(self.proj), 'sessionID': 's'}
        self.assertEqual(self.run_gate('opencode', payload), {'blocked': False})
        os.utime(self.proj / '.loop' / 'STATE.md')
        self.assertIn('exit 3', self.run_gate('opencode', payload)['reason'])

    def test_a_check_over_its_time_ends_with_all_it_started(self):
        late = self.root / 'late'
        self.loop(f'(sleep 1.5; touch "{late}") & wait')
        code = (f'import sys; sys.path.insert(0, {str(STOP_GATE.parent)!r}); import stop_gate; stop_gate.VERIFY_TIMEOUT_SECS = .3; '
                f'print(stop_gate.evaluate({{"cwd": {str(self.proj)!r}}}, "opencode")["reason"])')
        done = subprocess.run([sys.executable, '-c', code], env=self.env, capture_output=True, text=True, timeout=15)
        self.assertIn('timed out', done.stdout, done.stderr)
        time.sleep(1.6)
        self.assertFalse(late.exists())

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
