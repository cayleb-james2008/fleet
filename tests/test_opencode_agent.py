"""Tests for scripts/opencode_agent.py, CLI wiring, and MCP opencode_agent_* tools."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import harness  # noqa: E402
import opencode_agent  # noqa: E402
from harness_runtime import mcp_server  # noqa: E402


class _FakePipeWriter:
    def __init__(self, sink: list[str]):
        self._sink = sink
        self.closed = False

    def write(self, data: str) -> int:
        self._sink.append(data)
        return len(data)

    def flush(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True


class _FakePopen:
    def __init__(self, lines, *, returncode=0, stderr="", pid=424242, on_line=None, delay_sec=0.0):
        self._lines = list(lines)
        self._returncode = returncode
        self._stderr = stderr
        self.pid = pid
        self.returncode = None
        self.killed = False
        self.stdin_chunks: list[str] = []
        self.stdin = _FakePipeWriter(self.stdin_chunks)
        self.stderr = io.StringIO(stderr)
        self._on_line = on_line
        self._delay_sec = delay_sec
        self.stdout = self._iter_stdout()

    def _iter_stdout(self):
        for idx, line in enumerate(self._lines):
            if self._delay_sec:
                time.sleep(self._delay_sec)
            if self.killed:
                break
            if self._on_line:
                self._on_line(idx, line, self)
            yield line

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if self.killed:
            self.returncode = -9
            return self.returncode
        self.returncode = self._returncode
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


class OpenCodeAgentTests(unittest.TestCase):
    def setUp(self):
        self._tmp_swarm = tempfile.TemporaryDirectory()
        self._prev_env = os.environ.get("FLEET_OPENCODE_SWARM_ROOT")
        os.environ["FLEET_OPENCODE_SWARM_ROOT"] = self._tmp_swarm.name

    def tearDown(self):
        if self._prev_env is None:
            os.environ.pop("FLEET_OPENCODE_SWARM_ROOT", None)
        else:
            os.environ["FLEET_OPENCODE_SWARM_ROOT"] = self._prev_env
        self._tmp_swarm.cleanup()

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

    def test_run_agent_streams_live_manifest_transcript_and_passes_array_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "repo"
            work.mkdir()
            calls = []
            mid_run_states = []

            lines = [
                json.dumps({"type": "tool_use", "sessionID": "ses_abc123", "part": {"tool": "read", "state": {"input": {"path": "server/index.mjs"}, "title": "Read server/index.mjs"}}}) + "\n",
                json.dumps({"type": "text", "sessionID": "ses_abc123", "part": {"text": "PASS verified"}}) + "\n",
                json.dumps({"type": "step_finish", "sessionID": "ses_abc123", "part": {"tokens": {"input": 10, "output": 4, "cache": {"read": 2}}, "cost": 0.0}}) + "\n",
            ]

            def on_line(idx, _line, _proc):
                if idx == 1:
                    run_file = Path(self._tmp_swarm.name) / "runs" / "ocrun_test_1.json"
                    data = json.loads(run_file.read_text(encoding="utf-8"))
                    mid_run_states.append((data["status"], data["session_id"], data["tools"]))

            def fake_popen(cmd, **kwargs):
                calls.append((cmd, kwargs))
                return _FakePopen(lines, on_line=on_line)

            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "Popen", side_effect=fake_popen):
                res = opencode_agent.run_agent(
                    "verifier",
                    "Inspect diff",
                    cwd=work,
                    worktree="review-slice",
                    session_id="ses_prev_1",
                    title="Cold Check",
                    parent_conversation_id="11111111-1111-4111-8111-111111111111",
                    run_id="ocrun_test_1",
                    auto=True,
                    archived=True,
                    standalone=True,
                    timeout=120,
                )

            self.assertTrue(res["ok"])
            self.assertEqual(res["run_id"], "ocrun_test_1")
            self.assertEqual(res["parent_conversation_id"], "11111111-1111-4111-8111-111111111111")
            self.assertEqual(res["model"], "session-default")
            self.assertEqual(res["reply"], "PASS verified")
            self.assertEqual(res["session_id"], "ses_abc123")
            self.assertEqual(res["tools"], 1)
            self.assertEqual(res["steps"], 1)
            self.assertEqual(res["tokens"], 14)

            # Mid-run state was captured while streaming before exit
            self.assertEqual(mid_run_states, [("running", "ses_abc123", 1)])

            # Final manifest & transcript files exist and transition to done + idle
            final_manifest = json.loads((Path(self._tmp_swarm.name) / "runs" / "ocrun_test_1.json").read_text(encoding="utf-8"))
            self.assertEqual(final_manifest["status"], "done")
            self.assertEqual(final_manifest["parent_conversation_id"], "11111111-1111-4111-8111-111111111111")
            self.assertEqual(final_manifest["exit_code"], 0)

            tr_lines = (Path(self._tmp_swarm.name) / "brain" / "ocrun_test_1" / ".system_generated" / "logs" / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
            tr_objs = [json.loads(ln) for ln in tr_lines]
            self.assertEqual(tr_objs[0]["type"], "USER_INPUT")
            self.assertTrue(any(o.get("tool_calls", [{}])[0].get("name") == "read" for o in tr_objs if o.get("tool_calls")))
            self.assertEqual(tr_objs[-1].get("finish"), "idle")

            cmd, kwargs = calls[0]
            self.assertFalse(kwargs["shell"])
            self.assertEqual(kwargs["cwd"], str(work.resolve()))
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

            def fake_popen(cmd, **kwargs):
                calls.append(cmd)
                return _FakePopen([json.dumps({"type": "text", "sessionID": "ses_1", "part": {"text": "OK"}}) + "\n"])

            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "Popen", side_effect=fake_popen):
                res = opencode_agent.run_agent("architect", "Plan change", cwd=work, model="vendor/session-pick")

            self.assertTrue(res["ok"])
            self.assertEqual(res["model"], "vendor/session-pick")
            self.assertEqual(calls[0][calls[0].index("-m") + 1], "vendor/session-pick")

    def test_run_agent_redacts_secrets_captures_safe_screenshots_and_detects_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            work = base / "repo"
            work.mkdir()
            brain_root = base / "ag_brain"
            parent_id = "8096ceed-ebf2-4eb4-a415-49c5e2b91172"
            (brain_root / parent_id / ".system_generated" / "swarm").mkdir(parents=True)
            (brain_root / parent_id / ".system_generated" / "swarm" / "members.json").write_text('{"members":{}}', encoding="utf-8")
            (brain_root / parent_id / ".system_generated" / "logs").mkdir(parents=True)
            (brain_root / parent_id / ".system_generated" / "logs" / "transcript.jsonl").write_text(
                json.dumps({"type": "PLANNER_RESPONSE", "content": "Launching opencode-agent run --title 'Ember Kairos K1-K3'"}) + "\n",
                encoding="utf-8",
            )

            # Create a valid >1024B PNG inside work, and an unsafe /etc/secret.png reference
            valid_png = work / "preview.png"
            valid_png.write_bytes(b"\x89PNG\r\n\x1a\n" + (b"\x00" * 1200))
            outside_png = base / "outside.png"
            outside_png.write_bytes(b"\x89PNG\r\n\x1a\n" + (b"\x00" * 1200))

            events = [
                json.dumps({
                    "type": "tool_use",
                    "sessionID": "ses_shot1",
                    "part": {
                        "tool": "bash",
                        "state": {
                            "input": {"command": "Bearer secret_token_123456789 && echo ok"},
                            "output": f"Saved {valid_png} and ignored {outside_png}",
                        },
                    },
                }) + "\n",
                json.dumps({"type": "text", "sessionID": "ses_shot1", "part": {"text": "Done api_key=supersecret999"}}) + "\n",
            ]

            with mock.patch.dict(os.environ, {"FLEET_PARENT_CONVERSATION_ID": "", "ANTIGRAVITY_CONVERSATION_ID": "", "OPENCODE_SESSION_ID": ""}), \
                 mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "Popen", return_value=_FakePopen(events)):
                res = opencode_agent.run_agent(
                    "general",
                    "Run with token=my_secret_value_abc",
                    cwd=work,
                    title="Ember Kairos K1-K3",
                    run_id="ocrun_sec_1",
                    brain_root=brain_root,
                )

            self.assertTrue(res["ok"])
            self.assertEqual(res["parent_conversation_id"], parent_id)

            tr_text = (Path(self._tmp_swarm.name) / "brain" / "ocrun_sec_1" / ".system_generated" / "logs" / "transcript.jsonl").read_text(encoding="utf-8")
            self.assertNotIn("my_secret_value_abc", tr_text)
            self.assertNotIn("secret_token_123456789", tr_text)
            self.assertNotIn("supersecret999", tr_text)
            self.assertIn("REDACTED", tr_text)

            shots = list((Path(self._tmp_swarm.name) / "brain" / "ocrun_sec_1" / "screenshots").glob("*.png"))
            self.assertEqual(len(shots), 1)
            self.assertIn("preview", shots[0].name)

    def test_run_agent_timeout_marks_error_and_kills_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "repo"
            work.mkdir()
            fake_clock = [100.0]

            def advance_clock(_idx, _line, _proc):
                fake_clock[0] = 200.0

            proc = _FakePopen(
                [
                    json.dumps({"type": "tool_use", "sessionID": "ses_to", "part": {"tool": "bash"}}) + "\n",
                    json.dumps({"type": "text", "sessionID": "ses_to", "part": {"text": "late"}}) + "\n",
                ],
                on_line=advance_clock,
            )

            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "Popen", return_value=proc), \
                 mock.patch.object(opencode_agent.time, "monotonic", side_effect=lambda: fake_clock[0]):
                with self.assertRaises(subprocess.TimeoutExpired):
                    opencode_agent.run_agent("verifier", "Hang", cwd=work, run_id="ocrun_timeout_1", timeout=10)

            self.assertTrue(proc.killed)
            manifest = json.loads((Path(self._tmp_swarm.name) / "runs" / "ocrun_timeout_1.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["status"], "error")
            self.assertIn("timed out", manifest["error"])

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
                {"agent": "verifier", "prompt": "hi", "cwd": work, "parent_conversation_id": "../escape"},
                {"agent": "verifier", "prompt": "hi", "cwd": work, "run_id": "../escape"},
                {"agent": "verifier", "prompt": "hi", "cwd": Path(tmp) / "does-not-exist"},
            ):
                with self.subTest(kwargs=kwargs):
                    with self.assertRaises(ValueError):
                        opencode_agent.run_agent(**kwargs)

            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "Popen", return_value=_FakePopen([])):
                res_empty = opencode_agent.run_agent("verifier", "Inspect", cwd=work)
            self.assertFalse(res_empty["ok"])
            self.assertIn("no reply text", res_empty["error"])

            err_json = json.dumps({
                "type": "error",
                "sessionID": "ses_err",
                "error": {"type": "provider.auth", "message": "sign-in expired"},
            }) + "\n"
            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "Popen", return_value=_FakePopen([err_json])):
                res = opencode_agent.run_agent("verifier", "Inspect", cwd=work)

            self.assertFalse(res["ok"])
            self.assertIn("sign-in expired", res["error"])
            with mock.patch.object(opencode_agent.shutil, "which", return_value="/usr/bin/opencode"), \
                 mock.patch.object(opencode_agent.subprocess, "Popen", return_value=_FakePopen([err_json])):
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
            run_def = next(t for t in listed["result"]["tools"] if t["name"] == "opencode_agent_run")
            self.assertIn("parent_conversation_id", run_def["inputSchema"]["properties"])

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
                 mock.patch.object(opencode_agent.subprocess, "Popen", return_value=_FakePopen([ok_line])):
                out_run = mcp_server.handle(
                    str(state),
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {
                            "name": "opencode_agent_run",
                            "arguments": {
                                "agent": "verifier",
                                "prompt": long_prompt,
                                "cwd": str(ROOT),
                                "parent_conversation_id": "22222222-2222-4222-8222-222222222222",
                            },
                        },
                    },
                )
            self.assertFalse(out_run["result"]["isError"], out_run)
            run_data = json.loads(out_run["result"]["content"][0]["text"])
            self.assertTrue(run_data["ok"])
            self.assertEqual(run_data["model"], "session-default")
            self.assertEqual(run_data["reply"], "PASS")
            self.assertEqual(run_data["parent_conversation_id"], "22222222-2222-4222-8222-222222222222")


if __name__ == "__main__":
    unittest.main()
