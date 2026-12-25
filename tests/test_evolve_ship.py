"""Cold review, the golden tasks, landing on main and the app refresh."""
import json
import os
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
import evolve_gate  # noqa: E402
import evolve_ship  # noqa: E402


class RefreshTests(unittest.TestCase):
    def test_installed_copy_is_checked_even_when_its_command_is_not_on_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / '.agents').mkdir()
            (home / '.agents' / 'AGENTS.md').write_text((ROOT / 'CORE.md').read_text(encoding='utf-8'), encoding='utf-8')
            env = {'HOME': tmp, 'CODEX_HOME': str(home / '.codex'), 'XDG_CONFIG_HOME': str(home / '.config')}
            with mock.patch.dict(os.environ, env), mock.patch.object(evolve_ship, 'run'), \
                    mock.patch.object(evolve_ship.shutil, 'which', return_value=None):
                evolve_ship.refresh_apps('9.9.9', home / 'run')
                (home / '.gemini' / 'config' / 'plugins' / 'fleet').mkdir(parents=True)
                (home / '.codex' / 'plugins' / 'cache' / 'fleet-local').mkdir(parents=True)
                with self.assertRaisesRegex(RuntimeError, 'codex, antigravity'):
                    evolve_ship.refresh_apps('9.9.9', home / 'run')

    def test_opencode_links_are_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / '.agents').mkdir()
            shared = home / '.agents' / 'AGENTS.md'
            shared.write_text((ROOT / 'CORE.md').read_text(encoding='utf-8'), encoding='utf-8')
            opencode = home / '.config' / 'opencode'
            (opencode / 'skills').mkdir(parents=True)
            (opencode / 'AGENTS.md').symlink_to(shared)
            for skill in (ROOT / 'skills').iterdir():
                (opencode / 'skills' / skill.name).symlink_to(skill)
            env = {'HOME': tmp, 'CODEX_HOME': str(home / '.codex'), 'XDG_CONFIG_HOME': str(home / '.config')}
            with mock.patch.dict(os.environ, env), mock.patch.object(evolve_ship, 'run'), \
                    mock.patch.object(evolve_ship.shutil, 'which', return_value=None):
                evolve_ship.refresh_apps('9.9.9', home / 'run')
                (opencode / 'skills' / 'agent-security').unlink()
                with self.assertRaisesRegex(RuntimeError, 'opencode'):
                    evolve_ship.refresh_apps('9.9.9', home / 'run')


