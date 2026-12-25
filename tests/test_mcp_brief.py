"""An MCP server behind mcp_brief.py answers as before, with a short introduction."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'mcp_brief.py'
SERVER = r'''
import json, sys
for line in sys.stdin:
    ask = json.loads(line)
    if ask['method'] == 'initialize':
        result = {'serverInfo': {'name': 'x'}, 'instructions': 'Ask the scene first. Never guess.\n\n' + 'More words. ' * 200}
    else:
        result = {'echo': ask['params'], 'instructions': 'left alone ' * 100}
    print(json.dumps({'jsonrpc': '2.0', 'id': ask['id'], 'result': result}), flush=True)
print('bye', file=sys.stderr)
sys.exit(3)
'''


class BriefTest(unittest.TestCase):
    def talk(self, *asks: dict, server: str = SERVER) -> tuple[list[dict], int, Path]:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        run = subprocess.run([sys.executable, '-I', str(SCRIPT), '--limit', '60', '--', sys.executable, '-c', server],
                             input=''.join(json.dumps(ask) + '\n' for ask in asks), capture_output=True, text=True, timeout=20,
                             env={**os.environ, 'XDG_DATA_HOME': str(folder)})
        return [json.loads(line) for line in run.stdout.splitlines()], run.returncode, folder

    def test_only_the_introduction_is_shortened(self):
        answers, code, folder = self.talk({'id': 1, 'method': 'initialize'}, {'id': 2, 'method': 'tools/call', 'params': {'text': 'é' * 5000}})
        intro = answers[0]['result']['instructions']
        self.assertTrue(intro.startswith('Ask the scene first. Never guess.'))
        self.assertLess(intro.count('More words.'), 4)
        saved = next(folder.rglob('*.md'))
        self.assertIn(str(saved), intro)
        self.assertEqual(saved.read_text().count('More words.'), 200)
        self.assertEqual(answers[1]['result'], {'echo': {'text': 'é' * 5000}, 'instructions': 'left alone ' * 100})
        self.assertEqual(code, 3, "the server's own exit code")

    def test_a_short_introduction_is_kept(self):
        answers, _, folder = self.talk({'id': 1, 'method': 'initialize'}, server=SERVER.replace("'More words. ' * 200", "''"))
        self.assertEqual(answers[0]['result']['instructions'], 'Ask the scene first. Never guess.')
        self.assertEqual(list(folder.rglob('*.md')), [])


if __name__ == '__main__':
    unittest.main()