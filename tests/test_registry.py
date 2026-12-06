import concurrent.futures
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing

from harness_runtime.registry import Registry, RegistryError, MAX_FILE_BYTES


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "registry" / "registry.sqlite"
        self.registry = Registry(self.db)
        self.source = self.root / "capability"
        self.source.mkdir()
        (self.source / "SKILL.md").write_text("original content\n", encoding="utf-8")
        (self.source / ".config").mkdir()
        (self.source / ".config" / "options.json").write_bytes(b"{\"ok\":true}")

    def tearDown(self):
        self.temp.cleanup()

    def draft(self, version="1.0", name="example"):
        return self.registry.create_draft("skill", name, version, self.source, "local reviewed source", "author")

    def promote(self, draft):
        self.registry.review(draft["draft_id"], "reviewer", "Reviewed contents and provenance")
        return self.registry.publish(draft["draft_id"])

    def test_reviewed_snapshot_export_and_reopen(self):
        draft = self.draft()
        (self.source / "SKILL.md").write_text("changed after submission")
        review_dir = self.root / "review"
        self.registry.export_draft(draft["draft_id"], review_dir)
        self.assertEqual((review_dir / "SKILL.md").read_text(), "original content\n")
        self.assertEqual((review_dir / ".config" / "options.json").read_bytes(), b'{"ok":true}')
        with self.assertRaises(RegistryError):
            self.registry.publish(draft["draft_id"])
        published = self.promote(draft)
        reopened = Registry(self.db)
        self.assertEqual(reopened.get("skill", "example")["revision"], published["revision"])
        self.assertEqual(reopened.get_draft(draft["draft_id"])["state"], "published")
        self.assertEqual(reopened.get("skill", "example")["reviewer"], "reviewer")
        dest = self.root / "published"
        reopened.export("skill", "example", dest)
        self.assertEqual((dest / "SKILL.md").read_text(), "original content\n")
        with self.assertRaises(RegistryError):
            reopened.export("skill", "example", dest)
        self.assertEqual((dest / "SKILL.md").read_text(), "original content\n")

    def test_collision_immutability_and_rollback(self):
        first = self.promote(self.draft())
        (self.source / "SKILL.md").write_text("new version")
        second = self.promote(self.draft("2.0"))
        duplicate = self.draft("1.0")
        self.registry.review(duplicate["draft_id"], "reviewer", "Reviewed")
        with self.assertRaisesRegex(RegistryError, "already published"):
            self.registry.publish(duplicate["draft_id"])
        self.assertEqual(self.registry.get("skill", "example")["revision"], second["revision"])
        self.registry.rollback("skill", "example", "1.0")
        self.assertEqual(self.registry.get("skill", "example")["revision"], first["revision"])
        self.assertEqual([event["event"] for event in self.registry.history("skill", "example")],
                         ["publish", "publish", "rollback"])
        self.assertEqual(self.registry.get("skill", "example", "2.0")["revision"], second["revision"])
        revisions = self.registry.list_revisions("skill", "example")
        self.assertEqual(len(revisions), 2)
        self.assertEqual(sum(item["active"] for item in revisions), 1)
        with closing(sqlite3.connect(self.db)) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE revisions SET document='{}'")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM revisions")

    def test_simultaneous_publishing_same_version_has_one_winner(self):
        one = self.draft()
        (self.source / "SKILL.md").write_text("different draft")
        two = self.draft()
        for item in (one, two):
            self.registry.review(item["draft_id"], "reviewer", "Reviewed")

        def publish(item):
            try:
                return Registry(self.db).publish(item["draft_id"])["revision"]
            except RegistryError:
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(publish, (one, two)))
        self.assertEqual(sum(value is not None for value in results), 1)
        self.assertEqual(len(self.registry.list_revisions()), 1)
        self.assertIn(self.registry.get("skill", "example")["revision"], results)

    def test_rejects_unsafe_inputs_symlinks_and_excessive_files(self):
        for args in (("tool", "../escape", "1"), ("unknown", "good", "1"),
                     ("app", "good", "../../oops"), ("skill", "good", None)):
            with self.subTest(args=args), self.assertRaises(RegistryError):
                self.registry.create_draft(*args, self.source, "source", "author")
        if hasattr(os, "symlink"):
            link = self.source / "link"
            try:
                link.symlink_to(self.root, target_is_directory=True)
            except (OSError, NotImplementedError):
                pass
            else:
                with self.assertRaises(RegistryError):
                    self.draft()
                link.unlink()
        (self.source / "too-large").write_bytes(b"x" * (MAX_FILE_BYTES + 1))
        with self.assertRaises(RegistryError):
            self.draft()

    def test_rejects_nonportable_and_special_entries(self):
        (self.source / "NUL.txt").write_text("reserved on Windows")
        with self.assertRaises(RegistryError):
            self.draft()
        (self.source / "NUL.txt").unlink()
        (self.source / "skill.md").write_text("case collision")
        if (self.source / "SKILL.md").read_text() != "case collision":
            with self.assertRaises(RegistryError):
                self.draft()
        (self.source / "skill.md").unlink()
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.source / "pipe")
            with self.assertRaises(RegistryError):
                self.draft()

    def test_rejects_corrupted_snapshot_before_export(self):
        draft = self.draft()
        with closing(sqlite3.connect(self.db)) as db:
            with db:
                db.execute("UPDATE drafts SET document='{}' WHERE id=?", (draft["draft_id"],))
        with self.assertRaisesRegex(RegistryError, "integrity"):
            self.registry.export_draft(draft["draft_id"], self.root / "unsafe")
        self.assertFalse((self.root / "unsafe").exists())


if __name__ == "__main__":
    unittest.main()
