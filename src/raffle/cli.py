"""命令行入口。图形界面及交互终端均按需加载。"""

import csv
import getpass
import json
import os
import re
import secrets
import sqlite3
import stat
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from .arguments import LAYOUTS, parse
from .draw import pools
from .files import DEFAULTS, backup, export, restore, save_settings, settings_from
from .service import (
    assign_groups,
    current_list,
    data_directory,
    hash_password,
    history_table,
    load_settings,
    pick,
    record_round,
    results,
    verify_password,
)
from .storage import Store

ERRORS = (
    ValueError,
    OSError,
    KeyError,
    sqlite3.Error,
    csv.Error,
    re.error,
    ParseError,
    BadZipFile,
)


def tty():
    return sys.stdin.isatty() and sys.stdout.isatty()


def output(args, data, text):
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
    elif text:
        print(text)


def confirm(args, question):
    if args.yes:
        return
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError(f"{question} 请使用 --yes 确认。")
    print(f"{question} [y/N] ", end="", file=sys.stderr, flush=True)
    if input().strip().lower() not in ("y", "yes", "是"):
        raise ValueError("已取消。")


def read_rows(args, text=None):
    from .importers import parse_rows, read_source

    if args.file == "":
        raise ValueError("文件路径不能为空。")
    if args.file == "-":
        text = sys.stdin.read()
    elif args.file:
        text, _ = read_source(args.file, args.sheet, args.range)
    return parse_rows(
        text,
        args.separator,
        LAYOUTS[args.layout],
        args.regex,
        args.skip_header,
        args.dedup,
    )


def temporary_people(args):
    if sum((bool(args.names), args.file is not None, args.roster is not None)) > 1:
        raise ValueError("请在姓名、文件和已保存名单中选择一种来源。")
    text = None
    if args.names:
        text = "\n".join(args.names)
    elif not args.file:
        if not args.roster and not sys.stdin.isatty():
            # 无控制台的启动器可能将标准输入连接到空设备。
            try:
                if stat.S_ISCHR(os.fstat(sys.stdin.fileno()).st_mode):
                    return None
            except (AttributeError, OSError):
                pass
            text = sys.stdin.read()
        if text is None:
            return None
    rows, _, _ = read_rows(args, text)
    if not rows:
        raise ValueError("临时名单为空。")
    return [
        {"id": i, "name": name, "group_name": group, "used": False}
        for i, (group, name, _) in enumerate(rows, 1)
    ]


def draw_command(args, settings, people, store=None, name=None):
    grouped = args.each_group or args.group is not None
    if args.group is not None and not args.group.strip():
        raise ValueError("组名不能为空。")
    if args.animate is not None and not 0 <= args.animate <= 86400:
        raise ValueError("滚动时间必须在 0 到 86400 秒之间。")
    styled = not (args.json or args.plain) and tty()
    if args.manual and not styled:
        raise ValueError("--manual 需要交互式终端。")
    groups = pools(
        people,
        repeat=args.repeat,
        grouped=grouped,
        group=args.group,
        count=args.count,
        rounds=args.rounds,
    )
    if grouped:
        mode = "按组抽签"
    elif args.rounds > 1:
        mode = "连续抽签"
    else:
        mode = "单人抽签" if args.count == 1 else "多人抽签"
    task = secrets.token_hex(8)
    records = []
    for turn in range(1, args.rounds + 1):
        candidates = [p for pool in groups.values() for p in pool]
        if styled and (args.manual or (args.animate and not args.no_animation)):
            from .terminal import roll

            roll(args, settings, candidates, mode, turn)
        winners = pick(groups, args.count, args.repeat)
        record_id = None
        if store is not None:
            record_id = record_round(
                store,
                name,
                mode,
                candidates,
                winners,
                task=task,
                round=turn,
                rounds=args.rounds,
                count=args.count,
                allow_repeat=args.repeat,
                display="终端",
                group=args.group or "",
                redraw=False,
            )
        if not args.repeat:
            used = {p["id"] for p in winners}
            groups = {
                key: [p for p in pool if p["id"] not in used]
                for key, pool in groups.items()
            }
        remaining = sum(map(len, groups.values()))
        entries = [
            {"id": p["id"], "name": p["name"], "group": p["group_name"] or ""}
            for p in winners
        ]
        if args.json:
            records.append(
                {
                    "list": name,
                    "round": turn,
                    "count": len(entries),
                    "remaining": remaining,
                    "winners": entries,
                    "record_id": record_id,
                }
            )
        elif args.plain:
            for entry in entries:
                print(entry["name"])
        elif styled:
            from .terminal import reveal

            reveal(args, entries, turn, remaining, record_id)
        else:
            names = "、".join(
                f"{p['group']}：{p['name']}" if grouped else p["name"] for p in entries
            )
            prefix = f"第 {turn}/{args.rounds} 轮 · " if args.rounds > 1 else ""
            print(f"{prefix}抽中 {len(winners)} 人：{names}\n剩余 {remaining} 人")
    if args.json:
        output(args, records[0] if args.rounds == 1 else records, "")


