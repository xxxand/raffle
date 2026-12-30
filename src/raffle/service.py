"""桌面和终端共用的名单、抽签与历史操作。"""

import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

from .draw import draw, split_groups
from .files import DEFAULTS, settings_from

APP_NAME = "抽签助手"


def data_directory():
    """与 Qt 的 AppDataLocation 保持一致，终端无需启动 Qt。"""
    if folder := os.environ.get("RAFFLE_DATA_DIR"):
        return Path(folder).expanduser().resolve()
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or home / "AppData/Roaming")
    elif sys.platform == "darwin":
        base = home / "Library/Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    return base / APP_NAME


def load_settings(folder):
    try:
        return settings_from((folder / "settings.json").read_text(encoding="utf8"))
    except (OSError, ValueError, TypeError):
        return DEFAULTS.copy()


def current_list(store, selected):
    names = store.list_names()
    if names:
        return selected if selected in names else names[0]
    name = "默认名单"
    while name in store.list_names(include_deleted=True):
        name += "（新）"
    store.ensure_list(name)
    return name


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return f"{salt.hex()}:{digest.hex()}"


def verify_password(password, stored):
    try:
        salt = bytes.fromhex(stored.split(":")[0])
        return secrets.compare_digest(hash_password(password, salt), stored)
    except (ValueError, TypeError):
        return False


def pick(groups, count, repeat):
    return [
        p
        for group in groups.values()
        for p in draw(group, count, allow_repeat=repeat).winners
    ]


def record_round(store, name, mode, candidates, winners, **options):
    return store.record_draw(
        name,
        mode=mode,
        settings={**options, "groups": [p["group_name"] or "" for p in winners]},
        candidates=candidates,
        winners=winners,
    )


def assign_groups(people, key, count):
    groups = split_groups(people, **{key: count})
    assigned = [
        dict(p, group_name=f"第 {i} 组") for i, g in enumerate(groups, 1) for p in g
    ]
    return groups, assigned


def results(row, settings):
    names = json.loads(row["winners_json"])
    groups = settings.get("groups", [""] * len(names))
    ids = settings.get("winner_ids", [""] * len(names))
    return list(zip(ids, names, groups, strict=True))


def history_table(items, winners):
    rows = []
    for row, opt, entries in reversed(items):
        base = [
            row["created_at"],
            opt.get("list", row["list_name"]),
            row["mode"],
            opt.get("round", 1),
        ]
        if winners:
            if row["mode"] != "随机分组":
                rows.extend([*base, group, pid, name] for pid, name, group in entries)
        else:
            rows.append(
                [
                    *base,
                    row["winners_json"],
                    row["candidates_json"],
                    row["settings_json"],
                ]
            )
    headers = ["时间", "名单", "模式", "轮次"] + (
        ["组名", "编号", "姓名"] if winners else ["结果", "候选名单", "完整日志"]
    )
    return headers, rows
