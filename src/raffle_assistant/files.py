"""可迁移的本机资源、备份和表格导出。"""

import csv
import json
import math
import re
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from .storage import Store

DEFAULTS = {
    "title": "抽签助手",
    "background": "#04055f",
    "duration": 2.0,
    "wheel": 4.0,
    "speed": 50,
    "shuffle": True,
    "all_cards": True,
    "volume": 45,
    "effect_volume": 80,
    "music": "",
    "effect": "",
    "image": "",
    "size": 0,
    "fullscreen": False,
    "roster": "",
    "mode": "单人抽签",
    "method": "自动滚动",
    "repeat": False,
    "count": 1,
    "rounds": 3,
    "group": "",
    "group_by": "按组数",
}
MEDIA = ("image", "music", "effect")


def settings_from(text):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise TypeError("无法识别设置。")
    values = DEFAULTS.copy()
    for key, default in DEFAULTS.items():
        val = data.get(key, default)
        if key in ("duration", "wheel"):
            val = float(val)
            if not math.isfinite(val) or not 0 <= val <= 86400:
                raise ValueError("动画时长无效。")
        if type(val) is not type(default):
            raise ValueError(f"设置项格式错误：{key}")
        values[key] = val
    if not re.fullmatch("#[0-9a-fA-F]{6}", values["background"]):
        raise ValueError("请输入 #RRGGBB 背景色。")
    for k in MEDIA:
        if values[k] and not re.fullmatch(r"[a-f0-9]{32}\.[a-z0-9]+", values[k]):
            raise ValueError("资源名称无效。")
    for k, low, high in (
        ("speed", 10, 500),
        ("size", 0, 300),
        ("volume", 0, 100),
        ("effect_volume", 0, 100),
    ):
        if not low <= values[k] <= high:
            raise ValueError(f"设置超出范围：{k}")
    return values


def save_settings(folder, values):
    temp = folder / "settings.tmp"
    temp.write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf8")
    temp.replace(folder / "settings.json")


def add_asset(folder, source, suffix):
    assets = folder / "assets"
    assets.mkdir(exist_ok=True)
    dest = assets / (uuid4().hex + suffix.lower())
    with dest.open("wb") as stream:
        shutil.copyfileobj(source, stream)
    return dest.name


def backup(path, store, settings):
    with TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / "raffle.db"
        with closing(sqlite3.connect(snapshot)) as db:
            store.connection.backup(db)
        with ZipFile(path, "w", ZIP_DEFLATED) as out:
            out.write(snapshot, "raffle.db")
            out.writestr("settings.json", json.dumps(settings, ensure_ascii=False))
            for item in MEDIA:
                if settings[item]:
                    key = "assets/" + settings[item]
                    out.write(store.path.parent / key, key)


def restore(path, store, confirm):
    """只复制已知表中的数据，使用临时库预检后再替换。"""
    folder = store.path.parent
    with TemporaryDirectory() as tmp, ZipFile(path) as archive:
        if not {"settings.json", "raffle.db"} <= set(archive.namelist()):
            raise ValueError("请选择完整配置 ZIP。")
        values = settings_from(archive.read("settings.json"))
        snapshot = Path(tmp) / "source.db"
        with archive.open("raffle.db") as src, snapshot.open("wb") as out:
            shutil.copyfileobj(src, out)
        with (
            closing(Store(Path(tmp) / "checked.db")) as checked,
            closing(sqlite3.connect(snapshot)) as db,
        ):
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            for table in ("lists", "people", "draws"):
                columns = [r[1] for r in db.execute(f"PRAGMA table_info({table})")]
                expected = [
                    r[1]
                    for r in checked.connection.execute(f"PRAGMA table_info({table})")
                ]
                if (
                    not columns
                    or set(columns) - set(expected)
                    or set(expected) - set(columns) - {"used", "deleted_at"}
                ):
                    raise ValueError("数据库版本不兼容。")
                names = ",".join(columns)
                marks = ",".join("?" for _ in columns)
                checked.connection.executemany(
                    f"INSERT INTO {table} ({names}) VALUES ({marks})",
                    db.execute(f"SELECT {names} FROM {table}"),
                )
            checked.connection.commit()
            for row in checked.connection.execute("SELECT * FROM draws"):
                if not isinstance(json.loads(row["settings_json"]), dict) or not all(
                    isinstance(json.loads(row[k]), list)
                    for k in ("candidates_json", "winners_json")
                ):
                    raise ValueError("记录格式无效。")
            names = checked.list_names()
            if not confirm(names, len(checked.history())):
                return None
            for item in MEDIA:
                if key := values[item]:
                    with archive.open("assets/" + key) as stream:
                        values[item] = add_asset(folder, stream, Path(key).suffix)
            checked.connection.backup(store.connection)
            save_settings(folder, values)
            return values


def spreadsheet_text(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export(path, headers, rows):
    ext = Path(path).suffix.lower()
    if ext == ".json":
        Path(path).write_text(
            json.dumps(
                [dict(zip(headers, row, strict=True)) for row in rows],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf8",
        )
    elif ext == ".xlsx":
        from openpyxl import Workbook

        book = Workbook()
        for row in [headers, *rows]:
            book.active.append([spreadsheet_text(s) for s in row])
        book.active.freeze_panes = "A2"
        book.save(path)
    elif ext == ".docx":
        from docx import Document

        doc = Document()
        table = doc.add_table(rows=0, cols=len(headers))
        table.style = "Table Grid"
        for row in [headers, *rows]:
            for cell, value in zip(table.add_row().cells, row, strict=True):
                cell.text = str(value)
        doc.save(path)
    elif ext in (".csv", ".txt"):
        with open(path, "w", encoding="utf-8-sig", newline="") as out:
            writer = csv.writer(out, delimiter="," if ext == ".csv" else "\t")
            writer.writerow(headers)
            writer.writerows([spreadsheet_text(s) for s in row] for row in rows)
    else:
        raise ValueError("请选择支持的文件格式。")
