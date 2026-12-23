from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from collections.abc import Iterable

from .models import AppSettings, DrawRecord, Group, Member, Roster


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def default_data_dir() -> Path:
    override = os.environ.get("RAFFLE_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "RaffleHelper"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "RaffleHelper"
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "RaffleHelper"


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return True
    try:
        algo, salt_hex, digest_hex = stored.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        if len(salt) != 16:
            return False
        candidate = hash_password(password, salt).split("$", 2)[2]
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, digest_hex)


SCHEMA = """
CREATE TABLE IF NOT EXISTS rosters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    locked INTEGER NOT NULL DEFAULT 0,
    lock_hash TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    roster_id INTEGER NOT NULL REFERENCES rosters(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    roster_id INTEGER NOT NULL REFERENCES rosters(id) ON DELETE CASCADE,
    group_id INTEGER REFERENCES groups(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    raw TEXT NOT NULL DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS draws (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    roster_id INTEGER,
    roster_name TEXT NOT NULL,
    mode TEXT NOT NULL,
    rule TEXT NOT NULL,
    display TEXT NOT NULL,
    detail_json TEXT NOT NULL DEFAULT '{}',
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS draw_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draw_id INTEGER NOT NULL REFERENCES draws(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    group_name TEXT,
    draw_index INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_results_draw ON draw_results(draw_id);
CREATE INDEX IF NOT EXISTS idx_members_roster ON members(roster_id);
CREATE INDEX IF NOT EXISTS idx_draws_roster ON draws(roster_id);
"""


class LockedRosterError(PermissionError):
    pass


