import json
import gzip
from unittest.mock import patch
import multiprocessing
from pathlib import Path
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from harness_runtime import research

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
SOURCE = {"id": "sample", "name": "Sample SDK", "repository": "example/project", "url": "https://api.github.com/repos/example/project/releases/latest"}


def release(version="v1", body="Useful release notes"):
    return json.dumps({"tag_name": version, "name": "Release " + version, "published_at": "2026-12-01T00:00:00Z", "html_url": "https://github.com/example/project/releases/tag/" + version, "body": body, "draft": False, "prerelease": False}).encode()


def process_cycle(directory, started, call_count):
    def fetch(_url, _timeout, _limit):
        with call_count.get_lock():
            call_count.value += 1
        started.set()
        time.sleep(0.3)
        return release(), {}
    research.run_cycle(directory, now=NOW, sources=[SOURCE], fetcher=fetch)


class ResearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.calls = []

    def fetch(self, raw):
        def f(url, timeout, limit):
            self.calls.append((url, timeout, limit))
            return raw, {}
        return f

    def state(self):
        return json.loads((self.directory / "research-state.json").read_text())

    def cycle(self, when=NOW, fetch=None, force=False):
        return research.run_cycle(self.directory, now=when, sources=[SOURCE], fetcher=fetch or self.fetch(release()), force=force)

    def test_baseline_due_after_72_hours_and_change_is_preserved(self):
        baseline = self.cycle()
        self.assertEqual(baseline["results"][0]["status"], "baseline")
        self.assertEqual(baseline["pending_changes"][0]["release"]["version"], "v1")
        self.assertEqual(len(baseline["pending_changes"][0]["release"]["sha256"]), 64)
        result = self.cycle(NOW + timedelta(hours=71, minutes=59))
        self.assertEqual(result["results"][0]["status"], "not_due")
        self.assertEqual(len(self.calls), 1)
        result = self.cycle(NOW + timedelta(hours=72), self.fetch(release("v2", "Changed interfaces")))
        self.assertEqual(result["results"][0]["status"], "changed")
        change = result["pending_changes"][-1]
        self.assertEqual(change["previous"]["version"], "v1")
        self.assertEqual(change["release"]["version"], "v2")
        self.assertIn("github.com/example/project/releases/tag/v2", change["release"]["url"])
        self.assertIn("Review", change["action"])
        result = self.cycle(NOW + timedelta(hours=144), self.fetch(release("v2", "Changed interfaces")))
        self.assertEqual(result["results"][0]["status"], "unchanged")
        self.assertEqual(len(result["pending_changes"]), 2)

    def test_failure_does_not_claim_success_and_retries_with_backoff(self):
        self.cycle()
        def failure(*args):
            raise TimeoutError("secret or server text must not be persisted")
        first = self.cycle(NOW + timedelta(hours=72), failure)
        record = self.state()["sources"]["sample"]
        self.assertEqual(first["results"][0]["status"], "error")
        self.assertEqual(record["last_success_at"], "2026-12-05T12:00:00Z")
        self.assertEqual(record["next_attempt_at"], "2026-12-08T13:00:00Z")
        self.assertNotIn("secret", record["last_error"])
        second = self.cycle(NOW + timedelta(hours=73), failure)
        self.assertEqual(second["results"][0]["next_attempt_at"], "2026-12-08T15:00:00Z")
        recovered = self.cycle(NOW + timedelta(hours=75), self.fetch(release("v2")))
        self.assertEqual(recovered["results"][0]["status"], "changed")
        self.assertEqual(self.state()["sources"]["sample"]["failure_count"], 0)
        self.assertEqual(self.state()["sources"]["sample"]["next_attempt_at"], "2026-12-11T15:00:00Z")

    def test_rejects_invalid_or_oversized_upstream_payload(self):
        for raw in [b"not json", b"{}", b"{" + b" " * research.MAX_RESPONSE_BYTES + b"}", release().replace(b"https://github.com/example/project/", b"https://evil.example/project/")]:
            with self.subTest(prefix=raw[:20]):
                report = self.cycle(fetch=self.fetch(raw), force=True)
                self.assertEqual(report["results"][0]["status"], "error")
                self.assertNotIn("last_success_at", self.state()["sources"]["sample"])

    def test_semantic_hash_ignores_unrelated_fields(self):
        raw = json.loads(release())
        one = research._release(SOURCE, json.dumps(raw).encode())
        raw["unrelated_reaction_count"] = 12345
        self.assertEqual(one["sha256"], research._release(SOURCE, json.dumps(raw).encode())["sha256"])
        raw["body"] = "changed notes"
        self.assertNotEqual(one["sha256"], research._release(SOURCE, json.dumps(raw).encode())["sha256"])
        raw["body"] = "x" * 12000 + "old"
        long_one = research._release(SOURCE, json.dumps(raw).encode())
        raw["body"] = "x" * 12000 + "new"
        long_two = research._release(SOURCE, json.dumps(raw).encode())
        self.assertTrue(long_one["notes_truncated"])
        self.assertEqual(long_one["notes"], long_two["notes"])
        self.assertNotEqual(long_one["sha256"], long_two["sha256"])

    def test_acknowledgement_updates_state_and_report(self):
        report = self.cycle()
        digest = report["pending_changes"][0]["release"]["sha256"]
        self.assertEqual(research.acknowledge(self.directory, source_id="wrong", sha256=digest), 0)
        self.assertEqual(research.acknowledge(self.directory, source_id="sample", sha256=digest), 1)
        self.assertEqual(self.state()["pending_changes"], [])
        self.assertEqual(json.loads((self.directory / "research-report.json").read_text())["pending_changes"], [])

    def test_rejects_arbitrary_endpoints_and_secrets_in_url(self):
        for bad in ["http://127.0.0.1/", "https://api.github.com/repos/example/project/releases/latest?key=secret", "https://evil.example/"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                research.run_cycle(self.directory, sources=[dict(SOURCE, url=bad)], fetcher=self.fetch(release()))
        self.assertEqual(self.calls, [])

    def test_multiprocess_lock_deduplicates_due_fetch(self):
        ctx = multiprocessing.get_context("spawn")
        event = ctx.Event()
        count = ctx.Value("i", 0)
        first = ctx.Process(target=process_cycle, args=(str(self.directory), event, count))
        first.start()
        self.assertTrue(event.wait(5))
        second = ctx.Process(target=process_cycle, args=(str(self.directory), event, count))
        second.start()
        first.join(10)
        second.join(10)
        self.assertEqual(first.exitcode, 0)
        self.assertEqual(second.exitcode, 0)
        self.assertEqual(count.value, 1)
        self.assertEqual(len(self.state()["pending_changes"]), 1)

    def test_worker_stops_when_event_is_set(self):
        stop = threading.Event()
        reports = []
        original = research.run_cycle
        try:
            research.run_cycle = lambda *args, **kwargs: {"results": [], "pending_changes": []}
            def report(value):
                reports.append(value)
                stop.set()
            research.run_worker(self.directory, stop_event=stop, on_report=report, max_sleep=1)
        finally:
            research.run_cycle = original
        self.assertEqual(len(reports), 1)

    def test_malformed_state_is_not_silently_replaced(self):
        self.directory.joinpath("research-state.json").write_text('{"broken": true}')
        with self.assertRaises(ValueError):
            self.cycle()
        self.assertEqual(json.loads(self.directory.joinpath("research-state.json").read_text()), {"broken": True})


class FeedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.openai = next(s for s in research.DEFAULT_SOURCES if s["id"] == "openai-news")
        self.youtube = next(s for s in research.DEFAULT_SOURCES if s["id"] == "ai-daily-brief")

    @staticmethod
    def rss(*items):
        body = "".join(f"<item><title>{title}</title><link>https://openai.com/index/{slug}</link><pubDate>Fri, 04 Dec 2026 16:00:00 GMT</pubDate></item>" for title, slug in items)
        return ("<rss><channel>" + body + "</channel></rss>").encode()

    @staticmethod
    def atom(channel="UCKelCK4ZaO6HeEI1KQjqzWA", url="https://www.youtube.com/watch?v=abc"):
        return (f"""<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015"><entry><yt:channelId>{channel}</yt:channelId><title>Business agents</title><link href="{url}"/><published>2026-12-05T00:34:50+00:00</published></entry></feed>""").encode()

    def run_feed(self, source, data, now=NOW):
        return research.run_cycle(self.path, sources=[source], now=now, fetcher=lambda *_: (data, {}))

    def test_rss_changes_have_provenance_and_specific_added_and_updated_items(self):
        first = self.run_feed(self.openai, self.rss(("Old title", "old")))
        self.assertEqual(first["results"][0]["status"], "baseline")
        report = self.run_feed(self.openai, self.rss(("New article", "new"), ("Revised title", "old")), NOW + timedelta(hours=72))
        finding = report["pending_changes"][-1]
        self.assertEqual(report["results"][0]["status"], "changed")
        self.assertEqual(finding["source_url"], self.openai["url"])
        self.assertEqual(finding["feed_changes"]["added"][0]["url"], "https://openai.com/index/new")
        self.assertEqual(finding["feed_changes"]["updated"][0]["title"], "Revised title")
        self.assertEqual(finding["source_type"], "primary")

    def test_youtube_channel_is_classified_secondary_and_validated(self):
        valid = self.run_feed(self.youtube, self.atom())
        self.assertEqual(valid["results"][0]["status"], "baseline")
        self.assertEqual(valid["pending_changes"][0]["source_type"], "secondary")
        invalid = self.run_feed(self.youtube, self.atom(channel="UCsomeotherchannel"), NOW + timedelta(hours=72))
        self.assertEqual(invalid["results"][0]["status"], "error")
        self.assertEqual(json.loads((self.path / "research-state.json").read_text())["sources"]["ai-daily-brief"]["last_success_at"], "2026-12-05T12:00:00Z")

    def test_rejects_untrusted_feed_endpoints_items_and_xml_entities(self):
        fake_source = dict(self.openai, url="https://localhost/private")
        with self.assertRaises(ValueError):
            self.run_feed(fake_source, self.rss(("Item", "item")))
        evil_link = self.rss(("Item", "item")).replace(b"openai.com", b"evil.example")
        dtd = b'<!DOCTYPE rss [<!ENTITY x "attack">]><rss><channel><item><title>&x;</title></item></channel></rss>'
        utf16_dtd = dtd.decode().encode("utf-16")
        for payload in (evil_link, dtd, utf16_dtd, b"x" * (research.MAX_FEED_BYTES + 1)):
            with self.subTest(length=len(payload)):
                report = research.run_cycle(self.path, sources=[self.openai], now=NOW, force=True, fetcher=lambda *_, data=payload: (data, {}))
                self.assertEqual(report["results"][0]["status"], "error")
                self.assertEqual(report["pending_changes"], [])

    def test_feed_window_is_bounded(self):
        body = self.rss(*[(f"Item {i}", f"item-{i}") for i in range(70)])
        finding = self.run_feed(self.openai, body)["pending_changes"][0]
        self.assertEqual(len(finding["release"]["items"]), research.MAX_FEED_ITEMS)
        self.assertEqual(finding["feed_changes"]["window_limit"], research.MAX_FEED_ITEMS)

    def test_gzip_response_and_decompression_limit(self):
        class Response:
            headers = {"Content-Encoding": "gzip", "Content-Type": "application/xml"}
            def __init__(self, raw): self.raw = raw
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, limit): return self.raw[:limit]
        class Opener:
            def __init__(self, raw): self.raw = raw
            def open(self, *args, **kwargs): return Response(self.raw)
        with patch.object(research, "build_opener", return_value=Opener(gzip.compress(b"hello"))):
            self.assertEqual(research.fetch_release(self.openai["url"], 1, 100)[0], b"hello")
        with patch.object(research, "build_opener", return_value=Opener(gzip.compress(b"x" * 10000))):
            with self.assertRaises(ValueError):
                research.fetch_release(self.openai["url"], 1, 100)


if __name__ == "__main__":
    unittest.main()
