"""The sync costs nothing without a pane viewer, and does not refetch unchanged sessions."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_opencode_sync import NOW, FakeFetcher, asst_msg, sess, sync, user_msg

idle = sync.sync_idle


class StubApi(BaseHTTPRequestHandler):
    calls: list = []

    def do_GET(self):
        self.calls.append(self.path)
        body = json.dumps({"data": []}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class ViewerGateTests(unittest.TestCase):
    def setUp(self):
        StubApi.calls = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), StubApi)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        fetcher = sync.HttpFetcher(f"http://127.0.0.1:{server.server_port}", "stub")
        self.sync_pass = lambda: sync.sync_once(fetcher, self.root)

    def run_turns(self, turns, on_sleep=lambda n: None):
        slept = []

        def sleep(seconds):
            slept.append(seconds)
            on_sleep(len(slept))

        idle.run_loop(self.root, self.sync_pass, 3.0, sleep=sleep, turns=turns)
        return slept

    def test_no_viewer_means_no_api_calls(self):
        self.assertEqual(self.run_turns(5), [1.0] * 5)
        self.assertEqual(StubApi.calls, [])

    def test_viewer_arriving_triggers_a_pass_within_one_turn(self):
        seen = []

        def arrive(n):
            seen.append(len(StubApi.calls))
            if n == 2:
                (self.root / idle.VIEWER_FILE).touch()

        self.assertEqual(self.run_turns(3, arrive), [1.0, 1.0, 3.0])
        self.assertEqual(seen[:2], [0, 0])
        self.assertGreater(seen[2], 0)

    def test_viewer_who_stopped_asking_stops_counting(self):
        signal = self.root / idle.VIEWER_FILE
        signal.touch()
        old = signal.stat().st_mtime - idle.VIEWER_TTL_S - 1
        os.utime(signal, (old, old))
        self.run_turns(3)
        self.assertEqual(StubApi.calls, [])


class RenewTests(unittest.TestCase):
    def test_the_same_process_runs_the_new_code_after_an_update(self):
        with tempfile.TemporaryDirectory() as folder:
            scripts = Path(folder) / "scripts"
            scripts.mkdir()
            shutil.copy(idle.__file__, scripts / "sync_idle.py")
            main = scripts / "main.py"

            def write(word):
                main.write_text(f"import os, sys, time\nsys.path.insert(0, {str(scripts)!r})\nimport sync_idle\nfrom pathlib import Path\n"
                                "said = []\ndef nap(seconds):\n"  # speaks once the loop runs: an update before that is no update
                                f"    said or print({word!r}, os.getpid(), sys.argv[1:], flush=True)\n"
                                "    said.append(1)\n    time.sleep(seconds)\n"
                                f"sync_idle.run_loop(Path({folder!r}), None, 0.5, sleep=nap, renew_s=0.2, turns={3 if word == 'new' else 40})\n")

            write("old")
            child = subprocess.Popen([sys.executable, "-I", str(main), "--interval", "3"], stdout=subprocess.PIPE, text=True)
            self.addCleanup(child.kill)
            first = child.stdout.readline()
            write("new")
            self.assertEqual((first, child.communicate(timeout=30)[0]),
                             tuple(f"{word} {child.pid} ['--interval', '3']\n" for word in ("old", "new")))


class NoRefetchTests(unittest.TestCase):
    def test_conflicting_idle_session_is_refetched_once_until_it_changes(self):
        root_session = sess("ses_root", updated=NOW - 1000, idle=NOW - 1000)
        # A running tool in an idle session: the transcript keeps disagreeing.
        msgs = [user_msg("m1", NOW - 3000, "go"),
                asst_msg("m2", NOW - 2000, tools=[("shell", {"command": "ls"}, "running")])]
        fetcher = FakeFetcher([root_session], {"ses_root": msgs})
        state = sync.new_sync_state()
        conflicting = sync._transcript_conflicts
        sync._transcript_conflicts = lambda *a, **k: True
        self.addCleanup(setattr, sync, "_transcript_conflicts", conflicting)
        with tempfile.TemporaryDirectory() as td:
            for turn in range(6):
                sync.sync_once(fetcher, Path(td), now_ms=NOW + turn * 3000, state=state)
            self.assertEqual(len(fetcher.message_calls), 2)  # first read, one retry
            root_session["time"]["updated"] = NOW
            sync.sync_once(fetcher, Path(td), now_ms=NOW + 30_000, state=state)
            self.assertEqual(len(fetcher.message_calls), 3)


class ScanOnceTests(unittest.TestCase):
    def test_finished_messages_are_searched_for_images_once(self):
        running = asst_msg("m2", NOW)
        msgs = [user_msg("m1", NOW - 1, "go"), running]
        new, done = sync.sync_idle.unscanned(msgs, set(), sync._msg_kind)
        self.assertEqual([m["id"] for m in new], ["m1", "m2"])
        running["time"]["completed"] = NOW + 1
        new, done = sync.sync_idle.unscanned(msgs, done, sync._msg_kind)
        self.assertEqual([m["id"] for m in new], ["m2"])
        self.assertEqual(sync.sync_idle.unscanned(msgs, done, sync._msg_kind)[0], [])

    def test_redaction_hint_covers_every_form(self):
        for line in ("PASSWORD=hunter22", "passwd: abcdefgh", "Secret = s3cr3tvalue", "api-key: abc", "APIKEY=abc",
                     "access_token=abc", "client_secret: abc", "Authorization: abc", "Bearer abcdefgh12"):
            self.assertIn("REDACTED", sync._redact(line), line)


class SlimTests(unittest.TestCase):
    def test_kept_messages_carry_no_tool_output_or_files_and_read_the_same(self):
        todo = asst_msg("m2", NOW, completed=NOW, finish="tool-calls",
                        tools=[("todowrite", {"todos": [{"content": "a", "status": "pending"}]}, "completed")])
        big = asst_msg("m3", NOW + 1, completed=NOW + 1, finish="tool-calls",
                       tools=[("read", {"path": "x" * 500}, "completed")])
        big["content"][0]["state"]["content"] = [{"type": "file", "uri": "data:image/png;base64," + "A" * 5000}]
        final = asst_msg("m4", NOW + 2, completed=NOW + 2, finish="stop", text="done")
        msgs = [user_msg("m1", NOW - 1, "go"), todo, big, final]
        slim = sync.sync_idle.slim_messages(msgs, sync._msg_kind, sync._parts)
        self.assertEqual([m["id"] for m in slim], ["m1", "m2", "m4"])
        self.assertEqual(sync.plan_from_messages(slim), sync.plan_from_messages(msgs))
        self.assertEqual(sync._last_final(slim), sync._last_final(msgs))
        self.assertEqual(sync._first_user_text(slim), "go")
        only_big = sync.sync_idle.slim_messages([big], sync._msg_kind, sync._parts)
        self.assertLess(len(json.dumps(only_big)), 600)


if __name__ == "__main__":
    unittest.main()
