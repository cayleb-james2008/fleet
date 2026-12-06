import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'swarm_upstream.py'


class SwarmUpstreamTests(unittest.TestCase):
    def test_baseline_sync_and_drift_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            sw = base / 'swarm_board'
            sw.mkdir()
            (sw / 'main.mjs').write_text("app.api('/api/swarm', () => {}, 'GET');\n", encoding='utf-8')
            (sw / 'sidecar.json').write_text(json.dumps({'env': {'SWARM_OVERVIEW': '${flag:enable-swarm-overview}'}}), encoding='utf-8')
            (sw / 'README.md').write_text('## Data sources\n', encoding='utf-8')
            baseline = base / 'baseline.json'

            up = subprocess.run(
                [sys.executable, str(SCRIPT), 'update-baseline', '--swarm-dir', str(sw), '--baseline', str(baseline), '--json'],
                capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(up.returncode, 0, up.stderr)

            synced = subprocess.run(
                [sys.executable, str(SCRIPT), 'check', '--swarm-dir', str(sw), '--baseline', str(baseline), '--json'],
                capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(synced.returncode, 0, synced.stderr)
            sdoc = json.loads(synced.stdout)
            self.assertEqual(sdoc['status'], 'synced')
            self.assertEqual(sdoc['drifted'], False)

            (sw / 'main.mjs').write_text("app.api('/api/swarm', () => {}, 'GET');\napp.api('/api/swarm/new_route', () => {}, 'GET');\n", encoding='utf-8')
            drifted = subprocess.run(
                [sys.executable, str(SCRIPT), 'check', '--swarm-dir', str(sw), '--baseline', str(baseline), '--json'],
                capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(drifted.returncode, 0, drifted.stderr)
            ddoc = json.loads(drifted.stdout)
            self.assertEqual(ddoc['status'], 'drift')
            self.assertEqual(ddoc['drifted'], True)
            self.assertEqual(ddoc['changedFiles'], ['main.mjs'])
            self.assertEqual(ddoc['newRoutes'], ['/api/swarm/new_route'])

    def test_unavailable_when_swarm_dir_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = subprocess.run(
                [sys.executable, str(SCRIPT), 'check', '--swarm-dir', str(Path(tmp) / 'nope'), '--json'],
                capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            doc = json.loads(res.stdout)
            self.assertEqual(doc['status'], 'unavailable')
            self.assertEqual(doc['drifted'], False)


if __name__ == '__main__':
    unittest.main()
