"""Per-account scan history. A version spans [first_scan, next_scan)."""

import json
import sqlite3
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from core import Account, Dialog


@dataclass(frozen=True)
class Snapshot:
    id: int
    account: Account
    timestamp: int
    total: int


_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE snapshots (
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    username TEXT NOT NULL,
    timestamp INTEGER NOT NULL,
    total INTEGER NOT NULL CHECK(total >= 0)
);
CREATE INDEX snapshots_by_account ON snapshots(account_id, id DESC);
CREATE TABLE versions (
    account_id INTEGER NOT NULL,
    dialog_id INTEGER NOT NULL,
    first_scan INTEGER NOT NULL REFERENCES snapshots(id),
    next_scan INTEGER REFERENCES snapshots(id) CHECK(next_scan > first_scan),
    payload TEXT NOT NULL CHECK(json_valid(payload)),
    PRIMARY KEY (account_id, dialog_id, first_scan)
);
CREATE UNIQUE INDEX active_dialogs ON versions(account_id, dialog_id) WHERE next_scan IS NULL;
CREATE TABLE tags (
    account_id INTEGER NOT NULL,
    dialog_id INTEGER NOT NULL,
    tag TEXT NOT NULL CHECK(length(tag) > 0),
    PRIMARY KEY (account_id, dialog_id)
);
PRAGMA user_version = 1;
COMMIT;
"""


class Store:
    def __init__(self, path: Path | str):
        self._db = sqlite3.connect(path)
        try:
            self._db.execute("PRAGMA foreign_keys = ON")
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version > 1:
                raise ValueError("历史数据库由更高版本创建，请升级应用后再打开。")
            self._db.execute("PRAGMA journal_mode = WAL")
            if version == 0:
                self._db.executescript(_SCHEMA)
        except Exception:
            self._db.close()
            raise

    def close(self) -> None:
        self._db.close()

    def save(self, account: Account, rows: list[Dialog], *, timestamp: int | None = None) -> Snapshot:
        stamp = int(time.time()) if timestamp is None else timestamp
        incoming = {d.id: json.dumps(asdict(d), ensure_ascii=False, separators=(",", ":")) for d in rows}
        if len(incoming) != len(rows):
            raise ValueError("扫描结果包含重复会话，未保存。")

        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            current = dict(self._db.execute(
                "SELECT dialog_id, payload FROM versions WHERE account_id = ? AND next_scan IS NULL",
                (account.id,),
            ))
            if current and not incoming:
                raise ValueError("本次扫描为空，已保留上次扫描结果。")
            header = self._db.execute(
                "INSERT INTO snapshots(account_id, name, username, timestamp, total) VALUES (?, ?, ?, ?, ?)",
                (account.id, account.name, account.username, stamp, len(rows)),
            )
            scan = header.lastrowid
            self._db.executemany(
                """UPDATE versions SET next_scan = ?
                   WHERE account_id = ? AND dialog_id = ? AND next_scan IS NULL""",
                ((scan, account.id, key) for key, old in current.items() if incoming.get(key) != old),
            )
            self._db.executemany(
                "INSERT INTO versions(account_id, dialog_id, first_scan, payload) VALUES (?, ?, ?, ?)",
                ((account.id, key, scan, data) for key, data in incoming.items() if current.get(key) != data),
            )
        return Snapshot(scan, account, stamp, len(rows))

    def snapshots(self, account_id: int | None = None) -> list[Snapshot]:
        query = "SELECT id, account_id, name, username, timestamp, total FROM snapshots"
        if account_id is None:
            result = self._db.execute(query + " ORDER BY id DESC")
        else:
            result = self._db.execute(query + " WHERE account_id = ? ORDER BY id DESC", (account_id,))
        return [Snapshot(sid, Account(aid, name, username), stamp, total)
                for sid, aid, name, username, stamp, total in result]

    def load(self, snapshot_id: int) -> list[Dialog]:
        header = self._db.execute(
            "SELECT account_id, total FROM snapshots WHERE id = ?", (snapshot_id,),
        ).fetchone()
        if header is None:
            raise ValueError("所选历史记录不存在。")
        account_id, total = header
        result = self._db.execute(
            """SELECT payload FROM versions WHERE account_id = ? AND first_scan <= ?
               AND (next_scan IS NULL OR next_scan > ?)""",
            (account_id, snapshot_id, snapshot_id),
        )
        rows = [Dialog(**json.loads(payload)) for (payload,) in result]
        if len(rows) != total:
            raise ValueError("历史记录不完整，无法读取。")
        rows.sort(key=lambda d: (d.last_ts is None, -(d.last_ts or 0), d.id))
        return rows

    def tags(self, account_id: int) -> dict[int, str]:
        return dict(self._db.execute(
            "SELECT dialog_id, tag FROM tags WHERE account_id = ?", (account_id,),
        ))

    def set_tags(self, account_id: int, ids: list[int], tag: str) -> None:
        tag = tag.strip()
        with self._db:
            if tag:
                self._db.executemany(
                    """INSERT INTO tags(account_id, dialog_id, tag) VALUES (?, ?, ?)
                       ON CONFLICT(account_id, dialog_id) DO UPDATE SET tag = excluded.tag""",
                    ((account_id, key, tag) for key in ids),
                )
            else:
                self._db.executemany(
                    "DELETE FROM tags WHERE account_id = ? AND dialog_id = ?",
                    ((account_id, key) for key in ids),
                )
