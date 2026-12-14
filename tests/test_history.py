import sqlite3
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from history import Store
from core import Account, Dialog


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.account = Account(42, "一号", "first")
        self.other = Account(43, "二号")
        self.group = Dialog(-1000000000001, "工作组", "supergroup", last_ts=25,
                            members=10, muted=True, pinned=True)
        self.user = Dialog(1, "李明", "private")

    def test_versions_and_reappearance(self):
        original = [self.group, self.user]
        first = self.store.save(self.account, original, timestamp=0)
        same = self.store.save(self.account, original[::-1], timestamp=1)
        self.assertEqual(self.store._db.execute("SELECT count(*) FROM versions").fetchone()[0], 2)
        changed = replace(self.group, unread=5, archived=True, muted=False)
        second = self.store.save(replace(self.account, name="新名称"), [changed], timestamp=2)
        third = self.store.save(self.account, [self.user, changed], timestamp=2)
        self.assertEqual(self.store.load(first.id), original)
        self.assertEqual(self.store.load(same.id), original)
        self.assertEqual(self.store.load(second.id), [changed])
        self.assertEqual(self.store.load(third.id), [changed, self.user])
        self.assertEqual(self.store.snapshots(), [third, second, same, first])
        self.assertEqual(first.timestamp, 0)
        self.assertEqual(first.total, 2)
        self.assertEqual(self.store._db.execute("SELECT count(*) FROM versions").fetchone()[0], 4)

    def test_invalid_scan_cannot_replace_history(self):
        original = self.store.save(self.account, [self.user])
        for rows in ([], [self.user, replace(self.user, name="另一项")]):
            with self.assertRaises(ValueError):
                self.store.save(self.account, rows)
        self.assertEqual(self.store.snapshots(), [original])
        self.assertEqual(self.store.load(original.id), [self.user])
        with self.assertRaises(ValueError):
            self.store.load(99999)
        empty = self.store.save(self.other, [])
        self.assertEqual(self.store.load(empty.id), [])

    def test_tags_and_versions_are_per_account(self):
        unsafe_text = "x'); DROP TABLE versions; --"
        first = self.store.save(self.account, [self.group, self.user])
        stranger = replace(self.user, name=unsafe_text)
        second = self.store.save(self.other, [stranger])
        self.store.set_tags(self.account.id, [self.group.id, self.user.id], unsafe_text)
        self.store.set_tags(self.other.id, [self.user.id], "娱乐")
        self.store.set_tags(self.account.id, [self.group.id], "")
        self.assertEqual(self.store.tags(self.account.id), {self.user.id: unsafe_text})
        self.assertEqual(self.store.tags(self.other.id), {self.user.id: "娱乐"})
        self.assertEqual(self.store.snapshots(self.account.id), [first])
        self.assertEqual(self.store.snapshots(), [second, first])
        self.assertEqual(self.store.load(second.id), [stranger])
        self.assertEqual(self.store.load(first.id), [self.group, self.user])

    def test_write_failure_rolls_back_header_and_versions(self):
        first = self.store.save(self.account, [self.group])
        self.store._db.execute("""CREATE TRIGGER fail BEFORE INSERT ON versions
                                  BEGIN SELECT RAISE(ABORT, 'test'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.save(self.account, [self.user])
        self.assertEqual(self.store.snapshots(), [first])
        self.store._db.execute("DROP TRIGGER fail")
        following = self.store.save(self.account, [self.group])
        self.assertEqual(self.store.load(following.id), [self.group])
        self.assertEqual(self.store._db.execute("SELECT count(*) FROM versions").fetchone()[0], 1)

    def test_reopen_and_preserve_newer_database(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.sqlite"
            db = Store(path)
            try:
                snap = db.save(self.account, [self.user])
                db.set_tags(self.account.id, [self.user.id], "学习")
            finally:
                db.close()
            db = Store(path)
            try:
                self.assertEqual(db.load(snap.id), [self.user])
                self.assertEqual(db.tags(self.account.id), {self.user.id: "学习"})
                self.assertEqual(db._db.execute("PRAGMA user_version").fetchone()[0], 1)
                db._db.execute("PRAGMA user_version=99")
            finally:
                db.close()
            with self.assertRaises(ValueError):
                Store(path)

    def test_schema_failure_preserves_existing_tables(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "existing.sqlite"
            db = sqlite3.connect(path)
            try:
                db.execute("CREATE TABLE tags(original TEXT)")
                db.execute("INSERT INTO tags VALUES (?)", ("已有记录",))
                db.commit()
                with self.assertRaises(sqlite3.OperationalError):
                    Store(path)
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT original FROM tags").fetchone()[0], "已有记录")
                tables = db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                self.assertEqual(tables.fetchall(), [("tags",)])
            finally:
                db.close()

    def test_large_roundtrip(self):
        rows = [replace(self.user, id=i) for i in range(1, 3001)]
        self.store.save(self.account, rows)
        rows[-1] = replace(rows[-1], unread=2)
        second = self.store.save(self.account, rows)
        self.assertEqual(self.store.load(second.id), rows)
        self.assertEqual(self.store._db.execute("SELECT count(*) FROM versions").fetchone()[0], 3001)
