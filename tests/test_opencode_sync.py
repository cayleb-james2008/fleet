"""OpenCode swarm sync: real transcripts, board, plan, canonical members, GC."""
import importlib.util
import json
import os
import time
import unittest
from pathlib import Path

FLEET = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("oc_sync", FLEET / "scripts" / "opencode_swarm_sync.py")
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)

NOW = 1_796_900_000_000
DAY = 24 * 3600 * 1000


def sess(sid, *, parent=None, updated=NOW, busy=None, idle=None, archived=False, agent="mahoraga", title="Root title"):
    t = {"created": updated - 3600_000, "updated": updated}
    if busy is not None:
        t["busy"] = busy
    if idle is not None:
        t["idle"] = idle
    if archived:
        t["archived"] = updated
    s = {"id": sid, "title": title, "agent": agent, "time": t}
    if parent:
        s["parentID"] = parent
    return s


def user_msg(mid, created, text):
    return {"id": mid, "type": "user", "time": {"created": created}, "text": text}


def asst_msg(mid, created, *, completed=None, finish=None, text="", tools=(), reasoning="", tokens=None):
    content = []
    if reasoning:
        content.append({"type": "reasoning", "text": reasoning, "native": {"reasoningEncryptedContent": "DO_NOT_COPY"}})
    if text:
        content.append({"type": "text", "text": text})
    for name, inp, status in tools:
        content.append({"type": "tool", "id": f"part-{name}", "name": name, "state": {"status": status, "input": inp}})
    t = {"created": created}
    if completed:
        t["completed"] = completed
    m = {"id": mid, "type": "assistant", "time": t, "agent": "mahoraga",
         "model": {"providerID": "opencode-go", "id": "muse-test", "variant": "max"}, "content": content}
    if finish:
        m["finish"] = finish
    if tokens:
        m["tokens"] = tokens
    return m


class FakeFetcher:
    def __init__(self, sessions, messages):
        self._sessions = sessions
        self._messages = messages
        self.message_calls = []

    def sessions(self):
        return list(self._sessions)

    def fetch_messages(self, sid):
        self.message_calls.append(sid)
        return list(self._messages.get(sid, []))


class CanonicalTests(unittest.TestCase):
    def test_payload_matches_js_layout_byte_for_byte(self):
        members = {
            "mahoraga": {"conversation_id": "ses_root", "role": "coordinator", "desired_state": "RUNNING",
                         "desired_model": "", "applied_model": "", "workspace_mode": "inherit", "phase": "WAITING",
                         "wake_mode": "mentions", "wait_since": 0, "last_read_seq": 0, "last_nudged_seq": 0,
                         "last_park_blocked_seq": 0, "killed": False, "model": ""},
        }
        payload = sync.canonical_members_payload("Téxt — dash", members)
        # JS JSON.stringify keeps unicode raw; ensure_ascii=False must match.
        self.assertIn('"title": "Téxt — dash"', payload)
        self.assertTrue(payload.endswith("\n"))
        parsed = json.loads(payload)
        self.assertEqual(list(parsed["members"]["mahoraga"].keys()),
                         ["conversation_id", "role", "desired_state", "desired_model", "applied_model",
                          "workspace_mode", "phase", "wake_mode", "wait_since", "last_read_seq",
                          "last_nudged_seq", "last_park_blocked_seq", "killed", "model"])


class VerifierRegressionTests(unittest.TestCase):
    def test_window_default_is_seven_days(self):
        self.assertEqual(sync.WINDOW_DAYS, 7)

    def test_user_last_with_idle_timestamps_is_not_busy(self):
        s_idle = sess("ses_root12345", updated=NOW - 1000, busy=NOW - 9000, idle=NOW - 1000)
        msgs = [user_msg("m1", NOW - 9000, "hi")]
        self.assertFalse(sync.derive_busy(s_idle, msgs, NOW))
        s_busy = sess("ses_root12345", updated=NOW - 1000, busy=NOW - 1000)
        self.assertTrue(sync.derive_busy(s_busy, msgs, NOW))

    def test_summary_and_user_content_are_redacted(self):
        out = sync.tool_summary("subagent", {"agent": "general", "description": "token=supersecret123 do x"})
        self.assertNotIn("supersecret123", out)
        steps = sync.steps_from_messages([user_msg("m1", NOW, "the api_key=abc123secret value")])
        self.assertNotIn("abc123secret", steps[0]["content"])


