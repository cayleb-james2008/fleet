"""ask_google.py inside Google's own command, as installed here. Only the last step to Google is replaced, so an update of that command which
breaks what Fleet leans on fails here instead of losing track of a machine that bills."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/media-production'))

if sys.platform != 'win32':
    from maker.colab import BY_NAME, INSTALL, SESSION, python_of  # noqa: E402

DRIVER = '''
import json, runpy, sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from colab_cli.client import Client, GetAssignmentResponse, Assignment, ListedAssignments
from colab_cli.common import state

google, script = Path(sys.argv.pop(1)), sys.argv.pop(1)
doc = json.loads(google.read_text()) if google.exists() else {'given': {}, 'asked': []}


def request(self, url, method='GET', headers=None, params=None, schema=None, **more):
    """Google as far as machines go: it keeps one under the id of the request for it."""
    asked = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    doc['asked'].append([method, asked.get('nbh'), asked.get('accelerator')])
    proxy = {'token': 'secret', 'tokenExpiresInSeconds': 3600, 'url': 'https://x'}
    if method == 'POST':
        doc['given'][asked['nbh']] = f"gpu-{len(doc['given']) + 1}"
    google.write_text(json.dumps(doc))
    found = doc['given'].get(asked['nbh'])
    if method == 'POST':
        return schema.model_validate({'accelerator': asked['accelerator'], 'endpoint': found, 'runtimeProxyInfo': proxy, 'variant': 1})
    if found:
        return Assignment.model_validate({'endpoint': found, 'runtimeProxyInfo': proxy})
    return GetAssignmentResponse.model_validate({'acc': asked['accelerator'], 'nbh': asked['nbh'], 'token': 'xsrf', 'variant': asked['variant']})


Client._issue_request = request
state._client = object.__new__(Client)
state._client.colab_domain = 'https://colab.invalid'
runpy.run_path(script, run_name='__main__')
'''


@unittest.skipUnless(sys.platform != 'win32' and shutil.which('colab'), "Google's colab command is not installed here")
class GoogleCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / 'driver.py').write_text(DRIVER)

    def colab(self, *args):
        done = subprocess.run([python_of(shutil.which('colab')), '-I', str(self.base / 'driver.py'), str(self.base / 'google.json'), str(BY_NAME),
                               '--config', str(self.base / 'sessions.json'), *args], capture_output=True, text=True, timeout=60,
                              env={'HOME': str(self.base), 'PATH': '/usr/bin:/bin', 'COLAB_CLI_ASSIGN_RETRIES': '0', 'NO_COLOR': '1'})
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def google(self):
        return json.loads((self.base / 'google.json').read_text())

    def test_a_machine_can_be_asked_for_and_found_again_by_its_name(self):
        self.assertIn('granted: none', self.colab('granted', '-s', 'fleet-a', '--gpu', 'T4'))
        self.assertEqual(self.google()['given'], {}, 'looking asks for no machine')
        self.colab('new', '-s', 'fleet-a', '--gpu', 'T4')
        self.colab('new', '-s', 'fleet-b', '--gpu', 'T4')
        self.assertEqual(sorted(self.google()['given'].values()), ['gpu-1', 'gpu-2'], 'two names are two requests')
        (self.base / 'sessions.json').unlink()  # the command was cut off before it wrote anything down
        self.assertIn('granted: gpu-1', self.colab('granted', '-s', 'fleet-a', '--gpu', 'T4'))
        self.assertIn('gpu-1', (self.base / 'sessions.json').read_text(), 'the record is back, so upload, exec and stop find the machine')
        self.colab('new', '-s', 'fleet-a', '--gpu', 'T4')
        self.assertEqual(len(self.google()['given']), 2, 'the same name asked for twice is the same machine')

    def test_the_installed_version_is_the_one_fleet_names(self):
        said = subprocess.run(['colab', 'version'], capture_output=True, text=True, timeout=60).stdout
        self.assertIn(INSTALL.split('==')[1].rstrip("'"), said)

    def test_a_listed_machine_is_read_whether_it_has_a_name_or_not(self):
        rows = '[fleet-a] gpu-1 | Hardware: T4 | Shape: Standard | Variant: GPU\n[?] gpu-2 | Hardware: G4 | Shape: Standard | Variant: GPU\n'
        self.assertEqual([m.groupdict() for m in SESSION.finditer(rows)],
                         [{'name': 'fleet-a', 'endpoint': 'gpu-1', 'gpu': 'T4'}, {'name': '?', 'endpoint': 'gpu-2', 'gpu': 'G4'}])


if __name__ == '__main__':
    unittest.main()
