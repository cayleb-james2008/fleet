"""Vault mode: one memory for every app, scoped by working folder, under a byte budget."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / 'scripts' / 'decisions_hook.py'
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT))


def note(paths, name, now, log='old history line', extra=''):
    lines = '\n'.join(f'  - {p}' for p in paths)
    return (f'---\ntype: project\nname: {name}\npaths:\n{lines}\n{extra}status: active\n---\n'
            f'# {name}\n\n## Now\n{now}\n\n## Status\n- fine\n\n## Log\n{log}\n')


class VaultContextTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.vault = base / 'vault'
        self.work = base / 'work'
        (self.vault / 'projects').mkdir(parents=True)
        for name in ('game', 'other', 'shared'):
            (self.work / name).mkdir(parents=True)
        (self.vault / 'Home.md').write_text('# Vault\n', encoding='utf-8')
        (self.vault / 'decisions.md').write_text(
            '---\ntype: decisions\n---\n# Global\n\n## Now\n- GLOBAL-RULE-1\n\n## Log\n- GLOBAL-LOG-ONLY\n', encoding='utf-8')
        (self.vault / 'lessons.md').write_text(
            '# Top lessons\n\n- [2x, 2026-12-10] untagged lesson UNTAGGED-L\n'
            '- [1x, 2026-12-10] [shared] shared lesson SHARED-L\n'
            '- [1x, 2026-12-10] [other] other lesson OTHER-L\n', encoding='utf-8')
        preset = base / 'preset.md'
        preset.write_text('PRESET-BODY', encoding='utf-8')
        (self.vault / 'projects' / 'game.md').write_text(
            note([str(self.work / 'game')], 'game', '- GAME-NOW', extra=f'preset: {preset}\n'), encoding='utf-8')
        (self.vault / 'projects' / 'other.md').write_text(
            note([str(self.work / 'other')], 'other', '- OTHER-NOW'), encoding='utf-8')
        (self.vault / 'projects' / 'shared.md').write_text(
            note([str(self.work / 'game'), str(self.work / 'shared')], 'shared', '- SHARED-NOW'), encoding='utf-8')
        self.env = {**os.environ, 'FLEET_VAULT': str(self.vault), 'HARNESS_HOME': str(base / 'state'),
                    'HARNESS_NO_HINDSIGHT': '1'}

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, cwd, fmt='claude'):
        done = subprocess.run([sys.executable, '-I', str(HOOK), '--format', fmt], input=json.dumps({'cwd': str(cwd)}),
                              capture_output=True, text=True, env=self.env, timeout=30, check=True)
        data = json.loads(done.stdout)
        if fmt == 'opencode':
            return data['context']
        return data['hookSpecificOutput']['additionalContext']

    def test_project_scoping_and_log_never_injected(self):
        text = self.run_hook(self.work / 'game')
        self.assertIn('GLOBAL-RULE-1', text)
        self.assertIn('GAME-NOW', text)
        self.assertIn('SHARED-NOW', text)
        self.assertNotIn('OTHER-NOW', text)
        self.assertNotIn('GLOBAL-LOG-ONLY', text)
        self.assertNotIn('old history line', text)
        self.assertLess(text.index('GAME-NOW'), text.index('SHARED-NOW'), 'the specific note comes first')
        self.assertIn('PRESET-BODY', text)

    def test_lessons_follow_the_project(self):
        text = self.run_hook(self.work / 'game')
        self.assertIn('UNTAGGED-L', text)
        self.assertIn('SHARED-L', text)
        self.assertNotIn('OTHER-L', text)
        home = self.run_hook(Path(self.tmp.name))
        self.assertIn('UNTAGGED-L', home)
        self.assertNotIn('SHARED-L', home)
        self.assertIn('No project note matches this folder', home)

    def test_budget_truncates_with_a_pointer(self):
        (self.vault / 'projects' / 'other.md').write_text(
            note([str(self.work / 'other')], 'other', '- ' + 'x' * 20000), encoding='utf-8')
        text = self.run_hook(self.work / 'other', fmt='opencode')
        self.assertIn('[cut to fit: read the rest of', text)
        before_pane = text.split('\n\nFLEET WATCH PANE')[0]
        self.assertLessEqual(len(before_pane.encode()), 6000)
        self.assertNotIn('x' * 6000, text)

    def test_lessons_survive_a_long_note_and_cuts_end_on_whole_lines(self):
        long_now = '\n'.join(f'- rule {i}: ' + 'y' * 80 for i in range(120))
        (self.vault / 'projects' / 'game.md').write_text(note([str(self.work / 'game')], 'game', long_now), encoding='utf-8')
        text = self.run_hook(self.work / 'game')
        self.assertIn('UNTAGGED-L', text)
        self.assertIn('SHARED-L', text)
        game = text.split('PROJECT NOTE game')[1].split('[cut to fit')[0]
        rules = [line for line in game.splitlines() if line.startswith('- rule ')]
        self.assertTrue(rules)
        self.assertTrue(all(line.endswith(': ' + 'y' * 80) for line in rules), 'a line was cut in the middle')

    def test_hard_cap_holds_with_a_long_global_section(self):
        """review2 N6: a 60-line global Now section plus a note and lessons once produced 7,477 bytes."""
        import decisions_hook
        long_now = '\n'.join(f'- GLOBAL-RULE-{i}: ' + 'settled choice text ' * 6 for i in range(60))
        (self.vault / 'decisions.md').write_text(
            f'---\ntype: decisions\n---\n# Global\n\n## Now\n{long_now}\n\n## Log\n- GLOBAL-LOG-ONLY\n', encoding='utf-8')
        (self.vault / 'projects' / 'other.md').write_text(
            note([str(self.work / 'other')], 'other', '\n'.join(f'- OTHER-NOW {i} ' + 'x' * 90 for i in range(40))),
            encoding='utf-8')
        reserve = len(decisions_hook.PANE_NOTE.encode()) + 2
        for fmt, limit in (('claude', decisions_hook.INJECT_BUDGET), ('opencode', decisions_hook.INJECT_BUDGET)):
            text = self.run_hook(self.work / 'other', fmt)
            size = len(text.encode())
            self.assertLessEqual(size, limit, f'{fmt}: {size} bytes')
            self.assertIn('OTHER-NOW 0', text, 'the project note keeps its share')
            self.assertIn('OTHER-L', text, 'the lessons keep their share')
            self.assertIn('GLOBAL-RULE-0', text)
            self.assertNotIn('GLOBAL-RULE-59', text)
        direct = decisions_hook.build_vault_context(self.vault, {'cwd': str(self.work / 'other')}, reserve=reserve)
        self.assertLessEqual(len(direct.encode()), decisions_hook.INJECT_BUDGET - reserve)
    def test_no_vault_keeps_the_old_sources(self):
        decisions = Path(self.tmp.name) / 'decisions.md'
        decisions.write_text('OLD-DECISIONS', encoding='utf-8')
        env = {**self.env, 'FLEET_VAULT': str(Path(self.tmp.name) / 'missing'), 'HARNESS_DECISIONS': str(decisions),
               'HARNESS_LESSONS': str(Path(self.tmp.name) / 'none.md')}
        done = subprocess.run([sys.executable, '-I', str(HOOK), '--format', 'claude'], input='{}', capture_output=True,
                              text=True, env=env, timeout=30, check=True)
        self.assertIn('OLD-DECISIONS', done.stdout)

    def test_lessons_write_keeps_a_symlinked_list(self):
        import lessons
        target = self.vault / 'lessons.md'
        link = Path(self.tmp.name) / 'top-lessons.md'
        link.symlink_to(target)
        lessons.write(link, [[1, '2026-12-12', 'new lesson NEW-L']])
        self.assertTrue(link.is_symlink())
        self.assertIn('NEW-L', target.read_text(encoding='utf-8'))

    def test_mcp_harness_context_reads_the_vault(self):
        from harness_runtime import mcp_server
        env = dict(os.environ)
        try:
            os.environ['FLEET_VAULT'] = str(self.vault)
            os.environ['HARNESS_NO_HINDSIGHT'] = '1'
            rules = Path(self.tmp.name) / 'AGENTS.md'
            rules.write_text('# Core rules\n## Every session\n1. Orient: RULES-LINE-1\n' + 'More.\n' * 4000 + 'LAST-RULE: never without a yes\n', encoding='utf-8')
            os.environ['HARNESS_RULES'] = str(rules)
            for name in ('HARNESS_DECISIONS', 'HARNESS_LESSONS', 'HARNESS_HOME'):
                os.environ.pop(name, None)
            ctx = mcp_server.call_tool(str(Path(self.tmp.name) / 'state'), 'harness_context', {'project': 'game'})
        finally:
            os.environ.clear()
            os.environ.update(env)
        self.assertIn('GLOBAL-RULE-1', ctx['decisions'])
        self.assertNotIn('GLOBAL-LOG-ONLY', ctx['decisions'])
        self.assertIn('GAME-NOW', ctx['project_note'])
        self.assertNotIn('old history line', ctx['project_note'])
        # Claude Desktop chat gets the same rule file every app loads, and is told to fetch it first
        self.assertIn('RULES-LINE-1', ctx['rules'])
        self.assertIn('LAST-RULE', ctx['rules'])  # whole: the strictest rules stand at the end
        init = mcp_server.handle(str(Path(self.tmp.name) / 'state'), {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}})
        self.assertIn('call harness_context at the start of every conversation', init['result']['instructions'])

    def test_repo_spine_pointer_emitted_from_git_root_within_budget(self):
        repo = self.work / 'game'
        (repo / '.git').mkdir()
        (repo / 'GLOSSARY.md').write_text('# Glossary\n', encoding='utf-8')
        (repo / 'CODING_STANDARDS.md').write_text('# Standards\n', encoding='utf-8')
        (repo / 'SCOPE.md').write_text('# Scope\n', encoding='utf-8')
        (repo / 'docs' / 'adr').mkdir(parents=True)
        sub = repo / 'src' / 'nested'
        sub.mkdir(parents=True)

        text = self.run_hook(sub)
        spine_lines = [ln for ln in text.splitlines() if ln.startswith('REPO SPINE:')]
        self.assertEqual(len(spine_lines), 1)
        self.assertLessEqual(len(spine_lines[0].encode('utf-8')), 140)
        for item in ('GLOSSARY.md', 'CODING_STANDARDS.md', 'SCOPE.md', 'docs/adr/'):
            self.assertIn(item, spine_lines[0])

        plain = self.run_hook(self.work / 'other')
        self.assertNotIn('REPO SPINE:', plain)

    def test_worktree_matches_project_note_and_preset(self):
        repo = self.work / 'game'
        wt_git = repo / '.git' / 'worktrees' / 'wt-1'
        wt_git.mkdir(parents=True)
        (wt_git / 'commondir').write_text('../..\n', encoding='utf-8')
        wt_dir = Path(self.tmp.name) / 'scratch' / 'wt-1'
        wt_dir.mkdir(parents=True)
        (wt_dir / '.git').write_text(f'gitdir: {wt_git}\n', encoding='utf-8')

        text = self.run_hook(wt_dir, fmt='opencode')
        self.assertIn('GAME-NOW', text)
        self.assertIn('PRESET-BODY', text)


if __name__ == '__main__':
    unittest.main()