def group_command(args, people, store=None, name=None):
    if args.save:
        if store is None:
            raise ValueError("临时名单不能保存分组，请先导入。")
        store.list_id(name, edit=True)
        if any(p["group_name"] for p in people):
            confirm(args, f"覆盖“{name}”原有分组？")
    key = "people_per_group" if args.size else "group_count"
    count = args.size or args.count
    groups, assigned = assign_groups(people, key, count)
    record_id = None
    if args.save:
        record_id = record_round(
            store, name, "随机分组", people, assigned, display="终端", **{key: count}
        )
    data = [[{"id": p["id"], "name": p["name"]} for p in g] for g in groups]
    text = "\n".join(
        f"第 {i} 组：" + "、".join(p["name"] for p in g)
        for i, g in enumerate(groups, 1)
    )
    output(args, {"list": name, "groups": data, "record_id": record_id}, text)


def import_command(args, store, settings):
    rows, missed, duplicates = read_rows(args)
    data = {"count": len(rows), "missed": missed, "duplicates": duplicates}
    summary = f"{len(rows)} 项，未匹配 {missed} 项，重复 {duplicates} 项"
    if args.preview:
        data["rows"] = rows
        text = "\n".join(f"{g}\t{n}\t{raw}" for g, n, raw in rows)
        output(args, data, f"组名\t姓名\t原始项\n{text}\n{summary}")
        return
    if not rows:
        raise ValueError("没有可导入的成员。")
    name = args.roster or current_list(store, settings["roster"])
    if args.replace:
        confirm(args, f"替换“{name}”全部成员，原成员移至回收站？")
    store.import_rows(name, rows, args.replace)
    output(args, {**data, "list": name}, f"已导入“{name}”：{summary}")


def list_command(args, store, settings):
    action = args.action
    folder = store.path.parent
    if getattr(args, "name", None) is not None and not args.name.strip():
        raise ValueError("名单名称不能为空。")
    if action == "create":
        name = args.name.strip()
        if name in store.list_names(include_deleted=True):
            raise ValueError("名称已使用，请检查现有名单和回收站。")
        store.ensure_list(name)
    elif action == "add":
        name = args.roster or current_list(store, settings["roster"])
        store.import_rows(name, [(args.group, n, n) for n in args.names])
        output(
            args,
            {"list": name, "count": len(args.names)},
            f"已向“{name}”添加 {len(args.names)} 人。",
        )
        return
    elif not action:
        selected = current_list(store, settings["roster"])
        items = []
        for name in store.list_names():
            people = store.people(name)
            items.append(
                {
                    "name": name,
                    "current": name == selected,
                    "count": len(people),
                    "remaining": sum(not p["used"] for p in people),
                    "locked": bool(store.password_hash(name)),
                }
            )
        output(
            args,
            items,
            "\n".join(
                f"{'*' if r['current'] else ' '} {r['name']}  可抽 {r['remaining']}/{r['count']} 人"
                + ("  已锁定" if r["locked"] else "")
                for r in items
            ),
        )
        return
    else:
        name = args.name or current_list(store, settings["roster"])
        store.list_id(name)
    if action in ("use", "create"):
        settings["roster"] = name
        save_settings(folder, settings)
        message = "当前名单"
    elif action == "show":
        people = [dict(p) for p in store.people(name)]
        output(
            args,
            people,
            "\n".join(
                f"#{p['id']}  {p['name']}  {p['group_name'] or ''}  "
                + ("已抽中" if p["used"] else "可抽")
                for p in people
            )
            or "名单为空。",
        )
        return
    elif action == "delete":
        store.list_id(name, edit=True)
        confirm(args, f"将“{name}”及其记录移入回收站？")
        store.move_trash(name, "名单", [])
        message = "已移入回收站"
    else:
        lock = action == "lock"
        digest = store.password_hash(name)
        if bool(digest) == lock:
            raise ValueError("名单已锁定。" if lock else "名单未锁定。")
        if not sys.stdin.isatty():
            raise ValueError("请在交互式终端输入密码。")
        password = getpass.getpass("设置密码：" if lock else "请输入密码：")
        if not password:
            raise ValueError("密码不能为空。")
        if lock and password != getpass.getpass("确认密码："):
            raise ValueError("两次密码不一致。")
        if not lock and not verify_password(password, digest):
            raise ValueError("密码不正确。")
        store.set_locked(name, lock, hash_password(password) if lock else None)
        message = "已锁定" if lock else "已解锁"
    output(args, {"list": name, "action": action}, f"{message}：{name}")