class SelectTests(unittest.TestCase):
    def test_window_closure_and_archived(self):
        root_old = sess("ses_rootold1", updated=NOW - 8 * DAY, busy=NOW - 8 * DAY, idle=NOW - 8 * DAY)
        kid_recent = sess("ses_kidrecent1", parent="ses_rootold1", updated=NOW - 3600_000, agent="general")
        stray_old = sess("ses_strayold1", updated=NOW - 9 * DAY, busy=NOW - 9 * DAY, idle=NOW - 9 * DAY)
        arch_recent = sess("ses_archrecent1", updated=NOW - 1000, archived=True, agent="verifier")
        stale_busy = sess("ses_stalebusy1", updated=NOW - 9 * DAY, busy=NOW - 9 * DAY)
        self.assertNotIn("ses_stalebusy1", sync.select_sessions([stale_busy], NOW, window_days=7))
        kept = sync.select_sessions([root_old, kid_recent, stray_old, arch_recent], NOW, window_days=7)
        self.assertIn("ses_kidrecent1", kept)
        self.assertIn("ses_rootold1", kept, "ancestor of recent child is kept")
        self.assertNotIn("ses_strayold1", kept)
        self.assertNotIn("ses_archrecent1", kept, "archived with no recent kin is dropped")


class StepTests(unittest.TestCase):
    def test_steps_map_real_parts_and_never_copy_native(self):
        msgs = [
            user_msg("m1", NOW - 10000, "Do the thing"),
            asst_msg("m2", NOW - 9000, reasoning="**Plan the work**\nsteps", tools=(("execute", {"code": "run tests\nmore"}, "running"),)),
            asst_msg("m3", NOW - 5000, completed=NOW - 4000, finish="tool-calls", text="Checking.",
                     tools=(("read", {"path": "/home/example/Work/x.py"}, "completed"),),
                     tokens={"input": 10, "output": 5, "reasoning": 3, "cache": {"read": 7, "write": 0}}),
        ]
        steps = sync.steps_from_messages(msgs)
        self.assertEqual([s["type"] for s in steps], ["USER_INPUT", "PLANNER_RESPONSE", "PLANNER_RESPONSE"])
        self.assertEqual(steps[1]["tool_calls"][0]["name"], "execute")
        self.assertIn("run tests", steps[1]["tool_calls"][0]["args"]["toolSummary"])
        self.assertIn("x.py", steps[2]["tool_calls"][0]["args"]["toolSummary"])
        self.assertEqual(steps[2]["usage"], {"input_tokens": 10, "output_tokens": 5, "cache_read_tokens": 7})
        self.assertEqual(steps[2]["model"], "opencode-go/muse-test#max")
        self.assertTrue(steps[0]["created_at"].endswith("Z"))
        blob = json.dumps(steps)
        self.assertNotIn("DO_NOT_COPY", blob)
        self.assertNotIn("native", blob)

    def test_derive_busy_from_messages(self):
        s = sess("ses_root12345", updated=NOW, busy=NOW - 5000)
        final = [user_msg("m1", NOW - 9000, "hi"), asst_msg("m2", NOW - 8000, completed=NOW - 7000, finish="stop", text="done")]
        self.assertFalse(sync.derive_busy(s, final))
        tooling = [user_msg("m1", NOW - 9000, "hi"), asst_msg("m2", NOW - 8000, completed=NOW - 7000, finish="tool-calls", tools=(("execute", {"code": "x"}, "completed"),))]
        self.assertTrue(sync.derive_busy(s, tooling))
        running = [asst_msg("m2", NOW - 8000, tools=(("execute", {"code": "x"}, "running"),))]
        self.assertTrue(sync.derive_busy(s, running))
        awaiting = [user_msg("m1", NOW - 9000, "hi")]
        self.assertTrue(sync.derive_busy(s, awaiting))

    def test_idle_and_error_endings_are_terminal(self):
        msgs = [
            user_msg("m1", NOW - 9000, "hi"),
            asst_msg("m2", NOW - 8000, completed=NOW - 7000, finish="tool-calls",
                     tools=(("execute", {"code": "x"}, "completed"),)),
        ]
        err = asst_msg("m3", NOW - 6000, completed=NOW - 5000, finish="error")
        err["error"] = {"type": "aborted", "message": "Step interrupted"}
        msgs.append(err)
        msgs.append({"id": "m4", "type": "idle", "time": {"created": NOW - 4900}, "outcome": "interrupted"})
        steps = sync.steps_from_messages(msgs)
        self.assertEqual(steps[-2]["type"], "ERROR_MESSAGE")
        self.assertEqual(steps[-2]["error"], "Step interrupted")
        self.assertEqual(steps[-1]["type"], "PLANNER_RESPONSE")
        self.assertEqual(steps[-1].get("finish"), "idle")

    def test_terminalize_only_when_idle_and_unfinished(self):
        steps = [{"type": "PLANNER_RESPONSE", "step_index": 0, "created_at": "2026-01-01T00:00:00.000Z",
                  "tool_calls": [{"name": "execute", "args": {}}]}]
        out = sync.terminalize_steps(steps, busy=True, updated_ms=NOW)
        self.assertEqual(len(out), 1)
        out = sync.terminalize_steps(steps, busy=False, updated_ms=NOW)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[-1]["finish"], "idle")
        self.assertEqual(len(steps), 1, "input list not mutated")
        done = [{"type": "PLANNER_RESPONSE", "step_index": 0, "created_at": "2026-01-01T00:00:00.000Z", "content": "ok"}]
        self.assertEqual(len(sync.terminalize_steps(done, busy=False, updated_ms=NOW)), 1)

    def test_transcript_state_reads_only_the_tail(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "transcript.jsonl"
            p.write_text('{"type":"USER_INPUT"}\n{"type":"PLANNER_RESPONSE","tool_calls":[{"name":"execute"}]}\n')
            self.assertEqual(sync._transcript_state(Path(td), "ses_x"), "missing")  # wrong root layout -> missing
            root = Path(td)
            tpath = root / "brain" / "ses_x" / ".system_generated" / "logs" / "transcript.jsonl"
            tpath.parent.mkdir(parents=True)
            tpath.write_text(p.read_text())
            self.assertEqual(sync._transcript_state(root, "ses_x"), "working")
            tpath.write_text(p.read_text() + '{"type":"PLANNER_RESPONSE","finish":"idle"}\n')
            self.assertEqual(sync._transcript_state(root, "ses_x"), "terminal")

    def test_effective_busy_stale_user_last_and_final_text(self):
        # user-last, busy clock stuck, untouched >10m -> idle (defect 1)
        s = sess("ses_root12345", updated=NOW - 11 * 60 * 1000, busy=NOW - 11 * 60 * 1000)
        msgs = [user_msg("m1", NOW - 11 * 60 * 1000, "hi")]
        self.assertFalse(sync.effective_busy(s, msgs, NOW))
        # final text but busy clock not yet idle-stamped -> busy (JS convergence)
        s2 = sess("ses_root12345", updated=NOW - 1000, busy=NOW - 5000)
        msgs2 = [user_msg("m1", NOW - 9000, "hi"),
                 asst_msg("m2", NOW - 8000, completed=NOW - 7000, finish="stop", text="done")]
        self.assertTrue(sync.effective_busy(s2, msgs2, NOW))
        s3 = sess("ses_root12345", updated=NOW - 1000, busy=NOW - 9000, idle=NOW - 1000)
        self.assertFalse(sync.effective_busy(s3, msgs2, NOW))

    def test_redact_bearer_quoted_and_space_forms(self):
        cases = [
            "Authorization: Bearer BEARERSECRET4",
            '{"token": "QUOTEDSECRET"}',
            "api_key abc123secret value",
            "password=hunter2secret",
        ]
        cases += [
            "Bearer AbC123+/def456== rest",
            "password HunterPassSecret22",
            "token TokenEqSecret11",
            "secret SecretEqValue88",
            "{'token': 'SingleQuoteSecret1'}",
        ]
        for text in cases:
            out = sync._redact(text)
            for secret in ("BEARERSECRET4", "QUOTEDSECRET", "abc123secret", "hunter2secret",
                           "AbC123+/def456==", "HunterPassSecret22", "TokenEqSecret11",
                           "SecretEqValue88", "SingleQuoteSecret1"):
                self.assertNotIn(secret, out, text)
        msgs = [asst_msg("m1", NOW, completed=NOW + 1, finish="stop", text="password=TEXTSECRET3 done",
                         reasoning="**Head** token=THINKSECRET2")]
        steps = sync.steps_from_messages(msgs)
        blob = json.dumps(steps)
        self.assertNotIn("TEXTSECRET3", blob)
        self.assertNotIn("THINKSECRET2", blob)

    def test_transcript_conflicts_detects_clock_mismatch(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tpath = root / "brain" / "ses_x" / ".system_generated" / "logs" / "transcript.jsonl"
            tpath.parent.mkdir(parents=True)
            tpath.write_text('{"type":"PLANNER_RESPONSE","finish":"idle"}\n')
            busy_s = {"id": "ses_x", "time": {"busy": 10}}
            idle_s = {"id": "ses_x", "time": {"busy": 5, "idle": 10}}
            self.assertTrue(sync._transcript_conflicts(root, "ses_x", busy_s))
            self.assertFalse(sync._transcript_conflicts(root, "ses_x", idle_s))
            tpath.write_text('{"type":"PLANNER_RESPONSE","tool_calls":[{"name":"execute"}]}\n')
            self.assertTrue(sync._transcript_conflicts(root, "ses_x", idle_s))
            self.assertFalse(sync._transcript_conflicts(root, "ses_x", busy_s))
            # Last step larger than the old 8KB tail window must still read.
            big = '{"type":"PLANNER_RESPONSE","finish":"idle","content":"' + "x" * 20000 + '"}\n'
            tpath.write_text('{"type":"USER_INPUT"}\n' + big)
            self.assertEqual(sync._transcript_state(root, "ses_x"), "terminal")
            self.assertTrue(sync._transcript_conflicts(root, "ses_x", busy_s))

    def test_execute_summary_unwraps_command_wrapper(self):
        wrapped = "const sh=tools.shell; const r=await sh({command:`grep -rn foo bar/ | head -5\ntail`})"
        out = sync.tool_summary("execute", {"code": wrapped})
        self.assertIn("grep -rn foo bar/", out)
        self.assertNotIn("tools.shell", out)
        plain = sync.tool_summary("execute", {"code": "npm test 2>&1 | tail -5"})
        self.assertEqual(plain, "Run npm test 2>&1 | tail -5")

    def test_plan_from_latest_todowrite(self):
        msgs = [
            asst_msg("m1", NOW - 9000, completed=NOW - 8000, finish="tool-calls",
                     tools=(("todowrite", {"todos": [{"content": "old task", "status": "pending"}]}, "completed"),)),
            asst_msg("m2", NOW - 7000, completed=NOW - 6000, finish="tool-calls",
                     tools=(("todowrite", {"todos": [{"content": "first", "status": "completed"},
                                                      {"content": "second", "status": "in_progress"},
                                                      {"content": "third", "status": "pending"}]}, "completed"),)),
        ]
        plan = sync.plan_from_messages(msgs)
        self.assertEqual(plan["tasks"], {"first": "completed", "second": "in_progress", "third": "pending"})
        leak = [asst_msg("m9", NOW - 1000, completed=NOW - 900, finish="tool-calls",
                         tools=(("todowrite", {"todos": [{"content": "ship token=PlanSecretValue1 now", "status": "pending"}]}, "completed"),))]
        self.assertNotIn("PlanSecretValue1", json.dumps(sync.plan_from_messages(leak)))


class SyncIntegrationTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        scratch = Path.home() / "Work" / "scratch"
        self.tmp = Path(tempfile.mkdtemp(prefix="oc-sync-test-", dir=str(scratch) if scratch.is_dir() else None))
        self.root = self.tmp / "swarm"
        self.root.mkdir(parents=True)
        self.state = sync.new_sync_state()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _fixture(self):
        root_s = sess("ses_root12345", updated=NOW, busy=NOW - 60_000)
        kid = sess("ses_kid1234567", parent="ses_root12345", updated=NOW - 1000,
                   busy=NOW - 5000, idle=NOW - 1000, agent="general", title="child work")
        root_msgs = [
            user_msg("rm1", NOW - 120_000, "Fix the plugin"),
            asst_msg("rm2", NOW - 110_000, completed=NOW - 100_000, finish="tool-calls",
                     tools=(("todowrite", {"todos": [{"content": "audit", "status": "completed"},
                                                      {"content": "fix", "status": "in_progress"}]}, "completed"),
                            ("subagent", {"agent": "general", "description": "Audit lane", "prompt": "Audit the bridge./nSecond line"}, "completed"))),
            asst_msg("rm3", NOW - 90_000, tools=(("execute", {"code": "run checks"}, "running"),)),
        ]
        kid_msgs = [
            user_msg("km1", NOW - 100_000, "Audit the bridge.\nReport findings."),
            asst_msg("km2", NOW - 50_000, completed=NOW - 40_000, finish="stop", text="Bridge drops activity events.\nDetails follow."),
        ]
        return [root_s, kid], {"ses_root12345": root_msgs, "ses_kid1234567": kid_msgs}

    def test_sync_writes_transcript_board_plan_and_is_idempotent(self):
        sessions, messages = self._fixture()
        fetcher = FakeFetcher(sessions, messages)
        groups, writes, gc = sync.sync_once(fetcher, self.root, now_ms=NOW, state=self.state)
        self.assertEqual(groups, 1)
        self.assertGreater(writes, 0)
        brain = self.root / "brain"
        members = json.loads((brain / "ses_root12345/.system_generated/swarm/members.json").read_text())
        self.assertEqual(members["title"], "Root title")
        self.assertEqual(set(members["members"]), {"mahoraga", "general"})
        self.assertEqual(members["members"]["general"]["last_read_seq"], 2)
        kid_tr = (brain / "ses_kid1234567/.system_generated/logs/transcript.jsonl").read_text().strip().splitlines()
        self.assertEqual(len(kid_tr), 2)
        board = [json.loads(x) for x in (brain / "ses_root12345/.system_generated/swarm/board.jsonl").read_text().strip().splitlines()]
        self.assertEqual([b["seq"] for b in board], [1, 2])
        self.assertEqual(board[0]["kind"], "brief")
        self.assertIn("@general", board[0]["text"])
        self.assertEqual(board[1]["agent"], "general")
        self.assertIn("Bridge drops activity", board[1]["text"])
        plan = json.loads((brain / "ses_root12345/.system_generated/swarm/plan.json").read_text())
        self.assertEqual(plan["tasks"], {"audit": "completed", "fix": "in_progress"})
        members_path = brain / "ses_root12345/.system_generated/swarm/members.json"
        mtime1 = members_path.stat().st_mtime_ns
        groups2, writes2, gc2 = sync.sync_once(fetcher, self.root, now_ms=NOW, state=self.state)
        self.assertEqual(writes2, 0, "second identical sync writes nothing")
        self.assertEqual(members_path.stat().st_mtime_ns, mtime1)
        # Restart state: board dedupe survives via on-disk board.jsonl.
        groups3, writes3, gc3 = sync.sync_once(fetcher, self.root, now_ms=NOW, state=sync.new_sync_state())
        board3 = (brain / "ses_root12345/.system_generated/swarm/board.jsonl").read_text().strip().splitlines()
        self.assertEqual(len(board3), 2)

    def test_plan_persists_when_todowrite_leaves_tail(self):
        sessions, messages = self._fixture()
        sync.sync_once(FakeFetcher(sessions, messages), self.root, now_ms=NOW, state=self.state)
        plan_path = self.root / "brain" / "ses_root12345/.system_generated/swarm/plan.json"
        self.assertTrue(plan_path.exists())
        sessions2, _ = self._fixture()
        root2 = dict(sessions2[0])
        root2["time"] = dict(root2["time"], updated=NOW + 5000)
        msgs2 = [user_msg("rm1", NOW - 120000, "Fix the plugin"),
                 asst_msg("rm9", NOW + 4000, completed=NOW + 4500, finish="stop", text="all done")]
        fetch2 = FakeFetcher([root2, sessions2[1]], {"ses_root12345": msgs2, "ses_kid1234567": messages["ses_kid1234567"]})
        sync.sync_once(fetch2, self.root, now_ms=NOW + 5000, state=self.state)
        self.assertTrue(plan_path.exists())
        plan = json.loads(plan_path.read_text())
        self.assertEqual(plan["tasks"], {"audit": "completed", "fix": "in_progress"})

    def test_board_restores_from_archive_on_resume(self):
        arch = self.root / "brain-archive" / "ses_root12345/.system_generated/swarm"
        arch.mkdir(parents=True)
        (arch / "board.jsonl").write_text(json.dumps(
            {"seq": 1, "agent": "mahoraga", "text": "@general archived dispatch", "time": "2026-12-01 00:00:00",
             "kind": "brief", "request_id": "oc-dispatch-ses_kid1234567"}) + "\n")
        sessions, messages = self._fixture()
        sync.sync_once(FakeFetcher(sessions, messages), self.root, now_ms=NOW, state=self.state)
        board = [json.loads(x) for x in (self.root / "brain/ses_root12345/.system_generated/swarm/board.jsonl").read_text().strip().splitlines()]
        self.assertEqual([b["seq"] for b in board], [1, 2])
        self.assertIn("archived dispatch", board[0]["text"])

    def test_empty_session_list_never_gcs(self):
        stale = self.root / "brain" / "ses_stale00001" / ".system_generated" / "swarm"
        stale.mkdir(parents=True)
        (stale / "members.json").write_text("{}")
        groups, writes, gc = sync.sync_once(FakeFetcher([], {}), self.root, now_ms=NOW, state=self.state)
        self.assertEqual((groups, gc), (0, 0))
        self.assertTrue((stale / "members.json").exists())

    def test_gc_moves_stale_brain_dir_to_archive(self):
        stale = self.root / "brain" / "ses_stale00001" / ".system_generated" / "swarm"
        stale.mkdir(parents=True)
        mf = stale / "members.json"
        mf.write_text("{}")
        old = (NOW - 10 * DAY) / 1000
        os.utime(mf, (old, old))
        sessions, messages = self._fixture()
        sync.sync_once(FakeFetcher(sessions, messages), self.root, now_ms=NOW, state=self.state)
        self.assertFalse((self.root / "brain" / "ses_stale00001").exists())
        self.assertTrue((self.root / "brain-archive" / "ses_stale00001" / ".system_generated" / "swarm" / "members.json").exists())

    def test_active_ids_and_stale_user_input_terminalized(self):
        # Session whose clock never got time.idle, is NOT in active_ids, and has trailing USER_INPUT on disk.
        s = sess("ses_stuckuser1", updated=NOW - 1000, busy=NOW - 5000)
        msgs = [user_msg("m1", NOW - 5000, "Do the thing")]
        class ActiveFetcher(FakeFetcher):
            def __init__(self, sessions, messages, active):
                super().__init__(sessions, messages)
                self._active = active
            def active_ids(self):
                return set(self._active)
        fetcher = ActiveFetcher([s], {"ses_stuckuser1": msgs}, active=set())
        sync.sync_once(fetcher, self.root, now_ms=NOW, state=self.state)
        tpath = self.root / "brain" / "ses_stuckuser1" / ".system_generated" / "logs" / "transcript.jsonl"
        lines = [json.loads(x) for x in tpath.read_text().strip().splitlines()]
        self.assertEqual(lines[-1].get("finish"), "idle")
        members = json.loads((self.root / "brain" / "ses_stuckuser1/.system_generated/swarm/members.json").read_text())
        self.assertEqual(members["members"]["mahoraga"]["phase"], "WAITING")

    def test_stale_user_input_terminalizes_even_when_updated_unchanged(self):
        # First sync while busy (<10m): transcript ends with USER_INPUT.
        s = sess("ses_abandoned1", updated=NOW - 60_000)
        msgs = [user_msg("m1", NOW - 60_000, "Hello")]
        fetcher = FakeFetcher([s], {"ses_abandoned1": msgs})
        sync.sync_once(fetcher, self.root, now_ms=NOW, state=self.state)
        # 15 minutes pass, session.time.updated did NOT change -> must still conflict & terminalize.
        sync.sync_once(fetcher, self.root, now_ms=NOW + 15 * 60 * 1000, state=self.state)
        tpath = self.root / "brain" / "ses_abandoned1" / ".system_generated" / "logs" / "transcript.jsonl"
        lines = [json.loads(x) for x in tpath.read_text().strip().splitlines()]
        self.assertEqual(lines[-1].get("finish"), "idle")

    def test_board_masks_home_paths_and_synthesizes_worker_plan(self):
        root_s = sess("ses_rootplan1", updated=NOW, busy=NOW - 5000, title="Card game polish")
        kid = sess("ses_kidplan01", parent="ses_rootplan1", updated=NOW - 1000, busy=NOW - 5000, idle=NOW - 1000, agent="explore", title="Scout repo")
        sample_home = str(Path.home())
        root_msgs = [user_msg("rm1", NOW - 10_000, f"Inspect {sample_home}/Work/projects/open-ro")]
        kid_msgs = [
            user_msg("km1", NOW - 9000, f"Check {sample_home}/Work/projects/open-ro"),
            asst_msg("km2", NOW - 4000, completed=NOW - 3000, finish="stop", text=f"Found {sample_home}/Work/projects/open-ro/README.md ok."),
        ]
        fetcher = FakeFetcher([root_s, kid], {"ses_rootplan1": root_msgs, "ses_kidplan01": kid_msgs})
        sync.sync_once(fetcher, self.root, now_ms=NOW, state=self.state)
        board_text = (self.root / "brain/ses_rootplan1/.system_generated/swarm/board.jsonl").read_text()
        self.assertNotIn(sample_home, board_text)
        self.assertIn("~/Work/projects/open-ro", board_text)
        plan = json.loads((self.root / "brain/ses_rootplan1/.system_generated/swarm/plan.json").read_text())
        self.assertEqual(plan["goal"], "Card game polish")
        self.assertTrue(len(plan.get("workstreams", [])) >= 1)
        self.assertEqual(plan["workstreams"][0]["status"], "done")

    def test_execute_summary_unwraps_codemode_helpers_and_empty_streaming_input(self):
        edit_code = 'const ACL="/home/example/Work/projects/acl";\nawait tools.edit({path: ACL+"/tests/test_hero.luau", oldString:"a", newString:"b"});'
        self.assertIn("test_hero.luau", sync.tool_summary("execute", {"code": edit_code}))
        shell_code = 'const r=await tools.shell({command:"timeout 300 bash tools/verify.sh"});'
        self.assertEqual(sync.tool_summary("execute", {"code": shell_code}), "Run timeout 300 bash tools/verify.sh")
        self.assertEqual(sync.tool_summary("execute", {}), "Running Code Mode")

    def test_multiline_tools_edit_and_url_home_path_preserved(self):
        multi = 'await tools.edit({\n  path: "/home/example/Work/projects/fleet/README.md",\n  oldString: "a",\n  newString: "b",\n});'
        self.assertEqual(sync.tool_summary("execute", {"code": multi}), "Edit README.md")
        self.assertEqual(sync._mask_home("https://example.com/home/user/docs"), "https://example.com/home/user/docs")
        self.assertEqual(sync._mask_home(f"Check {Path.home()}/Work/a.py"), "Check ~/Work/a.py")

    def test_stale_transcript_terminalizes_even_when_api_returns_only_switch_events(self):
        # Pre-existing on-disk transcript ending in USER_INPUT, while API only returns switch events.
        tpath = self.root / "brain" / "ses_switchonly1" / ".system_generated" / "logs" / "transcript.jsonl"
        tpath.parent.mkdir(parents=True)
        tpath.write_text('{"type": "USER_INPUT", "step_index": 0, "created_at": "2026-12-10T11:53:30.931Z", "content": "hi"}\n')
        s = sess("ses_switchonly1", updated=NOW - 1000)
        switch_msgs = [
            {"id": "m1", "type": "agent-switched", "time": {"created": NOW - 1000}, "agent": "mahoraga"},
            {"id": "m2", "type": "model-switched", "time": {"created": NOW - 999}, "model": {"id": "x"}},
        ]
        fetcher = FakeFetcher([s], {"ses_switchonly1": switch_msgs})
        sync.sync_once(fetcher, self.root, now_ms=NOW + 15 * 60 * 1000, state=self.state)
        lines = [json.loads(x) for x in tpath.read_text().strip().splitlines()]
        self.assertEqual(lines[-1].get("finish"), "idle")

    def test_extracts_visual_progress_screenshots_from_messages(self):
        import base64
        import struct
        import zlib

        def make_png(w=40, h=40, color=(20, 120, 220, 255)):
            raw = b"".join(b"\x00" + bytes(color) * w for _ in range(h))
            def chunk(tag, data):
                return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
            pad = chunk(b"tEXt", b"Comment\x00" + b"A" * 1100)
            return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + pad + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")

        png1 = make_png(color=(255, 0, 0, 255))
        png2 = make_png(color=(0, 255, 0, 255))
        local_png = self.tmp / "capture-1.png"
        local_png.write_bytes(png1)
        b64_png2 = "data:image/png;base64," + base64.b64encode(png2).decode()
        tiny_png = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nbad").decode()

        s = sess("ses_shots0001", updated=NOW, busy=NOW - 1000)
        msgs = [
            user_msg("u1", NOW - 9000, "Verify UI"),
            {
                "id": "a1",
                "type": "assistant",
                "time": {"created": NOW - 5000, "completed": NOW - 4000},
                "content": [
                    {
                        "type": "tool",
                        "name": "execute",
                        "state": {
                            "status": "completed",
                            "input": {"code": "take shot"},
                            "content": [
                                {"type": "text", "text": json.dumps({"type": "media", "mime": "image/png", "uri": local_png.as_uri()})},
                                {"type": "file", "mime": "image/png", "uri": b64_png2},
                                {"type": "file", "mime": "image/png", "uri": tiny_png},
                            ],
                        },
                    }
                ],
            },
        ]
        sync.sync_once(FakeFetcher([s], {"ses_shots0001": msgs}), self.root, now_ms=NOW, state=self.state)
        shots_dir = self.root / "brain" / "ses_shots0001" / "screenshots"
        files = sorted(shots_dir.glob("shot-*"))
        self.assertEqual(len(files), 2)
        self.assertTrue(all(f.stat().st_size >= 1024 for f in files))

        # Edge cases: parent-dir symlink, /./ sensitive bypass, percent-encoded space, wrapped 8MiB, paired JPEG skip, 16-cap
        target_dir = self.tmp / "secret_target"
        target_dir.mkdir()
        (target_dir / "leak.png").write_bytes(png1)
        alias_dir = self.tmp / "alias_dir"
        alias_dir.symlink_to(target_dir)
        self.assertIsNone(sync._read_safe_image_file((alias_dir / "leak.png").as_uri()))
        fifo_path = self.tmp / "pipe.png"
        os.mkfifo(fifo_path)
        self.assertIsNone(sync._read_safe_image_file(fifo_path.as_uri()))

        sens_dir = self.tmp / ".config" / "opencode"
        sens_dir.mkdir(parents=True)
        (sens_dir / "shot.png").write_bytes(png1)
        self.assertIsNone(sync._read_safe_image_file(f"file://{self.tmp}/.config/./opencode/shot.png"))

        space_png = self.tmp / "my shot.png"
        space_png.write_bytes(png1)
        space_msgs = [asst_msg("a_sp", NOW, completed=NOW + 1, finish="stop", tools=(
            ("execute", {"code": "x"}, "completed"),
        ))]
        space_msgs[0]["content"][0]["state"]["content"] = [
            {"type": "text", "text": json.dumps({"type": "media", "mime": "image/png", "uri": space_png.as_uri()})},
            {"type": "file", "mime": "image/jpeg", "uri": "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0" + b"J" * 1200).decode()},
        ]
        self.assertEqual(len(sync._extract_message_shots(space_msgs)), 1)

        # Wrapped exact 8 MiB JPEG base64 must succeed; 8 MiB + 1 must fail.
        exact_8m = b"\xff\xd8\xff\xe0" + b"A" * (8 * 1024 * 1024 - 4)
        b64_8m = base64.b64encode(exact_8m).decode()
        wrapped_8m = "\n".join(b64_8m[i:i+76] for i in range(0, len(b64_8m), 76))
        self.assertIsNotNone(sync._decode_data_image("data:image/jpeg;base64," + wrapped_8m))
        over_8m = exact_8m + b"B"
        self.assertIsNone(sync._decode_data_image("data:image/jpeg;base64," + base64.b64encode(over_8m).decode()))

        # 16-shot cap pruning
        cap_msgs = []
        for idx in range(20):
            img = make_png(color=(idx, 10, 20, 255))
            cap_msgs.append({
                "id": f"c{idx}",
                "type": "assistant",
                "time": {"created": NOW + idx * 1000, "completed": NOW + idx * 1000 + 100},
                "content": [{"type": "file", "mime": "image/png", "uri": "data:image/png;base64," + base64.b64encode(img).decode()}],
            })
        sync._sync_screenshots(self.root, "ses_cap0001", cap_msgs)
        self.assertEqual(len(list((self.root / "brain" / "ses_cap0001" / "screenshots").glob("shot-*"))), 16)

    def test_execute_skips_const_setup_lines_and_preserves_shot_slug(self):
        code = 'const tag = "v1";\nlet res = await tools.websearch({ query: "opencode ultra" });'
        self.assertEqual(sync.tool_summary("execute", {"code": code}), "Search web opencode ultra")
        self.assertEqual(sync.tool_summary("execute", {"code": "await tools.edit({\n  path: target"}), "Edit file via Code Mode")
        self.assertEqual(sync.tool_summary("execute", {"code": "await tools.shell({"}), "Run shell command via Code Mode")
        import struct, zlib
        def make_png():
            raw = b"\x00" + b"\xff\x00\x00\xff" * 10
            def chunk(tag, data):
                return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            ihdr = struct.pack(">IIBBBBB", 10, 1, 8, 6, 0, 0, 0)
            pad = chunk(b"tEXt", b"Comment\x00" + b"A" * 1100)
            return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + pad + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
        named_png = self.tmp / "upgrades-844x390.png"
        named_png.write_bytes(make_png())
        msgs = [asst_msg("a_slug", NOW, completed=NOW + 1, finish="stop", tools=(("execute", {"code": "x"}, "completed"),))]
        msgs[0]["content"][0]["state"]["content"] = [
            {"type": "text", "text": json.dumps({"type": "media", "mime": "image/png", "uri": named_png.as_uri()})},
        ]
        sync._sync_screenshots(self.root, "ses_slug0001", msgs)
        files = list((self.root / "brain" / "ses_slug0001" / "screenshots").glob("shot-*"))
        self.assertEqual(len(files), 1)
        self.assertIn("upgrades-844x390", files[0].name)

    def test_active_archived_session_stays_visible_with_transcript_until_idle(self):
        arch_busy = sess("ses_archbusy1", updated=NOW - 1000, busy=NOW - 1000, archived=True, agent="general", title="Ember Run")
        msgs_busy = [
            user_msg("u1", NOW - 2000, "Fix it"),
            asst_msg("a1", NOW - 1000, tools=(("read", {"path": "/tmp/foo.py"}, "running"),)),
        ]
        sync.sync_once(FakeFetcher([arch_busy], {"ses_archbusy1": msgs_busy}), self.root, now_ms=NOW, state=self.state)
        members_path = self.root / "brain" / "ses_archbusy1" / ".system_generated" / "swarm" / "members.json"
        tr_path = self.root / "brain" / "ses_archbusy1" / ".system_generated" / "logs" / "transcript.jsonl"
        self.assertTrue(members_path.exists())
        self.assertTrue(tr_path.exists())
        members = json.loads(members_path.read_text())["members"]
        self.assertFalse(members["general"]["killed"])
        self.assertEqual(members["general"]["phase"], "RUNNING")
        self.assertEqual(members["general"]["wake_mode"], "working")

        # Once the archived session goes idle, it transitions cleanly to killed/WAITING
        arch_done = sess("ses_archbusy1", updated=NOW + 1000, busy=NOW - 1000, idle=NOW + 1000, archived=True, agent="general", title="Ember Run")
        msgs_done = [
            user_msg("u1", NOW - 2000, "Fix it"),
            asst_msg("a1", NOW + 1000, completed=NOW + 1000, finish="stop", text="All done"),
        ]
        sync.sync_once(FakeFetcher([arch_done], {"ses_archbusy1": msgs_done}), self.root, now_ms=NOW + 1000, state=self.state)
        self.assertFalse(members_path.exists() and json.loads(members_path.read_text())["members"] == {})
        if members_path.exists():
            members_after = json.loads(members_path.read_text())["members"]
            self.assertTrue(members_after["general"]["killed"])


if __name__ == "__main__":
    unittest.main()
