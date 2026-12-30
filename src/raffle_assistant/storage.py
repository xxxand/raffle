"""SQLite 本地持久化。"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(
            """
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS lists (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                locked INTEGER NOT NULL DEFAULT 0,
                password_hash TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS people (
                id INTEGER PRIMARY KEY,
                list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                imported_value TEXT NOT NULL,
                group_name TEXT,
                draw_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS draws (
                id INTEGER PRIMARY KEY,
                list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                mode TEXT NOT NULL,
                settings_json TEXT NOT NULL,
                candidates_json TEXT NOT NULL,
                winners_json TEXT NOT NULL
            );
            """
        )
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def list_names(self) -> list[str]:
        return [row["name"] for row in self.connection.execute("SELECT name FROM lists ORDER BY id")]

    def ensure_list(self, name: str = "默认名单") -> int:
        self.connection.execute(
            "INSERT OR IGNORE INTO lists(name, created_at) VALUES (?, ?)",
            (name, datetime.now().isoformat(timespec="seconds")),
        )
        self.connection.commit()
        return self.connection.execute("SELECT id FROM lists WHERE name = ?", (name,)).fetchone()["id"]

    def list_id(self, name: str) -> int:
        row = self.connection.execute("SELECT id FROM lists WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise ValueError("名单不存在。")
        return int(row["id"])

    def people(self, list_name: str) -> list[sqlite3.Row]:
        return list(self.connection.execute(
            "SELECT id, name, imported_value, group_name, draw_count FROM people "
            "WHERE list_id = ? ORDER BY id", (self.list_id(list_name),)
        ))

    def add_people(self, list_name: str, names: list[str], *, group_name: str | None = None) -> int:
        list_id = self.ensure_list(list_name)
        locked = self.connection.execute("SELECT locked FROM lists WHERE id = ?", (list_id,)).fetchone()["locked"]
        if locked:
            raise PermissionError("名单已锁定，请先解锁。")
        self.connection.executemany(
            "INSERT INTO people(list_id, name, imported_value, group_name) VALUES (?, ?, ?, ?)",
            [(list_id, name.strip(), name.strip(), group_name) for name in names if name.strip()],
        )
        self.connection.commit()
        return list_id

    def replace_people(self, list_name: str, names: list[str]) -> int:
        list_id = self.ensure_list(list_name)
        if self.connection.execute("SELECT locked FROM lists WHERE id = ?", (list_id,)).fetchone()["locked"]:
            raise PermissionError("名单已锁定，请先解锁。")
        self.connection.execute("DELETE FROM people WHERE list_id = ?", (list_id,))
        self.connection.executemany(
            "INSERT INTO people(list_id, name, imported_value) VALUES (?, ?, ?)",
            [(list_id, name.strip(), name.strip()) for name in names if name.strip()],
        )
        self.connection.commit()
        return list_id

    def set_locked(self, list_name: str, locked: bool, password_hash: str | None = None) -> None:
        self.connection.execute(
            "UPDATE lists SET locked = ?, password_hash = ? WHERE id = ?",
            (int(locked), password_hash, self.list_id(list_name)),
        )
        self.connection.commit()

    def password_hash(self, list_name: str) -> str | None:
        row = self.connection.execute("SELECT password_hash FROM lists WHERE id = ?", (self.list_id(list_name),)).fetchone()
        return row["password_hash"]

    def record_draw(
        self,
        list_name: str,
        *,
        mode: str,
        settings: dict[str, object],
        candidates: list[str],
        winners: list[str],
    ) -> None:
        list_id = self.list_id(list_name)
        self.connection.execute(
            "INSERT INTO draws(list_id, created_at, mode, settings_json, candidates_json, winners_json) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                list_id,
                datetime.now().isoformat(timespec="seconds"),
                mode,
                json.dumps(settings, ensure_ascii=False),
                json.dumps(candidates, ensure_ascii=False),
                json.dumps(winners, ensure_ascii=False),
            ),
        )
        for winner in winners:
            row = self.connection.execute(
                "SELECT id FROM people WHERE list_id = ? AND name = ? ORDER BY id LIMIT 1",
                (list_id, winner),
            ).fetchone()
            if row:
                self.connection.execute("UPDATE people SET draw_count = draw_count + 1 WHERE id = ?", (row["id"],))
        self.connection.commit()

    def history(self, list_name: str | None = None) -> list[sqlite3.Row]:
        if list_name:
            query = "SELECT * FROM draws WHERE list_id = ? ORDER BY id DESC"
            return list(self.connection.execute(query, (self.list_id(list_name),)))
        return list(self.connection.execute("SELECT * FROM draws ORDER BY id DESC"))
