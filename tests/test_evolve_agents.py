"""The loop's workers run locked down in a plain copy, on the models asked for."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import evolve  # noqa: E402
import evolve_agents  # noqa: E402
import evolve_ship  # noqa: E402


class WorkerTests(unittest.TestCase):
    def _events(self, text, tool_error=None):
        lines = [{'type': 'step_start', 'sessionID': 'ses_x'}]
        if tool_error:
            lines.append({'type': 'tool_use', 'sessionID': 'ses_x', 'part': {'tool': 'write', 'state': {'status': 'error', 'error': tool_error}}})
        lines.append({'type': 'text', 'sessionID': 'ses_x', 'part': {'text': text}})
        return '\n'.join(json.dumps(line) for line in lines)

    def test_workers_run_in_opencode_default_deny_in_a_plain_copy_and_edits_come_back(self):
        seen = []

        def fake(command, cwd=None, timeout=None, stdin=None, check=True, env=None):
            config = json.loads((Path(env['XDG_CONFIG_HOME']) / 'opencode' / 'opencode.jsonc').read_text(encoding='utf-8'))
            seen.append((command, config, stdin, Path(cwd)))
            self.assertFalse((Path(cwd) / '.git').exists(), 'workers never see git metadata')
            self.assertFalse((Path(cwd) / 'link.md').exists() or (Path(cwd) / 'link.md').is_symlink(), 'links are not copied')
            (Path(cwd) / 'notes.md').write_text('changed by the editor\n', encoding='utf-8')
            (Path(cwd) / 'new.md').write_text('new\n', encoding='utf-8')
            (Path(cwd) / 'gone.md').unlink()
            return subprocess.CompletedProcess(command, 0, self._events('done', tool_error='Permission denied: external_directory'), '')
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / 'work'
            (work / '.git').mkdir(parents=True)
            (work / '.git' / 'HEAD').write_text('ref: refs/heads/main\n', encoding='utf-8')
            (work / 'notes.md').write_text('original\n', encoding='utf-8')
            (work / 'gone.md').write_text('old\n', encoding='utf-8')
            (Path(tmp) / 'secret.txt').write_text('outside\n', encoding='utf-8')
            (work / 'link.md').symlink_to(Path(tmp) / 'secret.txt')
            with mock.patch.object(evolve_agents, 'run', fake), mock.patch.object(evolve_agents, 'scratch', lambda: Path(tmp) / 'scratch'):
                refusals = []
                self.assertEqual(evolve_agents.agent('p', str(work), role='editor', refusals=refusals), 'done')
            self.assertEqual((work / 'notes.md').read_text(encoding='utf-8'), 'changed by the editor\n')
            self.assertEqual((work / 'new.md').read_text(encoding='utf-8'), 'new\n')
            self.assertFalse((work / 'gone.md').exists())
            self.assertTrue((work / '.git' / 'HEAD').is_file(), 'the real checkout keeps its git metadata')
            self.assertTrue((work / 'link.md').is_symlink(), 'links in the real checkout are left alone')
        command, config, stdin, cwd = seen[0]
        self.assertNotEqual(cwd, work)
        self.assertEqual(command[:3], ['opencode', 'run', '--standalone'])
        self.assertIn('--archived', command)
        self.assertNotIn('-m', command)
        self.assertNotIn('claude', ' '.join(command))
        rules = config['permissions']
        self.assertEqual(rules[0], {'action': '*', 'resource': '*', 'effect': 'deny'})
        allowed = {r['action'] for r in rules if r['effect'] == 'allow'}
        self.assertIn('edit', allowed)
        self.assertFalse(allowed & {'shell', 'external_directory', 'webfetch', 'websearch', 'execute', 'task', 'subagent'})
        for tool in ('execute', 'automation_*', 'machine_*', 'opencode_*', 'generate_*'):
            self.assertIs(config['tools'][tool], False)
        self.assertEqual(stdin, 'p')
        self.assertEqual(refusals, ['Write'])
        for model_list in evolve_agents.CONFIG['models'].values():
            self.assertFalse(any('claude' in model or 'anthropic' in model for model in model_list), model_list)

    def test_a_copy_never_sits_inside_what_it_copies(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'a.md').write_text('a\n', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, 'would sit inside it'):
                evolve_agents.mirror(tmp, Path(tmp) / 'inner')

    def test_each_role_gets_only_its_own_tools(self):
        allowed = {role: {r['action'] for r in evolve_agents.worker_config(role)['permissions'] if r['effect'] == 'allow'}
                   for role in ('scout', 'editor', 'reviewer')}
        self.assertTrue({'webfetch', 'websearch'} <= allowed['scout'])
        self.assertFalse({'edit', 'write', 'patch'} & allowed['scout'])
        self.assertFalse({'edit', 'write', 'patch', 'webfetch', 'websearch'} & allowed['reviewer'])
        self.assertFalse({'webfetch', 'websearch'} & allowed['editor'])

    def test_a_used_up_model_hands_the_call_to_the_next(self):
        models = []
        cfg = {**evolve_agents.CONFIG, 'models': {**evolve_agents.CONFIG['models'], 'scout': ['vendor/s1', 'vendor/s2']}}

        def fake(command, cwd=None, timeout=None, stdin=None, check=True, env=None):
            models.append(command[command.index('-m') + 1])
            if len(models) == 1:
                return subprocess.CompletedProcess(command, 1, '', 'Error: key is out of allowance for this window')
            return subprocess.CompletedProcess(command, 0, self._events('ok'), '')
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(evolve_agents.CONFIG, cfg), \
                mock.patch.object(evolve_agents, 'run', fake), \
                mock.patch.object(evolve_agents, 'scratch', lambda: Path(tmp) / 'scratch'):
            self.assertEqual(evolve_agents.agent('p', tmp, role='scout'), 'ok')
        self.assertEqual(models, ['vendor/s1', 'vendor/s2'])

    def test_structured_replies_are_parsed_checked_and_retried_once(self):
        replies = iter(['no json here', 'Here: ```json\n{"verdict": "approve", "reasons": ["fine"]}\n```'])
        sessions = []

        def fake(command, cwd=None, timeout=None, stdin=None, check=True, env=None):
            sessions.append(command[command.index('--session') + 1] if '--session' in command else None)
            return subprocess.CompletedProcess(command, 0, self._events(next(replies)), '')
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(evolve_agents, 'run', fake), \
                mock.patch.object(evolve_agents, 'scratch', lambda: Path(tmp) / 'scratch'):
            verdict = evolve_agents.agent('p', tmp, role='reviewer', schema=evolve_ship.VERDICT_SCHEMA)
        self.assertEqual(verdict, {'verdict': 'approve', 'reasons': ['fine']})
        self.assertEqual(sessions, [None, 'ses_x'])
        self.assertTrue(evolve_agents.schema_errors({'verdict': 'maybe', 'reasons': []}, evolve_ship.VERDICT_SCHEMA))
        self.assertTrue(evolve_agents.schema_errors({'findings': [{'area': 'x'}]}, evolve.FINDINGS_SCHEMA))
        self.assertEqual(evolve_agents.schema_errors({'findings': []}, evolve.FINDINGS_SCHEMA), [])

    def test_shipped_config_has_no_default_models_and_omits_m_flag(self):
        self.assertEqual(evolve_agents.CONFIG.get('models'), {'scout': [], 'editor': [], 'reviewer': []})
        self.assertEqual(evolve_agents.CONFIG.get('cross_family_reviewer'), [])
        self.assertEqual(evolve_agents._role_models('scout'), [None])
        self.assertEqual(evolve_agents.reviewer_models(), [None])

        cmds = []

        def fake_run(command, **kwargs):
            if command and command[0] == 'opencode':
                cmds.append(command)
                out = json.dumps({'type': 'text', 'sessionID': 's1', 'part': {'text': '{"verdict": "approve", "reasons": ["ok"]}'}}) + '\n'
                return mock.Mock(returncode=0, stdout=out, stderr='')
            return mock.Mock(returncode=0, stdout='', stderr='')

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / 'repo'
            work.mkdir()
            (work / 'CORE.md').write_text('# Core\n', encoding='utf-8')
            with mock.patch.object(evolve_agents, 'scratch', lambda: Path(tmp) / 'scratch'), \
                 mock.patch.object(evolve_agents, 'run', side_effect=fake_run):
                verdict = evolve_agents._agent_once('review diff', work, role='reviewer', model=None, schema=evolve_ship.VERDICT_SCHEMA, refusals=None)
        self.assertEqual(verdict['verdict'], 'approve')
        self.assertEqual(len(cmds), 1)
        self.assertNotIn('-m', cmds[0])

        asked_args = []

        def fake_once(message, cwd, *, role, model, schema, refusals):
            asked_args.append((role, model))
            return {'verdict': 'approve', 'reasons': ['ok']}

        with mock.patch.multiple(evolve_ship, _agent_once=fake_once, git=lambda repo, *a, **k: 'diff --git a/x b/x\n'):
            approvals = evolve_ship.review('.', [], editor_model='')
        self.assertEqual(asked_args, [('reviewer', None)])
        self.assertEqual(approvals, ['session-default'])

    def test_run_model_flags_reach_the_workers_and_end_with_the_run(self):
        seen = []

        def fake_evolve(candidate, why):
            seen.append((evolve_agents._role_models('editor'), evolve_agents.reviewer_models('a/b')))
            return 0
        with mock.patch.object(evolve, 'evolve', fake_evolve):
            self.assertEqual(evolve.main(['run', '--model', 'a/b', '--reviewer-model', 'c/d']), 0)
        self.assertEqual(seen, [(['a/b'], ['c/d'])])
        self.assertEqual((evolve_agents._role_models('editor'), evolve_agents.reviewer_models()), ([None], [None]))


if __name__ == '__main__':
    unittest.main()
