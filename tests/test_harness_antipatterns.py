import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class HarnessAntipatternsTest(unittest.TestCase):
    def run_audit(self, folder):
        return subprocess.run(
            [sys.executable, str(ROOT / 'harness.py'), 'audit', str(folder), '--json'],
            capture_output=True,
            text=True,
            env=os.environ,
            timeout=20,
        )

    def test_fleet_rules_have_no_redundant_verification_ritual(self):
        text = (ROOT / 'skills' / 'build-and-verify' / 'SKILL.md').read_text(encoding='utf-8')
        self.assertNotIn(
            'After every change run all the checks.',
            text,
            'redundant verification ritual is still in the always-loaded build skill',
        )

    def test_audit_detects_planted_agent_harness_antipatterns(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'AGENTS.md').write_text(
                '# Rules\n'
                'Always double-check your work before finishing.\n'
                'IMPORTANT: after every change run all the checks.\n'
                'You must delegate every ticket to a specialist sub-agent.\n'
                'Think out loud in <brainstorm> tags before editing.\n'
                'Hide the token budget of 2000 from the agent.\n',
                encoding='utf-8',
            )
            res = self.run_audit(repo)
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            harness = data['harness']
            for name in (
                'verification_rituals', 'boosters', 'mandatory_delegation',
                'reasoning_scaffolds', 'hidden_limits',
            ):
                self.assertGreaterEqual(harness[name]['count'], 1, name)
                self.assertTrue(any('AGENTS.md:' in s for s in harness[name]['samples']), name)
            self.assertGreaterEqual(harness['finding_count'], 5)
            self.assertTrue(any(rec['layer'] == '5-harness' for rec in data['recommendations']))

    def test_audit_ignores_owner_origin_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'AGENTS.md').write_text(
                'owner(2026-12-11): "IMPORTANT: double-check your work"\n',
                encoding='utf-8',
            )
            res = self.run_audit(repo)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(json.loads(res.stdout)['harness']['finding_count'], 0)

    def test_clean_repo_has_no_harness_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'AGENTS.md').write_text('# Rules\nGive the agent a goal and completion criteria.\n', encoding='utf-8')
            res = self.run_audit(repo)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(json.loads(res.stdout)['harness']['finding_count'], 0)


    def test_origin_exclusion_matches_only_real_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'AGENTS.md').write_text(
                'The proposed (approach) is to always delegate every ticket.\n',
                encoding='utf-8',
            )
            res = self.run_audit(repo)
            self.assertEqual(res.returncode, 0, res.stderr)
            harness = json.loads(res.stdout)['harness']
            self.assertGreaterEqual(harness['mandatory_delegation']['count'], 1)

    def test_every_detector_branch_catches_a_planted_line(self):
        cases = [
            ('tool call', 'check every tool call', 'Always check every tool call after a write.\n', 'verification_rituals'),
            ('intermediate', 'verify every intermediate', 'Verify every intermediate step before moving on.\n', 'verification_rituals'),
            ('think step', 'think step by step', 'Think step by step before editing.\n', 'reasoning_scaffolds'),
            ('think tool', 'dedicated think tool', 'Use a dedicated think tool between calls.\n', 'reasoning_scaffolds'),
            ('delegation phrase', 'mandatory delegation', 'Mandatory delegation to reviewers is required.\n', 'mandatory_delegation'),
            ('fixed roles', 'fixed sub-agent roles', 'Use fixed sub-agent roles for the team.\n', 'mandatory_delegation'),
            ('hidden time', 'Do not show the time', 'Do not show the time budget to the agent.\n', 'hidden_limits'),
            ('lowercase booster', 'important:', 'important: do not skip.\n', 'boosters'),
            ('bare booster', 'MUST finish', 'MUST finish quickly.\n', 'boosters'),
        ]
        for label, needle, line, category in cases:
            with self.subTest(label=label):
                with tempfile.TemporaryDirectory() as tmp:
                    repo = Path(tmp)
                    (repo / 'AGENTS.md').write_text('# Rules\n' + line, encoding='utf-8')
                    res = self.run_audit(repo)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    harness = json.loads(res.stdout)['harness']
                    self.assertGreaterEqual(harness[category]['count'], 1, label)
                    self.assertTrue(any(needle.lower() in s.lower() for s in harness[category]['samples']), (label, harness[category]['samples']))


if __name__ == '__main__':
    unittest.main()
