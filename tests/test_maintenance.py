import json
import multiprocessing
import os
import signal
import subprocess
import threading
import time
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from harness_runtime import maintenance, research

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
SOURCE = {"id": "sample", "name": "Sample SDK", "repository": "example/project", "url": "https://api.github.com/repos/example/project/releases/latest"}


def seed(directory):
    raw = json.dumps({"tag_name": "v1", "name": "Version 1", "published_at": "2026-12-01T00:00:00Z", "html_url": "https://github.com/example/project/releases/tag/v1", "body": "Public notes", "draft": False, "prerelease": False}).encode()
    research.run_cycle(directory, now=NOW, sources=[SOURCE], fetcher=lambda *_: (raw, {}))


def invoke(directory, script, marker):
    maintenance.dispatch_reviews(directory, [sys.executable, script, marker], timeout=5)


class MaintenanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        seed(self.root)
        self.marker = self.root / "runner-calls"

    def script(self, code):
        path = self.root / "runner.py"
        path.write_text(code)
        return [sys.executable, str(path), str(self.marker)]

    def good_runner(self):
        return self.script('''import json, sys, time\njob=json.load(sys.stdin)\nassert "PRIVATE-DATA-MARKER" not in json.dumps(job)\nassert "untrusted" in job["instruction"].lower()\nwith open(sys.argv[1],"a") as f: f.write("called\\n")\ntime.sleep(0.2)\nprint(json.dumps({"schema_version":1,"job_id":job["job_id"],"outcome":"propose_skill_change","summary":"Consider improving context handling.","evidence":[{"url":"https://github.com/example/project/releases/tag/v1","observation":"A relevant release is available."}],"proposed_skill_changes":[{"skill":"harness-core","change":"Evaluate a new context policy.","reason":"The release may affect context.","validation_needed":["Compare behavior with a controlled test."]}]}))\n''')

    def test_missing_runner_reported_without_dispatch(self):
        report = maintenance.dispatch_reviews(self.root)
        self.assertEqual(report["status"], "runner_not_configured")
        self.assertEqual(report["pending_findings"], 1)
        self.assertEqual(maintenance.list_reviews(self.root)["jobs"], {})

    def test_review_is_scoped_persisted_unvalidated_and_not_replayed(self):
        path = self.root / "research-state.json"
        state = json.loads(path.read_text())
        state["pending_changes"][0]["private_context"] = "PRIVATE-DATA-MARKER"
        path.write_text(json.dumps(state))
        argv = self.good_runner()
        first = maintenance.dispatch_reviews(self.root, argv, timeout=5)
        self.assertEqual(first["processed"], 1)
        self.assertEqual(first["results"][0]["status"], "completed")
        second = maintenance.dispatch_reviews(self.root, argv, timeout=5)
        self.assertEqual(second["processed"], 0)
        self.assertEqual(self.marker.read_text(), "called\n")
        records = maintenance.list_reviews(self.root)["jobs"]
        record = next(iter(records.values()))
        self.assertEqual(record["review"]["validation_status"], "not_validated")
        self.assertFalse(record["review"]["applied"])
        self.assertEqual(record["review"]["evidence"][0]["verification"], "unverified")
        self.assertEqual(record["source_id"], "sample")
        self.assertEqual(len(research._load(path)["pending_changes"]), 1)
        self.assertNotIn("PRIVATE-DATA-MARKER", json.dumps(records))
        self.assertNotIn(str(self.root / "runner.py"), json.dumps(records))

    def test_concurrent_dispatch_deduplicates_runner(self):
        argv = self.good_runner()
        ctx = multiprocessing.get_context("spawn")
        processes = [ctx.Process(target=invoke, args=(str(self.root), argv[1], argv[2])) for _ in range(2)]
        for proc in processes: proc.start()
        for proc in processes: proc.join(10)
        self.assertEqual([p.exitcode for p in processes], [0, 0])
        self.assertEqual(self.marker.read_text(), "called\n")
        self.assertEqual(len(maintenance.list_reviews(self.root)["jobs"]), 1)

    def test_interrupted_job_is_not_replayed_without_explicit_override(self):
        state_path = self.root / "research-state.json"
        finding = research._load(state_path)["pending_changes"][0]
        job_id, _ = maintenance._snapshot(finding)
        directory = self.root / "maintenance"
        directory.mkdir()
        (directory / "reviews.json").write_text(json.dumps({"schema_version": 1, "jobs": {job_id: {"status": "running"}}}))
        argv = self.good_runner()
        self.assertEqual(maintenance.dispatch_reviews(self.root, argv, timeout=5)["processed"], 0)
        self.assertFalse(self.marker.exists())
        self.assertEqual(maintenance.dispatch_reviews(self.root, argv, timeout=5, retry_uncertain=True)["processed"], 1)

    def test_failure_is_persisted_without_stderr_or_arguments_and_requires_retry(self):
        bad = self.script('''import sys\nsys.stderr.write("api_key=SECRET_VALUE_123456\\n")\nsys.exit(2)\n''')
        first = maintenance.dispatch_reviews(self.root, bad, timeout=5)
        self.assertEqual(first["results"][0]["error"], "runner_nonzero_exit")
        serialized = json.dumps(maintenance.list_reviews(self.root))
        self.assertNotIn("SECRET_VALUE_123456", serialized)
        self.assertNotIn(str(self.root / "runner.py"), serialized)
        good = self.good_runner()
        self.assertEqual(maintenance.dispatch_reviews(self.root, good, timeout=5)["processed"], 0)
        self.assertEqual(maintenance.dispatch_reviews(self.root, good, timeout=5, retry_failed=True)["results"][0]["status"], "completed")

    def test_timeout_and_output_overflow_are_bounded(self):
        slow = self.script('''import time\ntime.sleep(5)\n''')
        result = maintenance.dispatch_reviews(self.root, slow, timeout=0.2)
        self.assertEqual(result["results"][0]["error"], "runner_timeout")
        big = self.script('''import sys\nsys.stdout.write("x" * 100000)\nsys.stdout.flush()\n''')
        result = maintenance.dispatch_reviews(self.root, big, timeout=5, retry_failed=True)
        self.assertEqual(result["results"][0]["error"], "runner_output_too_large")

    def test_unstructured_wrong_job_and_secret_output_are_rejected_without_recording_content(self):
        for value in ["not JSON", json.dumps({"schema_version": 1, "job_id": "wrong", "outcome": "no_change", "summary": "ok"})]:
            with self.subTest(value=value):
                argv = self.script("print(" + repr(value) + ")")
                result = maintenance.dispatch_reviews(self.root, argv, timeout=5, retry_failed=True)
                self.assertEqual(result["results"][0]["error"], "runner_invalid_output")
        secret = self.script('''import json,sys\nj=json.load(sys.stdin)\nprint(json.dumps({"schema_version":1,"job_id":j["job_id"],"outcome":"no_change","summary":"api_key=PRIVATECREDENTIAL123"}))\n''')
        result = maintenance.dispatch_reviews(self.root, secret, timeout=5, retry_failed=True)
        self.assertEqual(result["results"][0]["error"], "runner_invalid_output")
        self.assertNotIn("PRIVATECREDENTIAL123", json.dumps(maintenance.list_reviews(self.root)))

    def isolated_dispatch(self, argv, extra_env):
        env = {"PATH": os.defpath}
        if os.name == "nt": env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "C:\\Windows")
        env.update(extra_env)
        code = "from harness_runtime.maintenance import dispatch_reviews; import json; print(json.dumps(dispatch_reviews(" + repr(str(self.root)) + ", " + repr(argv) + ", timeout=5)))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, env=env, timeout=8)

    def test_custom_runner_environment_is_minimal_and_opt_in_is_explicit(self):
        runner = self.script('''import json,os,sys
job=json.load(sys.stdin)
assert "UNRELATED_SERVICE_TOKEN" not in os.environ
assert "UNRELATED_SERVICE_CREDENTIALS" not in os.environ
assert "HINDSIGHT_API_KEY" not in os.environ
assert "HARNESS_REVIEW_API_KEY" not in os.environ
assert os.environ.get("CUSTOM_APPROVED") == "allowed"
print(json.dumps({"schema_version":1,"job_id":job["job_id"],"outcome":"no_change","summary":"Review complete."}))
''')
        env = {"UNRELATED_SERVICE_TOKEN": "PRIVATE-ONE", "UNRELATED_SERVICE_CREDENTIALS": "PRIVATE-TWO", "HINDSIGHT_API_KEY": "PRIVATE-THREE", "HARNESS_REVIEW_API_KEY": "PRIVATE-FOUR", "CUSTOM_APPROVED": "allowed", "HARNESS_REVIEWER_ENV_ALLOW": '["CUSTOM_APPROVED"]'}
        result = self.isolated_dispatch(runner, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["results"][0]["status"], "completed")
        self.assertNotIn(b"PRIVATE-", result.stdout + result.stderr)

    def test_builtin_environment_excludes_unrelated_secret_names(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "research-reviewer.py"
        env = {"PATH": os.defpath, "HARNESS_REVIEW_MODEL": "synthetic-model", "HARNESS_REVIEW_API_KEY": "synthetic-key", "UNRELATED_SERVICE_TOKEN": "PRIVATE-ONE", "UNRELATED_SERVICE_CREDENTIALS": "PRIVATE-TWO", "HINDSIGHT_API_KEY": "PRIVATE-THREE"}
        if os.name == "nt": env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "C:\\Windows")
        code = "import json,sys; from harness_runtime.maintenance import _child_environment; print(json.dumps(sorted(_child_environment([sys.executable, " + repr(str(script)) + "]).keys())))"
        result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        names = json.loads(result.stdout)
        self.assertIn("HARNESS_REVIEW_API_KEY", names)
        for name in ("UNRELATED_SERVICE_TOKEN", "UNRELATED_SERVICE_CREDENTIALS", "HINDSIGHT_API_KEY"):
            self.assertNotIn(name, names)
        self.assertNotIn(b"PRIVATE-", result.stdout + result.stderr)

    def test_builtin_runner_receives_only_review_settings_end_to_end(self):
        from test_review_runner import Handler
        from http.server import ThreadingHTTPServer
        Handler.calls = []
        Handler.mode = "ok"
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            script = Path(__file__).resolve().parents[1] / "scripts" / "research-reviewer.py"
            env = {"HARNESS_REVIEW_API_URL": f"http://127.0.0.1:{server.server_port}/v1/chat/completions", "HARNESS_REVIEW_MODEL": "hy4-flash", "HARNESS_REVIEW_API_KEY": "TEST_PROVIDER_KEY", "HARNESS_REVIEW_MAX_TOKENS": "321", "UNRELATED_SERVICE_TOKEN": "PRIVATE-ONE", "HINDSIGHT_API_KEY": "PRIVATE-THREE"}
            result = self.isolated_dispatch([sys.executable, str(script)], env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["results"][0]["status"], "completed")
            self.assertEqual(len(Handler.calls), 1)
            _path, headers, body = Handler.calls[0]
            request = json.loads(body)
            self.assertEqual(request["model"], "hy4-flash")
            self.assertEqual(request["max_tokens"], 321)
            self.assertEqual(headers["Authorization"], "Bearer TEST_PROVIDER_KEY")
            self.assertNotIn(b"PRIVATE-", body)
            self.assertNotIn(b"PRIVATE-", result.stdout + result.stderr)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)

    def test_daily_attempt_cap_includes_failures_and_retries(self):
        bad = self.script("import sys; sys.exit(3)")
        self.assertEqual(maintenance.dispatch_reviews(self.root, bad, timeout=5, daily_limit=2)["results"][0]["status"], "failed")
        self.assertEqual(maintenance.dispatch_reviews(self.root, bad, timeout=5, daily_limit=2, retry_failed=True)["results"][0]["status"], "failed")
        report = maintenance.dispatch_reviews(self.root, bad, timeout=5, daily_limit=2, retry_failed=True)
        self.assertEqual(report["status"], "daily_limit_reached")
        self.assertEqual(report["processed"], 0)
        self.assertEqual(maintenance.list_reviews(self.root)["attempt_count"], 2)
        for invalid in (0, 51):
            with self.assertRaises(ValueError): maintenance.dispatch_reviews(self.root, bad, daily_limit=invalid)

    def test_cancel_event_terminates_child_and_is_not_retried(self):
        runner = self.script('''import os,sys,time
open(sys.argv[1],"w").write(str(os.getpid()))
time.sleep(60)
''')
        stop = threading.Event()
        result = []
        thread = threading.Thread(target=lambda: result.append(maintenance.dispatch_reviews(self.root, runner, timeout=10, cancel_event=stop)))
        thread.start()
        deadline = time.monotonic() + 5
        while not self.marker.exists() and time.monotonic() < deadline: time.sleep(0.01)
        self.assertTrue(self.marker.exists())
        pid = int(self.marker.read_text())
        stop.set()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result[0]["results"][0]["status"], "uncertain")
        self.assertEqual(result[0]["results"][0]["error"], "runner_cancelled")
        self.assertEqual(maintenance.dispatch_reviews(self.root, runner, timeout=1)["processed"], 0)
        if os.name != "nt":
            with self.assertRaises(ProcessLookupError): os.kill(pid, 0)

    @unittest.skipIf(os.name == "nt", "POSIX process group behavior")
    def test_keyboard_interrupt_reaps_the_reviewer(self):
        runner = self.script('''import os,sys,time
open(sys.argv[1],"w").write(str(os.getpid()))
time.sleep(60)
''')
        code = "from harness_runtime.maintenance import dispatch_reviews; dispatch_reviews(" + repr(str(self.root)) + ", " + repr(runner) + ", timeout=60)"
        proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={"PATH": os.defpath})
        try:
            deadline = time.monotonic() + 5
            while not self.marker.exists() and time.monotonic() < deadline: time.sleep(0.01)
            self.assertTrue(self.marker.exists())
            pid = int(self.marker.read_text())
            proc.send_signal(signal.SIGINT)
            proc.communicate(timeout=5)
            with self.assertRaises(ProcessLookupError): os.kill(pid, 0)
            self.assertEqual(next(iter(maintenance.list_reviews(self.root)["jobs"].values()))["status"], "running")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()

    def test_shell_and_argument_string_are_not_accepted(self):
        with self.assertRaises(ValueError):
            maintenance.dispatch_reviews(self.root, "sh -c whoami")
        with self.assertRaises(ValueError):
            maintenance.dispatch_reviews(self.root, ["/bin/sh", "-c", "whoami"])
        with self.assertRaises(ValueError):
            maintenance.dispatch_reviews(self.root, ["powershell.exe", "-Command", "anything"])


if __name__ == "__main__":
    unittest.main()
