"""名单、候选池和逐轮快照。"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from . import __version__


def now():
    return datetime.now().isoformat(timespec="seconds")


def encode(data):
    return json.dumps(data, ensure_ascii=False)


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = self.connection = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.executescript("""
            PRAGMA foreign_keys = ON;
            PRAGMA trusted_schema = OFF;
            CREATE TABLE IF NOT EXISTS lists (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
                locked INTEGER NOT NULL DEFAULT 0, password_hash TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS people (
                id INTEGER PRIMARY KEY,
                list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
                name TEXT NOT NULL, imported_value TEXT NOT NULL, group_name TEXT,
                draw_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS draws (
                id INTEGER PRIMARY KEY,
                list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL, mode TEXT NOT NULL,
                settings_json TEXT NOT NULL, candidates_json TEXT NOT NULL,
                winners_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS by_list ON people(list_id);
        """)
        # 兼容 0.1 数据库，旧版没有保存候选池状态。
        with db:
            for table in ("lists", "people", "draws"):
                columns = {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}
                if "deleted_at" not in columns:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN deleted_at TEXT")
                if table == "people" and "used" not in columns:
                    db.execute(
                        "ALTER TABLE people ADD COLUMN used INTEGER NOT NULL DEFAULT 0"
                    )

    def close(self):
        self.connection.close()

    def list_names(self, *, include_deleted=False):
        query = "SELECT name FROM lists"
        if not include_deleted:
            query += " WHERE deleted_at IS NULL"
        return [row[0] for row in self.connection.execute(query + " ORDER BY id")]

    def ensure_list(self, name="默认名单"):
        if not name.strip():
            raise ValueError("名单名称不能为空。")
        with self.connection as db:
            db.execute(
                "INSERT OR IGNORE INTO lists(name,created_at) VALUES (?,?)",
                (name, now()),
            )
            return self.list_id(name)

    def list_id(self, name, *, edit=False):
        row = self.connection.execute(
            "SELECT id, locked FROM lists WHERE name=? AND deleted_at IS NULL", (name,)
        ).fetchone()
        if not row:
            raise ValueError("名单不存在，请检查回收站。")
        if edit and row["locked"]:
            raise PermissionError("名单已锁定，请先解锁。")
        return row["id"]

    def rename(self, name, new):
        with self.connection as db:
            db.execute(
                "UPDATE lists SET name=? WHERE id=?",
                (new, self.list_id(name, edit=True)),
            )

    def people(self, name):
        return list(
            self.connection.execute(
                "SELECT * FROM people WHERE list_id=? AND deleted_at IS NULL ORDER BY id",
                (self.list_id(name),),
            )
        )

    def import_rows(self, name, rows, replace=False):
        """每行依次为组名、姓名、原始值。重复姓名保留各自的编号。"""
        if not rows or any(not item.strip() for _, item, _ in rows):
            raise ValueError("名单中需要有有效姓名。")
        lid = self.list_id(name, edit=True)
        with self.connection as db:
            if replace:
                db.execute(
                    "UPDATE people SET deleted_at=? WHERE list_id=? AND deleted_at IS NULL",
                    (now(), lid),
                )
            db.executemany(
                "INSERT INTO people(list_id,group_name,name,imported_value) VALUES (?,?,?,?)",
                [(lid, group or None, item.strip(), raw) for group, item, raw in rows],
            )
        return lid

    def add_people(self, name, names, *, group_name=None):
        self.ensure_list(name)
        return self.import_rows(name, [(group_name, n, n) for n in names])

    def replace_people(self, name, names):
        self.ensure_list(name)
        return self.import_rows(name, [(None, n, n) for n in names], True)

    def edit_person(self, name, pid, value, group):
        with self.connection as db:
            db.execute(
                "UPDATE people SET name=?, group_name=? WHERE list_id=? AND id=?",
                (value, group or None, self.list_id(name, edit=True), pid),
            )

    def set_locked(self, name, locked, password_hash=None):
        with self.connection as db:
            db.execute(
                "UPDATE lists SET locked=?,password_hash=? WHERE id=?",
                (int(locked), password_hash, self.list_id(name)),
            )

    def password_hash(self, name):
        return self.connection.execute(
            "SELECT password_hash FROM lists WHERE id=?", (self.list_id(name),)
        ).fetchone()[0]

    def trash(self):
        return list(
            self.connection.execute("""
            SELECT '名单' kind,id,name,name owner,deleted_at FROM lists WHERE deleted_at IS NOT NULL
            UNION ALL SELECT '成员',p.id,p.name,l.name,p.deleted_at FROM people p JOIN lists l
            ON p.list_id=l.id WHERE p.deleted_at IS NOT NULL AND l.deleted_at IS NULL
            UNION ALL SELECT '记录',d.id,d.created_at || ' ' || d.mode,l.name,d.deleted_at
            FROM draws d JOIN lists l ON d.list_id=l.id
            WHERE d.deleted_at IS NOT NULL AND l.deleted_at IS NULL ORDER BY deleted_at DESC
        """)
        )

    def move_trash(self, name, kind, ids, restore=False):
        table = {"成员": "people", "名单": "lists", "记录": "draws"}[kind]
        stamp = None if restore else now()
        with self.connection as db:
            if kind == "名单":
                db.execute("UPDATE lists SET deleted_at=? WHERE name=?", (stamp, name))
            else:
                lid = self.list_id(name, edit=kind == "成员")
                db.executemany(
                    f"UPDATE {table} SET deleted_at=? WHERE list_id=? AND id=?",
                    [(stamp, lid, i) for i in ids],
                )

    def record_draw(self, list_name, *, mode, settings, candidates, winners):
        """在同一事务中保存结果、计数和不重复状态。"""
        people = self.people(list_name)
        if candidates and isinstance(candidates[0], str):
            by_name = {p["name"]: p for p in people}
            if len(by_name) != len(people):
                raise ValueError("同名条目请使用名单编号抽签。")
            candidates = [by_name[n] for n in candidates]
            winners = [by_name[n] for n in winners]
        normal = mode not in ("随机分组", "重置候选池")
        repeat = settings.get("allow_repeat", False)
        lid = self.list_id(list_name, edit=mode == "随机分组")
        ids = [p["id"] for p in winners]
        snapshot = {
            **settings,
            "version": __version__,
            "list": list_name,
            "entries": [[p["id"], p["name"], p["group_name"]] for p in candidates],
            "winner_ids": ids,
        }
        with self.connection as db:
            if mode == "重置候选池":
                db.execute("UPDATE people SET used=0 WHERE list_id=?", (lid,))
            elif mode == "随机分组":
                db.executemany(
                    "UPDATE people SET group_name=? WHERE id=? AND list_id=?",
                    [(p["group_name"], p["id"], lid) for p in winners],
                )
            elif normal:
                if not set(ids).issubset({p["id"] for p in candidates}):
                    raise ValueError("结果超出候选范围。")
                changed = db.executemany(
                    """UPDATE people SET draw_count=draw_count+1, used=CASE WHEN ? THEN used ELSE 1 END
                    WHERE id=? AND list_id=? AND deleted_at IS NULL AND (? OR used=0)""",
                    [(repeat, pid, lid, repeat) for pid in ids],
                )
                if changed.rowcount != len(ids):
                    raise ValueError("候选池已改变，请重新检查名单。")
            return db.execute(
                """INSERT INTO draws(list_id,created_at,mode,settings_json,candidates_json,winners_json)
                   VALUES (?,?,?,?,?,?)""",
                (
                    lid,
                    now(),
                    mode,
                    encode(snapshot),
                    encode([p["name"] for p in candidates]),
                    encode([p["name"] for p in winners]),
                ),
            ).lastrowid

    def history(self, list_name=None):
        query = """SELECT d.*,l.name list_name FROM draws d JOIN lists l ON l.id=d.list_id
                   WHERE d.deleted_at IS NULL AND l.deleted_at IS NULL"""
        params = ()
        if list_name:
            query += " AND list_id=?"
            params = (self.list_id(list_name),)
        return list(self.connection.execute(query + " ORDER BY d.id DESC", params))
