"""What a chat is told, in the format of each app."""
import json, unittest
from base import Home


class Prompt(Home):
    def test_the_project_and_the_rules_come_once(self):
        ask = lambda text: self.hook('prompt', 'opencode', {'sessionID': 's', 'prompt': text, 'cwd': str(self.home)})['say']
        first = ask('the hatchery page has a dead button')
        self.assertIn('projects/shop-game.md', first); self.assertIn('Every button does something', first)
        self.assertIn('Say what is modeled', first)  # the money page belongs to this project's work
        self.assertEqual(ask('and make that button bigger on the hatchery page'), '')
        self.assertEqual(ask('continue'), '')

    def test_a_project_made_with_a_tool_wins_over_the_tool(self):
        find = self.use('projects').find_projects; names = lambda *a: [p.stem for p in find(self.vault, *a)]
        self.assertEqual(names('use the bench to finish the egg game')[0], 'shop-game')
        self.assertEqual(names('the bench is slow'), ['workbench']); self.assertEqual(names('fix it', '/home/u/code/shop-game'), ['shop-game']); self.assertEqual(names('fix it', '/home/u/elsewhere'), [])

    def test_a_word_added_to_a_nickname_still_finds_the_project(self):
        (self.vault / 'projects/lantern-quest.md').write_text('---\naka: the lantern game\n---\n# Lantern quest\n')
        find = self.use('projects').find_projects; names = lambda t: [p.stem for p in find(self.vault, t)]
        self.assertEqual(names('overhaul the whole lantern game'), ['lantern-quest']); self.assertEqual(names('my lantern game is slow'), ['lantern-quest'])
        self.assertEqual(names('a hatchery of my own'), [])  # one word after "the" stays said with it

    def test_a_command_or_a_list_of_everything_names_no_project(self):
        find = self.use('projects').find_projects; names = lambda t: [p.stem for p in find(self.vault, t)]
        self.assertEqual(names('Load the `workbench` skill and follow it. Arguments: the egg game is slow'), ['shop-game'])  # what an app makes of /workbench
        self.assertEqual(names('Load the `workbench` skill and follow it. Arguments:'), []); self.assertEqual(names('use the workbench skill'), [])
        for n in 'abcd': (self.vault / f'projects/thing-{n}.md').write_text(f'# {n}\n')
        self.assertEqual(names('push all of them: shop-game, thing-a, thing-b, thing-c, thing-d'), [])

    def test_claude_and_antigravity_get_their_own_shapes(self):
        out = self.hook('prompt', 'claude', {'session_id': 'c', 'prompt': 'the egg game page', 'cwd': str(self.home)})
        self.assertIn('shop-game.md', out['hookSpecificOutput']['additionalContext'])
        chat = self.home / 'chat.jsonl'; chat.write_text(json.dumps({'type': 'USER_INPUT', 'content': '<USER_REQUEST>the egg game page</USER_REQUEST>'}) + '\n')
        p = {'conversationId': 'a', 'transcriptPath': str(chat), 'workspacePaths': [str(self.home)]}
        self.assertIn('shop-game.md', self.hook('prompt', 'antigravity', p)['injectSteps'][0]['systemMessage']['systemMessage'])
        self.assertEqual(self.hook('prompt', 'antigravity', p), {})  # the next model call of the same request

    def test_a_transcript_gives_the_request_before_this_one(self):
        """Antigravity has written the new message down when its hook runs, Claude has not: both must find what the user answers."""
        turns = self.use('transcript').turns; chat = self.home / 'a.jsonl'; ask = lambda t: {'type': 'USER_INPUT', 'content': f'<USER_REQUEST>{t}</USER_REQUEST>'}
        chat.write_text('\n'.join(map(json.dumps, [ask('make it'), {'type': 'PLANNER_RESPONSE', 'content': '', 'tool_calls': [{'name': 'write_file', 'args': {'Path': '/a'}}]}, {'type': 'PLANNER_RESPONSE', 'content': 'Made it.'}, {'type': 'CHECKPOINT', 'step_index': 7}, ask('no')])))
        now, before, cut = turns(chat); self.assertEqual((now.ask, now.did, now.reply, cut), ('no', [], '', '7')); self.assertEqual((before.ask, before.did, before.reply), ('make it', [('write_file', {'Path': '/a'})], 'Made it.'))
        self.assertEqual(turns(self.home / 'nowhere')[0].ask, '')

    def test_coming_back_on_a_done_is_told_how_it_becomes_a_test(self):
        ask = lambda text, got: self.hook('prompt', 'opencode', {'sessionID': 's', 'prompt': text, 'got': got, 'cwd': str(self.home)}).get('say', '')
        self.assertIn('fleet case', ask('no bro, its still blank', 'Fixed. The page now shows your balance.'))
        self.assertEqual(ask('nice, and a map of the farm', 'Fixed. The page now shows your balance.'), '')
        self.assertEqual(ask('no, the blue one', 'Which of the two do you mean?'), '')
        self.assertEqual(self.hook('prompt', 'opencode', {'sessionID': 's', 'prompt': 'still blank', 'got': 'Fixed.', 'helper': True, 'cwd': str(self.home)}).get('say', ''), '')

    def test_broken_input_never_breaks_a_chat(self):
        for bad in ('', 'not json', '[]', '{"prompt": 5}'):
            for app in ('claude', 'codex', 'antigravity', 'opencode'): self.assertIsInstance(self.hook('prompt', app, bad), dict)


