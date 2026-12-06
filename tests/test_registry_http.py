import base64
import contextlib
import hashlib
import io
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from harness_runtime.registry_http import RegistryHTTPClient, RegistryHTTPError, RegistryHTTPServer


class HTTPRegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.tokens = {name: secrets.token_urlsafe(32) for name in ("reader", "author", "other", "reviewer")}
        self.credentials = {
            self.tokens["reader"]: {"identity": "reader", "role": "reader"},
            self.tokens["author"]: {"identity": "author", "role": "contributor"},
            self.tokens["other"]: {"identity": "other", "role": "contributor"},
            self.tokens["reviewer"]: {"identity": "reviewer", "role": "reviewer"},
        }
        self.server = RegistryHTTPServer(self.root / "registry.sqlite", self.credentials)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.clients = {name: RegistryHTTPClient(self.url, token) for name, token in self.tokens.items()}
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "SKILL.md").write_text("first", encoding="utf-8")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.tmp.cleanup()

    def test_authorization_distinct_review_and_version_rollback(self):
        reader, author, other, reviewer = (self.clients[x] for x in ("reader", "author", "other", "reviewer"))
        self.assertEqual(reader.list_revisions(), [])
        with self.assertRaises(RegistryHTTPError):
            reader.propose("skill", "example", "1", self.source, "provenance")
        draft = author.propose("skill", "example", "1", self.source, "provenance")
        self.assertEqual(draft["author"], "author")
        self.assertEqual(other.list_drafts(), [])
        self.assertEqual(len(reviewer.list_drafts()), 1)
        with self.assertRaises(RegistryHTTPError):
            reader.get_draft(draft["draft_id"])
        with self.assertRaises(RegistryHTTPError):
            other.get_draft(draft["draft_id"])
        with self.assertRaises(RegistryHTTPError):
            author.review(draft["draft_id"], "approved")
        with self.assertRaises(RegistryHTTPError):
            reviewer.publish(draft["draft_id"])
        reviewed = reviewer.review(draft["draft_id"], "inspected")
        self.assertEqual(reviewed["reviewer"], "reviewer")
        reviewer.publish(draft["draft_id"])
        self.assertEqual(reader.get("skill", "example")["version"], "1")
        exported = self.root / "exported"
        reader.export("skill", "example", exported)
        self.assertEqual((exported / "SKILL.md").read_text(), "first")
        (self.source / "SKILL.md").write_text("second")
        second = author.propose("skill", "example", "2", self.source, "provenance")
        reviewer.review(second["draft_id"], "inspected")
        reviewer.publish(second["draft_id"])
        reviewer.rollback("skill", "example", "1")
        self.assertEqual(reader.get("skill", "example")["version"], "1")
        self.assertEqual([event["event"] for event in reader.history("skill", "example")],
                         ["publish", "publish", "rollback"])
        reviewer_draft = reviewer.propose("app", "reviewer-app", "1", self.source, "provenance")
        with self.assertRaises(RegistryHTTPError):
            reviewer.review(reviewer_draft["draft_id"], "self-review")

    def test_unknown_token_spoofing_and_snapshot_inspection(self):
        invalid = RegistryHTTPClient(self.url, secrets.token_urlsafe(32))
        with self.assertRaises(RegistryHTTPError):
            invalid.list_revisions()
        author = self.clients["author"]
        with self.assertRaises(RegistryHTTPError):
            author._call("propose", {"kind": "skill", "name": "x", "version": "1", "files": [],
                                     "provenance": "source", "author": "reviewer"})
        draft = author.propose("skill", "x", "1", self.source, "source")
        (self.source / "SKILL.md").write_text("changed")
        out = self.root / "inspection"
        self.clients["reviewer"].export_draft(draft["draft_id"], out)
        self.assertEqual((out / "SKILL.md").read_text(), "first")
        with self.assertRaises(RegistryHTTPError):
            self.clients["reviewer"].export_draft(draft["draft_id"], out)

    def test_hostile_remote_paths_are_rejected(self):
        author = self.clients["author"]
        content = b"x"
        entry = {"path": "../escape", "content": base64.b64encode(content).decode("ascii"),
                 "sha256": hashlib.sha256(content).hexdigest(), "executable": False}
        with self.assertRaises(RegistryHTTPError):
            author._call("propose", {"kind": "skill", "name": "x", "version": "1", "files": [entry],
                                     "provenance": "source"})
        self.assertFalse((self.root / "escape").exists())
        entry["path"] = "Docs/a"
        entry2 = dict(entry, path="docs/b")
        with self.assertRaises(RegistryHTTPError):
            author._call("propose", {"kind": "skill", "name": "x", "version": "1", "files": [entry, entry2],
                                     "provenance": "source"})

    def test_client_never_follows_redirects(self):
        calls = []
        class RedirectHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                calls.append(self.path)
                self.send_response(307)
                self.send_header("Location", "/destination")
                self.send_header("Content-Length", "0")
                self.end_headers()
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = RegistryHTTPClient(f"http://127.0.0.1:{server.server_address[1]}", self.tokens["reader"])
            with self.assertRaises(RegistryHTTPError):
                client.list_revisions()
            self.assertEqual(calls, ["/v1/registry"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

    def test_configuration_transport_and_no_logging(self):
        with self.assertRaises(RegistryHTTPError):
            RegistryHTTPServer(self.root / "other-db", self.credentials, host="0.0.0.0")
        with self.assertRaises(RegistryHTTPError):
            RegistryHTTPClient("http://192.0.2.1:8080", self.tokens["reader"])
        with self.assertRaises(RegistryHTTPError):
            RegistryHTTPClient("https://name:password@example.org", self.tokens["reader"])
        with self.assertRaises(RegistryHTTPError):
            RegistryHTTPClient(self.url, "short")
        repeated = {secrets.token_urlsafe(32): {"identity": "one", "role": "reader"},
                    secrets.token_urlsafe(32): {"identity": "one", "role": "reviewer"}}
        with self.assertRaises(RegistryHTTPError):
            RegistryHTTPServer(self.root / "other-db", repeated)
        captured = io.StringIO()
        with contextlib.redirect_stderr(captured):
            self.clients["reader"].list_revisions()
            with self.assertRaises(RegistryHTTPError):
                self.clients["reader"].list_drafts()
        self.assertEqual(captured.getvalue(), "")

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL command is needed to generate a test certificate")
    def test_tls_trust_and_hostname_verification(self):
        cert, key = self.root / "cert.pem", self.root / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key),
                        "-out", str(cert), "-days", "1", "-subj", "/CN=127.0.0.1",
                        "-addext", "subjectAltName=IP:127.0.0.1"], check=True, capture_output=True)
        tls = RegistryHTTPServer(self.root / "tls.sqlite", self.credentials, tls_cert=cert, tls_key=key)
        thread = threading.Thread(target=tls.serve_forever, daemon=True)
        thread.start()
        stalled = socket.create_connection(("127.0.0.1", tls.server_address[1]), timeout=2)
        try:
            url = f"https://127.0.0.1:{tls.server_address[1]}"
            self.assertEqual(RegistryHTTPClient(url, self.tokens["reader"], tls_ca=cert,
                                                timeout=2).list_revisions(), [])
            with self.assertRaises(RegistryHTTPError):
                RegistryHTTPClient(url, self.tokens["reader"]).list_revisions()
            wrong_host = f"https://localhost:{tls.server_address[1]}"
            with self.assertRaises(RegistryHTTPError):
                RegistryHTTPClient(wrong_host, self.tokens["reader"], tls_ca=cert).list_revisions()
        finally:
            stalled.close()
            tls.shutdown()
            tls.server_close()
            thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
