"""Tests for scripts/opencode_agent.py, CLI wiring, and MCP opencode_agent_* tools."""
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
import opencode_agent  # noqa: E402
from harness_runtime import mcp_server  # noqa: E402


class OpenCodeAgentTests(unittest.TestCase):
    def test_list_agents_discovers_fleet_user_and_builtins(self):
        with tempfile.TemporaryDirectory() as tmp:
            xdg = Path(tmp) / "cfg"
            agents_dir = xdg / "opencode" / "agents"
            agents_dir.mkdir(parents=True)
            (agents_dir / "mahoraga.md").write_text(
                "---\ndescription: Custom orchestrator agent\nmode: all\n---\nPrompt.\n",
                encoding="utf-8",
            )
            (agents_dir / "architect.md").symlink_to(ROOT / "agents" / "architect.md")

            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"):
                res = opencode_agent.list_agents(xdg_config_home=xdg, plugin_root=ROOT)

            self.assertTrue(res["opencode_installed"])
            by_name = {item["name"]: item for item in res["agents"]}
            self.assertTrue({"architect", "verifier", "mahoraga", "general", "explore"} <= set(by_name))
            self.assertEqual(by_name["architect"]["source"], "fleet")
            self.assertEqual(by_name["verifier"]["source"], "fleet")
            self.assertEqual(by_name["mahoraga"]["source"], "user")
            self.assertEqual(by_name["general"]["source"], "builtin")
            self.assertEqual(by_name["explore"]["source"], "builtin")

    def test_run_agent_omits_model_by_default_and_passes_array_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "repo"
            work.mkdir()
            calls = []

            def fake_run(cmd, **kwargs):
                calls.append((cmd, kwargs))
                out = "\n".join([
                    json.dumps({"type": "tool_use", "sessionID": "ses_abc123"}),
                    json.dumps({"type": "text", "sessionID": "ses_abc123", "part": {"text": "PASS verified"}}),
                    json.dumps({"type": "step_finish", "sessionID": "ses_abc123", "part": {"tokens": {"input": 10, "output": 4}, "cost": 0.0}}),
                ]) + "\n"
                return mock.Mock(returncode=0, stdout=out, stderr="")

            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "run", side_effect=fake_run):
                res = opencode_agent.run_agent(
                    "verifier",
                    "Inspect diff",
                    cwd=work,
                    worktree="review-slice",
                    session_id="ses_prev_1",
                    title="Cold Check",
                    auto=True,
                    archived=True,
                    standalone=True,
                    timeout=120,
                )

            self.assertTrue(res["ok"])
            self.assertEqual(res["model"], "session-default")
            self.assertEqual(res["reply"], "PASS verified")
            self.assertEqual(res["session_id"], "ses_abc123")
            self.assertEqual(res["tools"], 1)
            self.assertEqual(res["steps"], 1)
            self.assertEqual(res["tokens"], 14)

            cmd, kwargs = calls[0]
            self.assertFalse(kwargs["shell"])
            self.assertEqual(kwargs["cwd"], str(work.resolve()))
            self.assertEqual(kwargs["input"], "Inspect diff")
            self.assertEqual(kwargs["timeout"], 120)
            self.assertNotIn("-m", cmd)
            self.assertIn("--agent", cmd)
            self.assertEqual(cmd[cmd.index("--agent") + 1], "verifier")
            self.assertIn("--worktree", cmd)
            self.assertEqual(cmd[cmd.index("--worktree") + 1], "review-slice")
            self.assertIn("--session", cmd)
            self.assertIn("--title", cmd)
            self.assertIn("--auto", cmd)
            self.assertIn("--archived", cmd)
            self.assertIn("--standalone", cmd)

    def test_run_agent_passes_model_only_when_explicitly_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "repo"
            work.mkdir()
            calls = []

            def fake_run(cmd, **kwargs):
                calls.append(cmd)
                return mock.Mock(
                    returncode=0,
                    stdout=json.dumps({"type": "text", "sessionID": "ses_1", "part": {"text": "OK"}}) + "\n",
                    stderr="",
                )

            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "run", side_effect=fake_run):
                res = opencode_agent.run_agent("architect", "Plan change", cwd=work, model="vendor/session-pick")

            self.assertTrue(res["ok"])
            self.assertEqual(res["model"], "vendor/session-pick")
            self.assertEqual(calls[0][calls[0].index("-m") + 1], "vendor/session-pick")

    def test_run_agent_rejects_invalid_inputs_and_flags_json_error_with_zero_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "repo"
            work.mkdir()

            for kwargs in (
                {"agent": "unknown-agent", "prompt": "hi", "cwd": work},
                {"agent": "../bad", "prompt": "hi", "cwd": work},
                {"agent": "verifier", "prompt": "   ", "cwd": work},
                {"agent": "verifier", "prompt": "hi", "cwd": work, "model": "anthropic/claude-sonnet-4"},
                {"agent": "verifier", "prompt": "hi", "cwd": work, "worktree": "../escape"},
                {"agent": "verifier", "prompt": "hi", "cwd": work, "session_id": "bad session!"},
                {"agent": "verifier", "prompt": "hi", "cwd": Path(tmp) / "does-not-exist"},
            ):
                with self.subTest(kwargs=kwargs):
                    with self.assertRaises(ValueError):
                        opencode_agent.run_agent(**kwargs)

            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="", stderr="")):
                res_empty = opencode_agent.run_agent("verifier", "Inspect", cwd=work)
            self.assertFalse(res_empty["ok"])
            self.assertIn("no reply text", res_empty["error"])

            err_json = json.dumps({
                "type": "error",
                "sessionID": "ses_err",
                "error": {"type": "provider.auth", "message": "sign-in expired"},
            }) + "\n"
            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=err_json, stderr="")):
                res = opencode_agent.run_agent("verifier", "Inspect", cwd=work)

            self.assertFalse(res["ok"])
            self.assertIn("sign-in expired", res["error"])
            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=err_json, stderr="")):
                rc = opencode_agent.main(["run", "--agent", "verifier", "--prompt", "Inspect", "--cwd", str(work), "--json"])
            self.assertEqual(rc, 1)

    def test_harness_cli_and_mcp_expose_opencode_agent_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            state.mkdir()
            calls = []

            def fake_subproc(cmd, **kwargs):
                calls.append(cmd)
                return mock.Mock(returncode=0)

            with mock.patch.object(harness.subprocess, "run", fake_subproc):
                self.assertEqual(harness.main(["opencode-agent", "list", "--json"]), 0)
            self.assertTrue(calls[0][1].endswith("scripts/opencode_agent.py"))
            self.assertEqual(calls[0][2:], ["list", "--json"])

            listed = mcp_server.handle(str(state), {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            names = {t["name"] for t in listed["result"]["tools"]}
            self.assertIn("opencode_agent_list", names)
            self.assertIn("opencode_agent_run", names)

            out_list = mcp_server.handle(
                str(state),
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "opencode_agent_list", "arguments": {}}},
            )
            self.assertFalse(out_list["result"]["isError"], out_list)
            payload = json.loads(out_list["result"]["content"][0]["text"])
            self.assertTrue(any(a["name"] == "verifier" for a in payload["agents"]))

            long_prompt = "verify this change\n" + ("x" * 5000)
            ok_line = json.dumps({"type": "text", "sessionID": "ses_mcp1", "part": {"text": "PASS"}}) + "\n"
            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=ok_line, stderr="")):
                out_run = mcp_server.handle(
                    str(state),
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {
                            "name": "opencode_agent_run",
                            "arguments": {"agent": "verifier", "prompt": long_prompt, "cwd": str(ROOT)},
                        },
                    },
                )
            self.assertFalse(out_run["result"]["isError"], out_run)
            run_data = json.loads(out_run["result"]["content"][0]["text"])
            self.assertTrue(run_data["ok"])
            self.assertEqual(run_data["model"], "session-default")
            self.assertEqual(run_data["reply"], "PASS")


if __name__ == "__main__":
    unittest.main()