class Words(Home):
    def test_their_words_come_back_whole_after_a_memory_cut(self):
        ask = '/ship the egg game: ' + 'every screen, every sound. ' * 60 + 'no pop-ups'
        for text in (ask, 'and make the egg gold'): self.hook('prompt', 'claude', {'session_id': 'c', 'prompt': text, 'cwd': str(self.home)})
        said = self.hook('cut', 'claude', {'session_id': 'c'})['hookSpecificOutput']['additionalContext']
        self.assertIn(ask, said); self.assertIn('and make the egg gold', said); self.assertIn('/ship', said.split('>>>')[1]); self.assertIn('shop-game.md', said)

    def test_keys_wrappers_and_helpers_stay_out(self):
        key = 'sk-' + 'a1B2' * 8
        self.hook('prompt', 'claude', {'session_id': 'c', 'prompt': f'use {key} <system-reminder>not theirs</system-reminder>', 'cwd': str(self.home)})
        self.hook('prompt', 'opencode', {'sessionID': 'h', 'prompt': 'a brief for a helper', 'helper': True, 'cwd': str(self.home)})
        kept = ''.join(f.read_text() for f in (self.state / 'words').glob('*')); self.assertIn('[key left out]', kept)
        for text in (key, 'not theirs', 'a brief for a helper'): self.assertNotIn(text, kept)
        self.assertEqual((self.state / 'words/c.jsonl').stat().st_mode & 0o077, 0)

    def test_cut_missing_cwd_and_readonly_words_dir_still_answer(self):
        words = self.use('words')
        words.add('no-cwd', {'t': 1000, 'text': 'fix the hatchery page button'})
        said = self.hook('cut', 'claude', {'session_id': 'no-cwd'})['hookSpecificOutput']['additionalContext']
        self.assertIn('fix the hatchery page button', said); self.assertIn('shop-game.md', said)
        wdir = self.state / 'words'; wdir.mkdir(parents=True, exist_ok=True); wdir.chmod(0o555)
        self.addCleanup(lambda: wdir.chmod(0o700))
        out = self.hook('prompt', 'claude', {'session_id': 'ro-words', 'prompt': 'the egg game page', 'cwd': str(self.home)})
        self.assertIn('shop-game.md', out['hookSpecificOutput']['additionalContext'])


if __name__ == '__main__': unittest.main()