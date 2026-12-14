"""Hermetic wire-level checks; no Hindsight deployment or provider is contacted."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness_runtime.hindsight import HindsightClient, HindsightError


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.received.append((self.path, dict(self.headers), json.loads(body)))
        status, headers, response, delay = self.server.reply
        if delay:
            time.sleep(delay)
        try:
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(response)
        except (BrokenPipeError, ConnectionResetError):
            pass


class HindsightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.endpoint = f"http://127.0.0.1:{cls.server.server_port}/service"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.server.received = []
        self.reply({"ok": True})
        self.client = HindsightClient(self.endpoint, "private-employee-1", timeout=2)

    def reply(self, response, status=200, headers=None, delay=0):
        if not isinstance(response, bytes):
            response = json.dumps(response).encode()
        self.server.reply = (status, headers or {"Content-Type": "application/json"}, response, delay)

    def test_retain_sends_explicit_content_scope_metadata_and_token(self):
        returned = {"items_count": 1, "operation_id": "operation-1", "unknown_field": [1, 2]}
        self.reply(returned)
        self.assertEqual(self.client.retain("A fictional decision", context="project note", metadata={"source": "task-1"}, api_key="test-token"), returned)
        path, headers, payload = self.server.received[0]
        self.assertEqual(path, "/service/v1/default/banks/private-employee-1/memories")
        self.assertEqual(headers["Authorization"], "Bearer test-token")
        # async: extraction takes 15-30 s and the server drops a write whose caller gives up first
        self.assertEqual(payload, {"items": [{"content": "A fictional decision", "context": "project note", "metadata": {"source": "task-1"}}], "async": True})
        self.assertNotIn("test-token", vars(self.client).values())

    def test_recall_and_reflect_preserve_response_and_limit_requested_work(self):
        recall_response = {"results": [{"text": "An attributed memory", "id": "one"}], "chunks": {"one": {"text": "original"}}}
        self.reply(recall_response)
        self.assertEqual(self.client.recall("What happened?", budget="mid", max_tokens=800), recall_response)
        path, headers, payload = self.server.received[0]
        self.assertEqual(path, "/service/v1/default/banks/private-employee-1/memories/recall")
        self.assertNotIn("Authorization", headers)
        self.assertEqual(payload, {"query": "What happened?", "budget": "mid", "max_tokens": 800})
        reflected = {"text": "A fallible synthesis", "based_on": ["one"]}
        self.reply(reflected)
        self.assertEqual(self.client.reflect("Why?"), reflected)
        self.assertEqual(self.server.received[1][0], "/service/v1/default/banks/private-employee-1/reflect")
        self.assertEqual(self.server.received[1][2]["budget"], "low")

    def test_endpoint_rejects_unsafe_url_and_invalid_bank(self):
        for endpoint in ["http://example.com", "http://localhost.example.com", "https://u:p@example.com", "https://example.com/?token=x", "https://example.com/#part", "file:///tmp/x", "https://example.com/a/../b", "https://example.com/%2e%2e", "https://example.com:bad"]:
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                HindsightClient(endpoint, "bank")
        for bank in ["", "../other", "foo/bar", "has space", "a" * 193, "á"]:
            with self.subTest(bank=bank), self.assertRaises(ValueError):
                HindsightClient(self.endpoint, bank)
        HindsightClient("https://service.example/path", "bank")
        HindsightClient("http://[::1]:8888", "bank")

    def test_refuses_redirect_without_forwarding_credentials(self):
        self.reply(b"secret content", status=302, headers={"Location": "/capture"})
        with self.assertRaises(HindsightError) as caught:
            self.client.recall("query", api_key="test-token")
        self.assertEqual(caught.exception.status_code, 302)
        self.assertEqual(len(self.server.received), 1)
        self.assertNotIn("test-token", str(caught.exception))

    def test_server_errors_exclude_response_body_and_do_not_retry(self):
        self.reply(b"private details and token", status=403)
        with self.assertRaises(HindsightError) as caught:
            self.client.retain("private request", api_key="secret-token")
        self.assertEqual(caught.exception.status_code, 403)
        self.assertNotIn("private", str(caught.exception))
        self.assertNotIn("secret-token", str(caught.exception))
        self.assertEqual(len(self.server.received), 1)

    def test_malformed_non_object_and_oversized_response_fail_closed(self):
        for response in [b"not json", b"[]", b'"x"', b"x" * (2_097_152 + 1)]:
            self.reply(response)
            with self.subTest(prefix=response[:8]), self.assertRaises(HindsightError):
                self.client.recall("query")

    def test_invalid_arguments_never_send_a_request(self):
        bad_calls = [lambda: self.client.retain(" "), lambda: self.client.recall(""),
                     lambda: self.client.reflect("x", budget="extreme"),
                     lambda: self.client.recall("x", max_tokens=True),
                     lambda: self.client.recall("x", max_tokens=8193),
                     lambda: self.client.retain("x", api_key="a\nb"),
                     lambda: self.client.retain("x", metadata={"a": 1}),
                     lambda: self.client.retain("x" * 131_073)]
        for call in bad_calls:
            with self.subTest(call=call), self.assertRaises(ValueError):
                call()
        self.assertEqual(self.server.received, [])
        for timeout in [0, 121, float("nan"), True]:
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                HindsightClient(self.endpoint, "bank", timeout=timeout)

    def test_timeout_is_a_failure_not_an_empty_memory(self):
        self.reply({"results": []}, delay=0.25)
        client = HindsightClient(self.endpoint, "bank", timeout=0.05)
        with self.assertRaises(HindsightError) as caught:
            client.recall("question")
        self.assertIn("timed out", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