class Storage:
    def __init__(self, data_dir: str | Path | None = None):
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "raffle.db"
        self.config_path = self.data_dir / "config.json"
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---------- settings ----------
    def load_settings(self) -> AppSettings:
        if not self.config_path.exists():
            return AppSettings()
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            return AppSettings.from_dict(data)
        except (OSError, ValueError, TypeError):
            return AppSettings()

    def save_settings(self, settings: AppSettings) -> None:
        self.config_path.write_text(
            json.dumps(settings.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # ---------- rosters ----------
    def _roster_from_row(self, row: sqlite3.Row, with_members: bool = True) -> Roster:
        roster = Roster(
            id=row["id"],
            name=row["name"],
            locked=bool(row["locked"]),
            lock_hash=row["lock_hash"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            deleted_at=row["deleted_at"],
        )
        if with_members:
            roster.groups = [
                Group(r["id"], r["roster_id"], r["name"], r["position"])
                for r in self.conn.execute(
                    "SELECT * FROM groups WHERE roster_id=? ORDER BY position, id", (roster.id,)
                )
            ]
            group_names = {g.id: g.name for g in roster.groups}
            roster.members = [
                Member(
                    id=r["id"],
                    list_id=r["roster_id"],
                    name=r["name"],
                    raw=r["raw"],
                    group_id=r["group_id"],
                    group_name=group_names.get(r["group_id"]),
                    position=r["position"],
                )
                for r in self.conn.execute(
                    "SELECT * FROM members WHERE roster_id=? ORDER BY position, id", (roster.id,)
                )
            ]
        return roster

    def list_rosters(self, include_deleted: bool = False) -> list[Roster]:
        sql = "SELECT * FROM rosters"
        if not include_deleted:
            sql += " WHERE deleted_at IS NULL"
        sql += " ORDER BY id"
        return [self._roster_from_row(r) for r in self.conn.execute(sql)]

    def get_roster(self, roster_id: int) -> Roster | None:
        row = self.conn.execute("SELECT * FROM rosters WHERE id=?", (roster_id,)).fetchone()
        return self._roster_from_row(row) if row else None

    def _ensure_unlocked(self, roster_id: int) -> None:
        row = self.conn.execute(
            "SELECT locked FROM rosters WHERE id=?", (roster_id,)
        ).fetchone()
        if row and row["locked"]:
            raise LockedRosterError("名单已上锁，请先解锁")

    def create_roster(
        self, name: str, items: Iterable[tuple[str, str, str | None]] = ()
    ) -> int:
        with self.conn:
            return self._insert_roster(name, items)

    def _insert_roster(
        self, name: str, items: Iterable[tuple[str, str, str | None]]
    ) -> int:
        ts = now_iso()
        cur = self.conn.execute(
            "INSERT INTO rosters(name, created_at, updated_at) VALUES(?, ?, ?)",
            (name.strip() or "未命名名单", ts, ts),
        )
        roster_id = int(cur.lastrowid)
        self._insert_members(roster_id, items)
        return roster_id

    def rename_roster(self, roster_id: int, name: str) -> None:
        self._ensure_unlocked(roster_id)
        self.conn.execute(
            "UPDATE rosters SET name=?, updated_at=? WHERE id=?",
            (name.strip() or "未命名名单", now_iso(), roster_id),
        )
        self.conn.commit()

    def replace_members(
        self, roster_id: int, items: Iterable[tuple[str, str, str | None]]
    ) -> None:
        """items: (name, raw, group_name). 整体替换名单成员和分组。"""
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            self._ensure_unlocked(roster_id)
            self.conn.execute("DELETE FROM members WHERE roster_id=?", (roster_id,))
            self.conn.execute("DELETE FROM groups WHERE roster_id=?", (roster_id,))
            self._insert_members(roster_id, items)
            self.conn.execute(
                "UPDATE rosters SET updated_at=? WHERE id=?", (now_iso(), roster_id)
            )

    def _insert_members(
        self, roster_id: int, items: Iterable[tuple[str, str, str | None]]
    ) -> None:
        group_map: dict[str, int] = {}
        rows = []
        for pos, (name, raw, group_name) in enumerate(items):
            gid = None
            if group_name:
                if group_name not in group_map:
                    cur = self.conn.execute(
                        "INSERT INTO groups(roster_id, name, position) VALUES(?, ?, ?)",
                        (roster_id, group_name, len(group_map)),
                    )
                    group_map[group_name] = int(cur.lastrowid)
                gid = group_map[group_name]
            rows.append((roster_id, gid, name, raw, pos))
        self.conn.executemany(
            "INSERT INTO members(roster_id, group_id, name, raw, position) VALUES(?, ?, ?, ?, ?)",
            rows,
        )

    def add_member(self, roster_id: int, name: str, group_name: str | None = None) -> None:
        name = name.strip()
        if not name:
            return
        with self.conn:
            self._ensure_unlocked(roster_id)
            gid = None
            if group_name:
                row = self.conn.execute(
                    "SELECT id FROM groups WHERE roster_id=? AND name=?", (roster_id, group_name)
                ).fetchone()
                if row:
                    gid = row["id"]
                else:
                    cur = self.conn.execute(
                        "INSERT INTO groups(roster_id, name, position) VALUES(?, ?, "
                        "(SELECT COALESCE(MAX(position), -1) + 1 FROM groups WHERE roster_id=?))",
                        (roster_id, group_name, roster_id),
                    )
                    gid = cur.lastrowid
            pos = self.conn.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 FROM members WHERE roster_id=?",
                (roster_id,),
            ).fetchone()[0]
            self.conn.execute(
                "INSERT INTO members(roster_id, group_id, name, raw, position) VALUES(?, ?, ?, ?, ?)",
                (roster_id, gid, name, name, pos),
            )
            self.conn.execute(
                "UPDATE rosters SET updated_at=? WHERE id=?", (now_iso(), roster_id)
            )

    def remove_member(self, roster_id: int, member_id: int) -> None:
        self._ensure_unlocked(roster_id)
        self.conn.execute(
            "DELETE FROM members WHERE id=? AND roster_id=?", (member_id, roster_id)
        )
        self.conn.commit()

    def update_member_name(self, roster_id: int, member_id: int, name: str) -> None:
        self._ensure_unlocked(roster_id)
        name = name.strip()
        if name:
            self.conn.execute(
                "UPDATE members SET name=?, raw=? WHERE id=? AND roster_id=?",
                (name, name, member_id, roster_id),
            )
            self.conn.commit()

    def delete_roster(self, roster_id: int) -> None:
        """软删除，进入回收站，可撤销恢复。"""
        self.conn.execute(
            "UPDATE rosters SET deleted_at=? WHERE id=? AND deleted_at IS NULL",
            (now_iso(), roster_id),
        )
        self.conn.commit()

    def restore_roster(self, roster_id: int) -> None:
        self.conn.execute(
            "UPDATE rosters SET deleted_at=NULL WHERE id=?", (roster_id,)
        )
        self.conn.commit()

    def purge_roster(self, roster_id: int) -> None:
        self.conn.execute("DELETE FROM rosters WHERE id=?", (roster_id,))
        self.conn.commit()

    def purge_trash(self) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM rosters WHERE deleted_at IS NOT NULL")
            self.conn.execute("DELETE FROM draws WHERE deleted_at IS NOT NULL")

    # ---------- lock ----------
    def lock_roster(self, roster_id: int, password: str) -> None:
        if not password:
            raise ValueError("密码不能为空")
        self.conn.execute(
            "UPDATE rosters SET locked=1, lock_hash=?, updated_at=? WHERE id=?",
            (hash_password(password), now_iso(), roster_id),
        )
        self.conn.commit()

    def unlock_roster(self, roster_id: int, password: str) -> bool:
        row = self.conn.execute(
            "SELECT lock_hash FROM rosters WHERE id=?", (roster_id,)
        ).fetchone()
        if not row or not verify_password(password, row["lock_hash"]):
            return False
        self.conn.execute(
            "UPDATE rosters SET locked=0, lock_hash=NULL, updated_at=? WHERE id=?",
            (now_iso(), roster_id),
        )
        self.conn.commit()
        return True

    def unlock_after_delete(self, roster_id: int) -> None:
        """恢复未上锁状态，仅在删除名单重建路径中由回收站清除时使用。"""
        self.conn.execute(
            "UPDATE rosters SET locked=0, lock_hash=NULL WHERE id=?", (roster_id,)
        )
        self.conn.commit()

    # ---------- draws ----------
    def add_draw(
        self,
        roster: Roster | None,
        mode: str,
        rule: str,
        display: str,
        results: list[dict[str, Any]],
        detail: dict[str, Any] | None = None,
    ) -> int:
        with self.conn:
            return self._insert_draw(
                now_iso(), roster.id if roster else None, roster.name if roster else "",
                mode, rule, display, results, detail,
            )

    def _insert_draw(
        self, created_at: str, roster_id: int | None, roster_name: str, mode: str,
        rule: str, display: str, results: list[dict[str, Any]], detail: dict[str, Any] | None,
    ) -> int:
        cur = self.conn.execute(
            "INSERT INTO draws(created_at, roster_id, roster_name, mode, rule, display, detail_json) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            (created_at, roster_id, roster_name, mode, rule, display,
             json.dumps(detail or {}, ensure_ascii=False)),
        )
        draw_id = int(cur.lastrowid)
        self.conn.executemany(
            "INSERT INTO draw_results(draw_id, name, group_name, draw_index) VALUES(?, ?, ?, ?)",
            (
                (draw_id, item.get("name", ""), item.get("group"), idx)
                for idx, item in enumerate(results)
            ),
        )
        return draw_id

    @staticmethod
    def _draw_from_row(row: sqlite3.Row) -> DrawRecord:
        return DrawRecord(
            id=row["id"],
            created_at=row["created_at"],
            list_id=row["roster_id"],
            list_name=row["roster_name"],
            mode=row["mode"],
            rule=row["rule"],
            display=row["display"],
            detail_json=row["detail_json"],
            deleted_at=row["deleted_at"],
        )

    def import_draw_record(self, data: dict[str, Any]) -> int:
        """从配置包恢复一条历史记录（保留原时间，不覆盖现有记录）。"""
        with self.conn:
            return self._insert_imported_draw(data, None)

    def _insert_imported_draw(self, data: dict[str, Any], roster_id: int | None) -> int:
        return self._insert_draw(
            data.get("时间") or now_iso(),
            roster_id,
            data.get("名单") or "",
            data.get("模式") or "single",
            data.get("规则") or "norepeat",
            data.get("展示方式") or "auto",
            data.get("结果") or [],
            data.get("详情"),
        )

    def restore_bundle_data(self, rosters: list[dict], history: list[dict]) -> None:
        """追加备份数据，整批失败时回滚；仅关联本次恢复的新名单。"""
        roster_ids: dict[int, int] = {}
        with self.conn:
            for roster in rosters:
                name = roster.get("name") or "导入名单"
                members = (
                    (member["name"], member.get("raw", member["name"]), member.get("group"))
                    for member in (roster.get("members") or [])
                    if member.get("name")
                )
                roster_id = self._insert_roster(f"{name}（配置包导入）", members)
                if "id" in roster:
                    roster_ids[roster["id"]] = roster_id
            # 备份中的历史按数据库 ID 倒序排列。
            for record in reversed(history):
                self._insert_imported_draw(record, roster_ids.get(record.get("roster_id")))

    @staticmethod
    def _draw_filters(
        roster_id: int | None, start: str | None, end: str | None, alias: str = "d"
    ) -> tuple[str, list[Any]]:
        sql = ""
        params: list[Any] = []
        if roster_id is not None:
            sql += f" AND {alias}.roster_id=?"
            params.append(roster_id)
        if start:
            sql += f" AND julianday({alias}.created_at)>=julianday(?)"
            params.append(start)
        if end:
            sql += f" AND julianday({alias}.created_at)<=julianday(?)"
            params.append(end)
        return sql, params

    def list_draws(
        self,
        include_deleted: bool = False,
        roster_id: int | None = None,
        start: str | None = None,
        end: str | None = None,
    ) -> list[DrawRecord]:
        filters, params = self._draw_filters(roster_id, start, end)
        if not include_deleted:
            filters += " AND d.deleted_at IS NULL"
        return self._read_draws(filters, params)

    def get_draw(self, draw_id: int) -> DrawRecord | None:
        records = self._read_draws(" AND d.id=?", [draw_id])
        return records[0] if records else None

    def _read_draws(self, filters: str, params: list[Any]) -> list[DrawRecord]:
        sql = (
            "SELECT d.*, r.id AS result_id, r.name, r.group_name "
            "FROM draws d LEFT JOIN draw_results r ON r.draw_id=d.id WHERE 1=1"
            + filters + " ORDER BY d.id DESC, r.draw_index, r.id"
        )
        records: list[DrawRecord] = []
        for row in self.conn.execute(sql, params):
            if not records or records[-1].id != row["id"]:
                records.append(self._draw_from_row(row))
            if row["result_id"] is not None:
                records[-1].results.append({"name": row["name"], "group": row["group_name"]})
        return records

    def delete_draw(self, draw_id: int) -> None:
        self.conn.execute(
            "UPDATE draws SET deleted_at=? WHERE id=? AND deleted_at IS NULL",
            (now_iso(), draw_id),
        )
        self.conn.commit()

    def restore_draw(self, draw_id: int) -> None:
        self.conn.execute("UPDATE draws SET deleted_at=NULL WHERE id=?", (draw_id,))
        self.conn.commit()

    def stats(self, roster_id: int | None = None, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        filters, params = self._draw_filters(roster_id, start, end, "d2")
        outer_filters, outer_params = self._draw_filters(roster_id, start, end)
        # SQLite 从 MAX 对应的行取出原始时间字符串（含时区）。
        sql = (
            "SELECT r.name, COUNT(*) AS count, "
            "(SELECT d2.created_at FROM draw_results r2 JOIN draws d2 ON d2.id=r2.draw_id "
            " WHERE r2.name=r.name AND d2.deleted_at IS NULL AND d2.mode != 'random_groups'"
            + filters +
            " ORDER BY julianday(d2.created_at) DESC, d2.id DESC LIMIT 1) AS last_at "
            "FROM draw_results r JOIN draws d ON d.id=r.draw_id "
            "WHERE d.deleted_at IS NULL AND d.mode != 'random_groups'"
            + outer_filters + " GROUP BY r.name ORDER BY count DESC, r.name"
        )
        params += outer_params
        return [
            {"name": row["name"], "count": row["count"], "last_at": row["last_at"]}
            for row in self.conn.execute(sql, params)
        ]