def history_command(args, store):
    items = []
    if args.roster:
        store.list_id(args.roster)
    for row in store.history(args.roster):
        opt = json.loads(row["settings_json"])
        entries = results(row, opt)
        if args.command == "history":
            if args.action == "show":
                if row["id"] != args.id:
                    continue
                data = {
                    "id": row["id"],
                    "time": row["created_at"],
                    "list": row["list_name"],
                    "mode": row["mode"],
                    "settings": opt,
                    "candidates": json.loads(row["candidates_json"]),
                    "winners": json.loads(row["winners_json"]),
                }
                output(args, data, json.dumps(data, ensure_ascii=False, indent=2))
                return
            if args.search and not any(
                args.search.casefold() in f"{group or ''} {name}".casefold()
                for _, name, group in entries
            ):
                continue
        items.append((row, opt, entries))
        if args.command == "history" and len(items) >= args.limit:
            break
    if args.command == "export":
        headers, rows = history_table(items, not args.log)
        if not rows:
            raise ValueError("没有可导出的记录。")
        path = destination(args, store)
        export(path, headers, rows)
        output(
            args,
            {"path": str(path), "count": len(rows)},
            f"已导出 {len(rows)} 行：{path}",
        )
        return
    if args.action == "show":
        raise ValueError("找不到该记录。")
    data = []
    lines = []
    for row, opt, entries in items:
        data.append(
            {
                "id": row["id"],
                "time": row["created_at"],
                "list": opt.get("list", row["list_name"]),
                "mode": row["mode"],
                "round": opt.get("round", 1),
                "winners": [
                    {"id": pid, "name": n, "group": g} for pid, n, g in entries
                ],
            }
        )
        names = "、".join(f"{g}：{n}" if g else n for _, n, g in entries)
        lines.append(
            f"#{row['id']}  {row['created_at']}  {row['list_name']}  {row['mode']}  {names}"
        )
    output(args, data, "\n".join(lines) or "暂无记录。")


def destination(args, store):
    path = Path(args.path).expanduser()
    if args.command == "backup" and path.suffix.lower() != ".zip":
        raise ValueError("请使用 .zip 备份文件。")
    if path.exists():
        settings = store.path.parent / "settings.json"
        if path.samefile(store.path) or (settings.exists() and path.samefile(settings)):
            raise ValueError("不能覆盖当前数据库或设置文件。")
        confirm(args, f"覆盖已有文件“{path}”？")
    return path


def config_command(args, folder, settings):
    if args.action == "set":
        key = args.key
        if key not in DEFAULTS or key in ("image", "music", "effect", "roster"):
            raise ValueError(
                "请检查设置项，资源用图形界面管理，切换名单请使用 list use。"
            )
        default = DEFAULTS[key]
        value = (
            args.value if isinstance(default, str) else json.loads(args.value.lower())
        )
        if isinstance(default, float):
            if type(value) not in (int, float):
                raise ValueError("时长必须为数字。")
        elif type(value) is not type(default):
            raise ValueError(f"设置项格式错误：{key}")
        choices = {
            "mode": ("单人抽签", "多人抽签", "连续抽签", "按组抽签", "随机分组"),
            "method": ("自动滚动", "手动停止", "转盘", "翻牌", "直接分组"),
            "group_by": ("按组数", "按每组人数"),
        }
        if key in choices and value not in choices[key]:
            raise ValueError("可选值：" + "、".join(choices[key]))
        if key in ("rounds", "count") and (
            type(value) is not int or not 1 <= value <= 9999
        ):
            raise ValueError("人数和轮数必须在 1 到 9999 之间。")
        settings = settings_from(json.dumps({**settings, key: value}))
        folder.mkdir(parents=True, exist_ok=True)
        save_settings(folder, settings)
        settings = {key: settings[key]}
    output(args, settings, "\n".join(f"{k} = {v}" for k, v in settings.items()))