class ReviewAndRatchetTests(unittest.TestCase):
    def _review(self, verdicts):
        asked = []

        def once(message, cwd, *, role, model, schema, refusals):
            asked.append(model)
            outcome = verdicts[model]
            if outcome == 'used up':
                raise evolve_agents.OutOfAllowance('used up')
            return {'verdict': outcome, 'reasons': [f'{model} says {outcome}']}
        with mock.patch.multiple(evolve_ship, _agent_once=once, git=lambda repo, *a, **k: 'diff --git a/x b/x\n'):
            return evolve_ship.review('.', []), asked

    def test_two_reviewer_models_must_both_approve(self):
        first, second = 'vendor/r1', 'vendor/r2'
        cfg = {**evolve_agents.CONFIG, 'models': {**evolve_agents.CONFIG['models'], 'reviewer': [first, second]}}
        with mock.patch.dict(evolve_agents.CONFIG, cfg):
            self.assertEqual(self._review({first: 'approve', second: 'approve'})[0], [first, second])
            with self.assertRaisesRegex(evolve_gate.Rejected, f'reviewer {second} rejected'):
                self._review({first: 'approve', second: 'reject'})
            with self.assertRaisesRegex(evolve_gate.Rejected, r'approval from 2 reviewer\(s\)'):
                self._review({first: 'approve', second: 'used up'})

    def test_cross_family_review_isolation_excludes_editor_model(self):
        cfg = {
            **evolve_agents.CONFIG,
            'models': {'scout': ['family-a/m1'], 'editor': ['family-a/m1'], 'reviewer': ['family-a/m1', 'family-b/m2']},
            'cross_family_reviewer': ['family-c/m3'],
        }
        with mock.patch.dict(evolve_agents.CONFIG, cfg):
            candidates = evolve_agents.reviewer_models('family-a/m1')
            self.assertNotIn('family-a/m1', candidates)
            self.assertIn('family-c/m3', candidates)
            self.assertIn('family-b/m2', candidates)
            self.assertEqual(candidates[0], 'family-c/m3')

            asked = []

            def fake_once(message, cwd, *, role, model, schema, refusals):
                asked.append(model)
                return {'verdict': 'approve', 'reasons': ['ok']}

            with mock.patch.multiple(evolve_ship, _agent_once=fake_once, git=lambda repo, *a, **k: 'diff --git a/x b/x\n'):
                approvals = evolve_ship.review('.', [], editor_model='family-a/m4')
            self.assertEqual(len(approvals), 2)
            self.assertNotIn('family-a/m4', approvals)
            self.assertEqual(asked, ['family-c/m3', 'family-b/m2'])

    def test_ratchet_gate_scores_skills_when_skills_edited(self):
        seen_calls = []

        class FakeRatchet:
            KERNEL = ROOT / 'CORE.md'

            @staticmethod
            def vault_root():
                return ROOT

            @staticmethod
            def build_kernel(core, owner):
                return '# K\n'

            @staticmethod
            def run_suite(kernel, mode, out, trials=1, **kwargs):
                seen_calls.append(kwargs.get('skills_dir'))
                return {'results': []}

            @staticmethod
            def compare(base, cand):
                return {'keep': True, 'reasons': []}

            @staticmethod
            def log(verdict, why, what):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / 'work'
            (work / 'skills' / 'demo').mkdir(parents=True)
            (work / 'CORE.md').write_text('# Core\n', encoding='utf-8')
            folder = Path(tmp) / 'folder'
            folder.mkdir()
            with mock.patch.dict(sys.modules, {'ratchet': FakeRatchet}), \
                    mock.patch.object(evolve_ship, 'changes', lambda w: [('M', 'skills/demo/SKILL.md')]):
                evolve_ship.ratchet_gate(work, folder, 'improve skill')
        self.assertEqual(seen_calls[0], ROOT / 'skills')
        self.assertEqual(seen_calls[1], work / 'skills')

    def test_ratchet_gate_passes_holdout_dir_when_present(self):
        seen_holdouts = []

        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / 'vault'
            holdout = vault / 'holdout-evals'
            holdout.mkdir(parents=True)
            env_holdout = Path(tmp) / 'env-holdout'
            env_holdout.mkdir(parents=True)

            class FakeRatchet:
                KERNEL = ROOT / 'CORE.md'

                @staticmethod
                def vault_root():
                    return vault

                @staticmethod
                def build_kernel(core, owner):
                    return '# K\n'

                @staticmethod
                def run_suite(kernel, mode, out, trials=1, **kwargs):
                    seen_holdouts.append(kwargs.get('holdout_dir'))
                    return {'results': []}

                @staticmethod
                def compare(base, cand):
                    return {'keep': True, 'reasons': []}

                @staticmethod
                def log(verdict, why, what):
                    pass

            work = Path(tmp) / 'work'
            (work / 'skills' / 'demo').mkdir(parents=True)
            (work / 'CORE.md').write_text('# Core\n', encoding='utf-8')
            folder = Path(tmp) / 'folder'
            folder.mkdir()

            with mock.patch.dict(sys.modules, {'ratchet': FakeRatchet}), \
                    mock.patch.dict(os.environ, {}, clear=False), \
                    mock.patch.object(evolve_ship, 'changes', lambda w: [('M', 'CORE.md')]):
                os.environ.pop('FLEET_HOLDOUT_EVALS', None)
                evolve_ship.ratchet_gate(work, folder, 'improve core')
            self.assertEqual(seen_holdouts, [holdout, holdout])

            seen_holdouts.clear()
            with mock.patch.dict(sys.modules, {'ratchet': FakeRatchet}), \
                    mock.patch.dict(os.environ, {'FLEET_HOLDOUT_EVALS': str(env_holdout)}), \
                    mock.patch.object(evolve_ship, 'changes', lambda w: [('M', 'CORE.md')]):
                evolve_ship.ratchet_gate(work, folder, 'improve core')
            self.assertEqual(seen_holdouts, [env_holdout, env_holdout])

    def test_review_injects_merge_danger_and_conditional_security_axis(self):
        captured = []

        def fake_once(message, cwd, *, role, model, schema, refusals):
            captured.append(message)
            return {'verdict': 'approve', 'reasons': ['[spec] ok', '[standards] ok']}

        low_diff = 'diff --git a/skills/fleet/SKILL.md b/skills/fleet/SKILL.md\n+small note\n'
        with mock.patch.multiple(evolve_ship, _agent_once=fake_once, git=lambda repo, *a, **k: low_diff):
            evolve_ship.review('.', [])
        self.assertIn('<merge-danger>', captured[0])
        self.assertIn('"door_type": "2-way"', captured[0])
        self.assertIn('<review-axes>\nspec, standards\n</review-axes>', captured[0])

        captured.clear()
        high_diff = 'diff --git a/CORE.md b/CORE.md\n+Never store password or secret tokens.\n'
        with mock.patch.multiple(evolve_ship, _agent_once=fake_once, git=lambda repo, *a, **k: high_diff):
            evolve_ship.review('.', [])
        self.assertIn('"door_type": "1-way"', captured[0])
        self.assertIn('<review-axes>\nspec, standards, security\n</review-axes>', captured[0])

        def inconsistent_once(message, cwd, *, role, model, schema, refusals):
            return {'verdict': 'approve', 'axes': {'spec': 'pass', 'standards': 'pass', 'security': 'fail'}, 'reasons': ['leak']}

        with mock.patch.multiple(evolve_ship, _agent_once=inconsistent_once, git=lambda repo, *a, **k: high_diff):
            with self.assertRaisesRegex(evolve_gate.Rejected, 'failed axes: security'):
                evolve_ship.review('.', [])


