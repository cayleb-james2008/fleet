"""A skill command the owner types must outlive compaction: real OpenCode, a fake local model, no account or spend.

Run explicitly: python3 tests/test_opencode_typed_skills.py
"""
from __future__ import annotations

import json
import time
import unittest

from opencode_sandbox import SealedOpenCode

PIN = 'The owner typed /'


class TypedSkillsTest(SealedOpenCode):
    def test_a_typed_skill_survives_compaction(self):
        session = self.session()
        before = self.turn(session, 'command', name='the-iter-above-all', text='/fleet Build the thing.')
        self.assertTrue('Build the thing.' in before)
        self.turn(session, 'compact')
        after = self.turn(session, 'prompt', text='Keep going.')
        self.assertFalse('Build the thing.' in after, 'the fixture must really drop the original request')
        for name in ('the-iter-above-all', 'fleet'):
            self.assertTrue(f'{PIN}{name} in this session' in after, f'/{name} was lost in compaction')

    def test_a_quoted_command_is_not_an_order(self):
        session = self.session()
        self.turn(session, 'prompt', text='The trace says it noted "/fleet" as a requirement. Why? /fleet is mine.')
        self.assertFalse(PIN in self.turn(session, 'prompt', text='Keep going.'))

    def test_a_worker_brief_that_repeats_the_command_starts_no_second_swarm(self):
        session = self.session()
        self.turn(session, 'prompt', text='/fleet DELEGATE one slice')
        for _ in range(60):  # workers run in the background
            worker = [json.dumps(body['messages']) for body in self.received if 'You are a subagent' in json.dumps(body['messages'])]
            if worker:
                break
            time.sleep(.1)
        self.assertTrue(worker and 'WORKER_BRIEF' in worker[0], 'the fixture must really start a worker')
        self.assertFalse(PIN in worker[-1])
        child = next(row['id'] for row in self.api(f'/api/session?parentID={session}')['data'] if row.get('parentID') == session)
        self.api(f'/api/experimental/session/{child}/wait', {})
        self.turn(child, 'prompt', text='/fleet FOLLOW_UP on that slice')
        follow_up = self.turn(child, 'prompt', text='Keep going.')
        self.assertTrue('FOLLOW_UP' in follow_up)
        self.assertFalse(PIN in follow_up, 'a follow-up to a worker was taken for the owner')

    def test_an_unknown_name_is_not_pinned(self):
        session = self.session()
        self.turn(session, 'prompt', text='/not-a-skill /fleet go')
        after = self.turn(session, 'prompt', text='Keep going.')
        self.assertTrue(PIN + 'fleet' in after)
        self.assertFalse(PIN + 'not-a-skill' in after)


if __name__ == '__main__':
    unittest.main()