def execute(args):
    cmd = args.command
    if getattr(args, "roster", None) is not None and not args.roster.strip():
        raise ValueError("名单名称不能为空。")
    folder = data_directory()
    if cmd == "data-dir":
        return output(args, {"path": str(folder)}, str(folder))
    settings = load_settings(folder)
    if cmd == "cli":
        if not tty() or args.json or args.plain:
            raise ValueError("交互模式需要终端。脚本请使用 raffle draw 等命令。")
        from .terminal import menu

        return menu(args)
    if cmd == "config":
        return config_command(args, folder, settings)
    if cmd == "import" and args.preview:
        return import_command(args, None, settings)
    if cmd in ("draw", "group"):
        people = temporary_people(args)
        if people is not None:
            if cmd == "draw":
                return draw_command(args, settings, people)
            return group_command(args, people)
    with closing(Store(folder / "raffle.db")) as store:
        if cmd == "list":
            return list_command(args, store, settings)
        if cmd == "import":
            return import_command(args, store, settings)
        if cmd in ("history", "export"):
            return history_command(args, store)
        if cmd == "backup":
            path = destination(args, store)
            backup(path, store, settings)
            return output(args, {"path": str(path)}, f"已备份：{path}")
        if cmd == "restore":
            dest = folder / datetime.now().strftime("恢复前-%Y%m%d-%H%M%S-%f.zip")

            def before(names, count):
                confirm(
                    args, f"恢复 {len(names)} 套名单、{count} 条记录并覆盖本机数据？"
                )
                backup(dest, store, settings)
                return True

            try:
                restore(Path(args.path).expanduser(), store, before)
            except TypeError as exc:
                raise ValueError("备份中的数据格式无效。") from exc
            return output(args, {"backup": str(dest)}, f"恢复完成。原数据备份：{dest}")
        name = args.roster or current_list(store, settings["roster"])
        people = store.people(name)
        if cmd == "draw":
            return draw_command(args, settings, people, store, name)
        if cmd == "group":
            return group_command(args, people, store, name)
        if cmd == "stats":
            data = [
                {"id": p["id"], "name": p["name"], "count": p["draw_count"]}
                for p in people
            ]
            output(
                args,
                data,
                "\n".join(f"#{p['id']}  {p['name']}  {p['count']} 次" for p in data)
                or "名单为空。",
            )
        elif cmd == "reset":
            confirm(args, f"重置“{name}”候选池？历史和累计次数保留。")
            rid = store.record_draw(
                name, mode="重置候选池", settings={}, candidates=people, winners=[]
            )
            output(args, {"list": name, "record_id": rid}, f"已重置“{name}”候选池。")


def main(argv=None):
    if argv is None and sys.platform == "win32":
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure") and not stream.isatty():
                stream.reconfigure(encoding="utf-8")
    try:
        args = parse(sys.argv[1:] if argv is None else argv)
        if args.command in (None, "gui"):
            if getattr(sys, "frozen", False):
                exe = Path(sys.executable).with_name(
                    "抽签助手" + (".exe" if os.name == "nt" else "")
                )
                if sys.platform == "darwin":
                    exe = exe.with_name("抽签助手.app") / "Contents/MacOS/抽签助手"
                if exe.is_file():
                    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
                    os.execv(exe, [str(exe)])
                if args.command == "gui":
                    raise ValueError("请将图形版放在 raffle 同一目录。")
                args.command = "cli"
            else:
                from .app import main as gui

                return gui()
        execute(args)
    except (KeyboardInterrupt, EOFError):
        print("已中止。", file=sys.stderr)
        return 130
    except ERRORS as exc:
        print(f"操作未完成：{exc}", file=sys.stderr)
        return 1
    return 0