class SavedChangeIntegrationTests(unittest.TestCase):
    """Real git: a change saved while main moved is applied to the new main, judged again, committed and landed."""

    def test_a_saved_change_lands_on_a_main_that_moved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, state = root / 'repo', root / 'state'
            (repo / 'skills' / 'x').mkdir(parents=True)
            env = {'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.invalid',
                   'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@example.invalid'}

            def g(*args):
                return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, text=True,
                                      env={**os.environ, **env}).stdout
            (repo / 'plugin.json').write_text('{\n  "version": "1.0.0"\n}\n', encoding='utf-8')
            (repo / 'skills' / 'x' / 'SKILL.md').write_text('# X\nold advice\n', encoding='utf-8')
            (repo / 'b.md').write_text('b\n', encoding='utf-8')
            g('init', '-q', '-b', 'main')
            g('add', '-A')
            g('commit', '-q', '-m', 'base')
            (repo / 'skills' / 'x' / 'SKILL.md').write_text('# X\nbetter advice\n', encoding='utf-8')
            saved = root / 'ready.diff'
            saved.write_text(g('diff'), encoding='utf-8')
            g('checkout', '--', '.')
            (repo / 'b.md').write_text('b from another session\n', encoding='utf-8')
            g('commit', '-qam', 'owner work')
            (state / 'evolve').mkdir(parents=True)
            (state / 'evolve' / 'state.json').write_text(json.dumps({'failures': 0, 'areas': {}, 'shipped': [], 'pending': [
                {'diff': str(saved), 'summary': 'better advice', 'findings': [], 'since': '20261212-000000'}]}), encoding='utf-8')
            # ship() lands from its own module: the checkout, its tests and the app refresh are swapped there too
            with mock.patch.dict(os.environ, env), mock.patch.multiple(
                    evolve_ship, REPO=repo, run_tests=lambda work: None, refresh_apps=lambda version, folder: None), mock.patch.multiple(
                    evolve, REPO=repo, state_dir=lambda: state, scratch=lambda: root / 'scratch',
                    refresh_apps=lambda version, folder: None, gate=lambda *a: [], run_tests=lambda work: None,
                    ratchet_gate=lambda *a: None, review=lambda *a: ['m1', 'm2'], tidy=lambda work: None,
                    acknowledge=lambda s: None):
                self.assertEqual(evolve.evolve(), 0)
            log = (state / 'evolve' / 'log.md').read_text(encoding='utf-8')
            self.assertIn('SHIPPED: v1.0.1', log)
            self.assertEqual((repo / 'skills' / 'x' / 'SKILL.md').read_text(encoding='utf-8'), '# X\nbetter advice\n')
            self.assertEqual((repo / 'b.md').read_text(encoding='utf-8'), 'b from another session\n')
            self.assertIn('"version": "1.0.1"', (repo / 'plugin.json').read_text(encoding='utf-8'))
            self.assertEqual(g('status', '--porcelain'), '')
            self.assertEqual(g('branch', '--list', 'evolve/*'), '')
            self.assertEqual(json.loads((state / 'evolve' / 'state.json').read_text(encoding='utf-8'))['pending'], [])


if __name__ == '__main__':
    unittest.main()
