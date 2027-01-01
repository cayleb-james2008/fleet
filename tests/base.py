"""A home of its own for each test: a vault with two projects and two rule pages, nothing of the real one."""
import importlib, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

NOTES = {'projects/shop-game.md': '---\nstatus: active\naka: the hatchery, egg game\npath:\n  - ~/code/shop-game\n---\n# Shop game\n', 'projects/workbench.md': '---\nkind: tool\naka: the bench\n---\n# Workbench\n',
         'rules/screens.md': 'when: dashboards?|pages?|buttons?\n# Screens\n- Every button does something.\n', 'rules/money.md': 'when: trades?|payouts? | shop-game\n# Money\n- Say what is modeled.\n'}


class Home(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(tmp.cleanup); self.home = Path(tmp.name); self.vault = self.home / 'vault'; self.state = self.home / 'state'
        for name, text in NOTES.items(): (self.vault / name).parent.mkdir(parents=True, exist_ok=True); (self.vault / name).write_text(text)
        old = dict(os.environ); self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))
        os.environ.update(HOME=str(self.home), HARNESS_HOME=str(self.state), FLEET_VAULT=str(self.vault), GIT_CONFIG_GLOBAL=os.devnull)
        for name in [n for n in sys.modules if n == 'fleet' or n.startswith('fleet.')]: del sys.modules[name]  # paths are read when a module loads

    def use(self, name): return importlib.import_module(f'fleet.{name}')

    def hook(self, event, app, payload):
        """What an app gets back from the real hook program."""
        done = subprocess.run([sys.executable, '-I', str(ROOT / 'fleet/hooks.py'), event, '--format', app], input=payload if isinstance(payload, str) else json.dumps(payload), capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, '')); return json.loads(done.stdout)

    def repo(self, path='code/shop-game'):
        d = self.home / path; d.mkdir(parents=True)
        for a in (['init', '-q', '-b', 'main'], ['config', 'user.name', 'T'], ['config', 'user.email', 't@example.com']): self.git(d, *a)
        (d / 'page.html').write_text('<h1>one</h1>'); self.git(d, 'add', '.'); self.git(d, 'commit', '-qm', 'start'); return d

    def git(self, d, *a): return subprocess.run(['git', '-C', str(d), *a], capture_output=True, text=True, check=True).stdout.strip()