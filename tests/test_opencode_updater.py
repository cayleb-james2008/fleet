import hashlib
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'opencode-plugin' / 'scripts' / 'opencode-rune-update.py'


class _MockReleaseHandler(http.server.BaseHTTPRequestHandler):
    payload_bytes = b''
    release_json = {}

    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path.startswith('/releases'):
            body = json.dumps(self.release_json).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith('/download/'):
            body = self.payload_bytes
            self.send_response(200)
            self.send_header('Content-Type', 'application/octet-stream')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


class OpencodeUpdaterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.apps = self.root / 'Applications' / 'opencode'
        self.apps.mkdir(parents=True)
        self.desktop = self.root / '.local' / 'share' / 'applications' / 'opencode.desktop'
        self.desktop.parent.mkdir(parents=True)
        self.archive = self.root / 'Work' / '_archive' / 'opencode-previous'

        old_img = self.apps / 'OpenCode-Rune-0.0.0-dev-576-linux-x64.AppImage'
        old_img.write_bytes(b'\x7fELF' + b'old' * 100)
        old_img.chmod(0o755)
        (self.apps / 'OpenCode-Rune-linux-x64.AppImage').symlink_to(old_img.name)
        self.desktop.write_text(
            '[Desktop Entry]\nName=OpenCode\nExec=/bin/true\nX-AppImage-Version=0.0.0-dev-576\n',
            encoding='utf-8',
        )

        self.elf_payload = b'\x7fELF' + (b'OPENCODE_RUNE_578' * 4096)
        self.elf_sha = hashlib.sha256(self.elf_payload).hexdigest()

        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _MockReleaseHandler)
        port = self.server.server_address[1]
        self.base_url = f'http://127.0.0.1:{port}'
        _MockReleaseHandler.payload_bytes = self.elf_payload
        _MockReleaseHandler.release_json = [{
            'tag_name': 'v0.0.0-dev-578',
            'name': 'OpenCode (Rune) 0.0.0-dev-578',
            'published_at': '2026-12-10T13:34:48Z',
            'html_url': 'https://github.com/anomalyco/opencode-rune/releases/tag/v0.0.0-dev-578',
            'assets': [{
                'name': 'OpenCode-Rune-0.0.0-dev-578-linux-x64.AppImage',
                'size': len(self.elf_payload),
                'digest': f'sha256:{self.elf_sha}',
                'browser_download_url': f'{self.base_url}/download/OpenCode-Rune-0.0.0-dev-578-linux-x64.AppImage',
            }],
        }]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)

        self.env = {
            **os.environ,
            'HOME': str(self.root),
            'OPENCODE_UPDATE_FEED_URL': f'{self.base_url}/releases',
            'OPENCODE_UPDATE_ARCH': 'linux-x64',
        }

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_check_detects_newer_dev_version(self):
        res = self.run_cli('check', '--json')
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data['ok'])
        self.assertEqual(data['currentVersion'], '0.0.0-dev-576')
        self.assertEqual(data['latestVersion'], '0.0.0-dev-578')
        self.assertTrue(data['updateAvailable'])
        self.assertEqual(data['sha256'], self.elf_sha)

    def test_install_downloads_verifies_swaps_symlink_updates_desktop_and_archives_old(self):
        res = self.run_cli('install', '--json-progress')
        self.assertEqual(res.returncode, 0, res.stderr)
        events = [json.loads(ln) for ln in res.stdout.splitlines() if ln.strip()]
        stages = [e['stage'] for e in events]
        self.assertIn('downloading', stages)
        self.assertIn('verifying', stages)
        self.assertIn('installing', stages)
        self.assertEqual(events[-1]['stage'], 'done')
        self.assertTrue(events[-1]['restartReady'])
        self.assertEqual(events[-1]['version'], '0.0.0-dev-578')

        new_img = self.apps / 'OpenCode-Rune-0.0.0-dev-578-linux-x64.AppImage'
        self.assertTrue(new_img.is_file())
        self.assertTrue(os.access(new_img, os.X_OK))
        link = self.apps / 'OpenCode-Rune-linux-x64.AppImage'
        self.assertEqual(os.readlink(link), new_img.name)
        self.assertIn('X-AppImage-Version=0.0.0-dev-578', self.desktop.read_text(encoding='utf-8'))
        # Old version moved out of ~/Applications/opencode into archive
        self.assertFalse((self.apps / 'OpenCode-Rune-0.0.0-dev-576-linux-x64.AppImage').exists())
        self.assertTrue((self.archive / 'OpenCode-Rune-0.0.0-dev-576-linux-x64.AppImage').is_file())

        # Second check reports up-to-date
        check2 = json.loads(self.run_cli('check', '--json').stdout)
        self.assertFalse(check2['updateAvailable'])
        self.assertEqual(check2['currentVersion'], '0.0.0-dev-578')

    def test_rejects_sha256_mismatch_without_touching_active_install(self):
        _MockReleaseHandler.release_json[0]['assets'][0]['digest'] = 'sha256:' + ('0' * 64)
        res = self.run_cli('install', '--json-progress')
        self.assertNotEqual(res.returncode, 0)
        events = [json.loads(ln) for ln in res.stdout.splitlines() if ln.strip()]
        self.assertEqual(events[-1]['stage'], 'error')
        self.assertIn('SHA-256', events[-1]['message'])
        # Active install stays intact on 576 and no .part file left behind
        self.assertEqual(
            os.readlink(self.apps / 'OpenCode-Rune-linux-x64.AppImage'),
            'OpenCode-Rune-0.0.0-dev-576-linux-x64.AppImage',
        )
        self.assertEqual(list(self.apps.glob('*.part*')), [])

    def test_rejects_non_elf_payload(self):
        bad = b'<html>error page</html>'
        _MockReleaseHandler.payload_bytes = bad
        _MockReleaseHandler.release_json[0]['assets'][0]['size'] = len(bad)
        _MockReleaseHandler.release_json[0]['assets'][0]['digest'] = 'sha256:' + hashlib.sha256(bad).hexdigest()
        res = self.run_cli('install', '--json-progress')
        self.assertNotEqual(res.returncode, 0)
        events = [json.loads(ln) for ln in res.stdout.splitlines() if ln.strip()]
        self.assertEqual(events[-1]['stage'], 'error')
        self.assertIn('ELF', events[-1]['message'])


if __name__ == '__main__':
    unittest.main()
