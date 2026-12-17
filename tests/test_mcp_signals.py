"""Tests for Signals & Ideate MCP tools and harness.py CLI wiring."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import harness  # noqa: E402
from harness_runtime import mcp_server, signals as sig_rt  # noqa: E402


class McpSignalsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / "state"
        self.state.mkdir()

    def _rpc(self, name, arguments):
        return mcp_server.handle(
            str(self.state),
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
        )

    def test_tools_list_exposes_signal_and_ideate_tools(self):
        res = mcp_server.handle(str(self.state), {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        names = {t["name"] for t in res["result"]["tools"]}
        expected = {"signals_inbox", "signals_ingest", "signals_check_due", "signals_ideate"}
        self.assertTrue(expected <= names)

    def test_schema_validation_rejects_bad_number_and_missing_challenge_idea(self):
        for name, args in (
            ("signals_ingest", {"kind": "friction", "area": "cli", "title": "x", "severity": True}),
            ("signals_ingest", {"kind": "friction", "area": "cli", "title": "x", "severity": 5}),
            ("signals_ingest", {"kind": "friction", "area": "cli", "title": "x", "feasibility": 2.0}),
            ("signals_ingest", {"kind": "friction", "area": "cli", "title": "x", "feasibility": False}),
            ("signals_ideate", {"action": "challenge"}),
        ):
            with self.subTest(name=name, args=args):
                out = self._rpc(name, args)["result"]
                self.assertTrue(out["isError"], out)

    def test_mcp_signals_and_ideate_lifecycle(self):
        ing = self._rpc("signals_ingest", {
            "kind": "friction",
            "area": "forge",
            "title": "Forged verifier missed empty stderr",
            "severity": 3,
            "feasibility": 0.85,
        })
        self.assertFalse(ing["result"]["isError"], ing)

        inbox = self._rpc("signals_inbox", {"top_k": 5, "area": "forge"})
        self.assertFalse(inbox["result"]["isError"], inbox)
        items = json.loads(inbox["result"]["content"][0]["text"])
        self.assertEqual(len(items), 1)
        rep_id = items[0]["id"]

        due_past = (datetime.now(timezone.utc) - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
        sig_rt.schedule_check(
            rep_id,
            kind="command",
            argv=[sys.executable, "-c", "import sys; sys.exit(1)"],
            due_at=due_past,
            state_root=self.state,
        )
        chk = self._rpc("signals_check_due", {})
        self.assertFalse(chk["result"]["isError"], chk)
        chk_data = json.loads(chk["result"]["content"][0]["text"])
        self.assertEqual(chk_data["failed"], 1)
        self.assertIn(rep_id, chk_data["regressed_reports"])

        ch = self._rpc("signals_ideate", {"action": "challenge", "idea": "Add deterministic stdout check", "domain": "fleet"})
        self.assertFalse(ch["result"]["isError"], ch)
        ch_data = json.loads(ch["result"]["content"][0]["text"])
        self.assertEqual(len(ch_data["mutations"]), 3)
        self.assertIn("merge_danger", ch_data["winner"]["nlspec"])

        pr = self._rpc("signals_ideate", {"action": "propose", "project": "fleet", "top": 2, "to_inbox": True})
        self.assertFalse(pr["result"]["isError"], pr)
        pr_data = json.loads(pr["result"]["content"][0]["text"])
        self.assertEqual(len(pr_data["proposals"]), 2)
        self.assertEqual(len(pr_data["ingested_to_inbox"]), 2)

    def test_harness_cli_routes_signals_ideate_and_review_bench(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return mock.Mock(returncode=0)

        with mock.patch.object(harness.subprocess, "run", fake_run):
            self.assertEqual(harness.main(["--state", str(self.state), "signals", "inbox", "--json"]), 0)
            self.assertEqual(harness.main(["--state", str(self.state), "ideate", "propose", "--json"]), 0)
            self.assertEqual(harness.main(["review-bench", "--json"]), 0)

        self.assertTrue(calls[0][1].endswith("scripts/signals.py"))
        self.assertIn("--state", calls[0])
        self.assertEqual(calls[0][-2:], ["inbox", "--json"])
        self.assertTrue(calls[1][1].endswith("scripts/ideate.py"))
        self.assertEqual(calls[1][-2:], ["propose", "--json"])
        self.assertTrue(calls[2][1].endswith("scripts/review_bench.py"))
        self.assertEqual(calls[2][2:], ["--json"])


if __name__ == "__main__":
    unittest.main()
