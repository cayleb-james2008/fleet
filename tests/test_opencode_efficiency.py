"""What Fleet saves in every session, proven in the real OpenCode with a fake model: no account or spend.

Run explicitly: python3 tests/test_opencode_efficiency.py
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import time
import unittest

from opencode_sandbox import FLEET, SealedOpenCode

CLAUDE = {'providerID': 'plan', 'id': 'opus'}
OTHER = {'providerID': 'fixture', 'id': 'test'}
LONG = 'Builds things that work well. ' + 'Many more words about it. ' * 30


class UnitTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_plugin_parts(self):
        for name in ('test_opencode_efficiency.mjs', 'test_opencode_context.mjs'):
            run = subprocess.run(['node', str(FLEET / 'hooks' / name)], capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr[-2000:])


class EfficiencyTest(SealedOpenCode):
    skills = {'fleet': 'test', 'big': LONG, 'big-sister': LONG}
    twice = ('big',)

    def model_of_helper(self, agent: str, model: dict | None) -> str:
        session = self.session(model)
        self.turn(session, 'prompt', text=f'DELEGATE:{agent} one slice')
        chosen = self.helper(session)['model']
        return f"{chosen['providerID']}/{chosen['id']}#{chosen.get('variant', 'default')}"

    def test_a_helper_runs_on_the_model_for_its_job(self):
        self.assertEqual(self.model_of_helper('runner', CLAUDE), 'plan/haiku#default')
        self.assertEqual(self.model_of_helper('explore', CLAUDE), 'plan/haiku#default')
        self.assertEqual(self.model_of_helper('general', CLAUDE), 'plan/sonnet#high')
        self.assertEqual(self.model_of_helper('verifier', CLAUDE), 'plan/opus#default')

    def test_without_claude_helpers_stay_on_the_sessions_own_model(self):
        for agent in ('runner', 'general', 'verifier'):
            self.assertEqual(self.model_of_helper(agent, OTHER), 'fixture/test#default')
        self.assertEqual(self.model_of_helper('runner', None), 'fixture/test#default')  # nobody picked a model

    def test_a_builder_is_offered_only_the_cheaper_helpers(self):
        session = self.session(CLAUDE)
        self.turn(session, 'prompt', text='DELEGATE:general one slice')
        helper = self.helper(session)['id']
        self.api(f'/api/experimental/session/{helper}/wait', {})
        offered = {}
        for body in self.received:
            role = 'helper' if 'You are a subagent' in json.dumps(body['messages']) else 'lead'
            text = next((t['function']['description'] for t in body.get('tools', []) if t['function']['name'] == 'subagent'), '')
            offered[role] = {name for name in ('runner', 'explore', 'general', 'verifier', 'architect') if f'\n- {name}:' in text}
        self.assertEqual(offered['lead'], {'runner', 'explore', 'general', 'verifier', 'architect'})
        self.assertEqual(offered['helper'], {'runner', 'explore'})

    def test_wrap_up_outlives_a_summary_and_ends_with_new_work(self):
        session = self.session()
        self.turn(session, 'prompt', text='Build the thing.')
        self.turn(session, 'prompt', text='okay please just wrap up')
        self.turn(session, 'compact')
        after = self.turn(session, 'prompt', text='continue')
        self.assertIn('okay please just wrap up', after)
        self.assertIn('That is an order to end', after)
        self.turn(session, 'prompt', text='Now add a red shop.')
        self.turn(session, 'compact')
        self.assertNotIn('That is an order to end', self.turn(session, 'prompt', text='go'))

    def test_the_skill_list_keeps_its_budget(self):
        seen = self.turn(self.session(), 'prompt', text='hello')
        self.assertIn('Builds things that work well.', seen)
        self.assertLess(seen.count('Many more words'), 10)  # 60 without the budget
        self.assertIn('Also: big-sister.', seen)

    def test_a_reload_sends_no_long_list_to_a_session_at_work(self):
        session = self.session()
        self.turn(session, 'prompt', text='hello')
        asked = len(self.received)
        self.api(f'/api/session/{session}/prompt', {'text': 'SLEEP'})
        for _ in range(60):
            if len(self.received) > asked:
                break
            time.sleep(.05)
        time.sleep(.5)
        self.api('/api/location/reload', {})
        self.api(f'/api/experimental/session/{session}/wait', {})
        self.assertGreater(len(self.received), asked + 1)  # the step after the reload
        seen = json.dumps(self.received[-1]['messages'])
        self.assertIn('rested', seen)
        self.assertLess(seen.count('Many more words'), 10)
        self.assertIn('Also: big-sister.', self.turn(self.session(), 'prompt', text='hello'))


if __name__ == '__main__':
    unittest.main()