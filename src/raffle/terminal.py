"""交互式中文终端。输入、显示与普通命令共用同一套业务操作。"""

import asyncio
import os
import secrets
import sys
from contextlib import closing
from time import monotonic, sleep

from prompt_toolkit import Application, prompt
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import Layout, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.output import ColorDepth
from rich.console import Console

from .arguments import LAYOUTS, parse
from .cli import ERRORS, execute
from .service import current_list, data_directory, load_settings
from .storage import Store

BLUE = "bold fg:#86bcff"
GOLD = "bold fg:#ffdf9a"
DIM = "fg:#a4b2cd"


class Back(Exception):
    """返回上一级。"""


def screen(args, render, keys, *, full=True, update=None):
    @keys.add("c-c")
    @keys.add("c-d")
    def stop(event):
        event.app.exit(exception=KeyboardInterrupt())

    @keys.add("escape")
    def cancel(event):
        event.app.exit(exception=Back())

    control = FormattedTextControl(render, show_cursor=False)
    app = Application(
        layout=Layout(
            Window(
                control, wrap_lines=True, style="fg:#e3e6ff bg:#0d162b" if full else ""
            )
        ),
        key_bindings=keys,
        color_depth=ColorDepth.DEPTH_1_BIT
        if args.no_color or "NO_COLOR" in os.environ
        else None,
        full_screen=full,
        erase_when_done=True,
    )
    app.ttimeoutlen = 0.08
    return app.run(
        pre_run=lambda: app.create_background_task(update(app)) if update else None
    )


def select(args, title, choices, header="", *, full=True):
    keys = KeyBindings()
    selected = 0
    digits = "1234567890"

    @keys.add("up")
    @keys.add("down")
    def move(event):
        nonlocal selected
        selected = (
            selected + (1 if event.key_sequence[0].key == "down" else -1)
        ) % len(choices)

    @keys.add("enter")
    def choose(event):
        event.app.exit(result=selected)

    @keys.add("q")
    def quit_menu(event):
        event.app.exit(exception=Back())

    def number(event):
        event.app.exit(result=digits.index(event.data))

    for digit in digits[: len(choices)]:
        keys.add(digit)(number)

    def render():
        lines = [(BLUE, f"\n  raffle  ·  {title}\n\n")]
        if header:
            lines.append(("", f"  {header}\n\n"))
        for index, label in enumerate(choices):
            active = index == selected
            if active:
                lines.append(("[SetCursorPosition]", ""))
            key = digits[index] if index < len(digits) else " "
            lines.append(
                (
                    GOLD if active else "",
                    f"  {'❯' if active else ' '} {key}   {label}\n",
                )
            )
        lines.append((DIM, "\n  ↑↓ 选择    Enter 确认    Esc 返回    q 退出菜单"))
        return lines

    return screen(args, render, keys, full=full)


def ask(label, default=""):
    keys = KeyBindings()

    @keys.add("escape")
    def cancel(event):
        event.app.exit(exception=Back())

    value = prompt(f"{label}：", default=default, key_bindings=keys).strip()
    if not value:
        raise Back()
    return value


def wait(args, again=False):
    keys = KeyBindings()

    @keys.add("enter")
    @keys.add("h")
    @keys.add("H")
    def accept(event):
        event.app.exit(result="history" if event.data.lower() == "h" else "enter")

    label = "[Enter] 再抽一次   [H] 历史   [Esc] 返回" if again else "[Enter] 返回菜单"
    return screen(args, lambda: [(BLUE, label)], keys, full=False)


def roll(args, settings, candidates, mode, turn):
    keys = KeyBindings()
    names = ""
    hint = "按 Space 停止并揭晓" if args.manual else "自动减速揭晓"
    if args.manual:

        @keys.add(" ")
        @keys.add("enter")
        def finish(event):
            event.app.exit()

    def render():
        return [
            (BLUE, f"\n  {mode}   ·   第 {turn} / {args.rounds} 轮\n\n"),
            (
                "",
                f"  候选 {len(candidates)} 人   ·   {'允许重复' if args.repeat else '不重复'}\n\n",
            ),
            (GOLD, f"  {names}\n\n"),
            (DIM, f"  {hint}    Esc 取消"),
        ]

    async def animate(app):
        nonlocal names
        start = monotonic()
        cursor = 0
        while not app.is_done:
            elapsed = monotonic() - start
            if not args.manual and elapsed >= args.animate:
                app.exit()
                return
            if not args.no_animation:
                labels = []
                for _ in range(min(args.count, 8)):
                    person = (
                        secrets.choice(candidates)
                        if settings["shuffle"]
                        else candidates[cursor]
                    )
                    labels.append(person["name"])
                    cursor = (cursor + 1) % len(candidates)
                names = "   ·   ".join(labels)
                app.invalidate()
            progress = 0 if args.manual else elapsed / args.animate
            delay = settings["speed"] / 1000 * (1 + 5 * progress**4)
            await asyncio.sleep(
                delay if args.manual else min(delay, args.animate - elapsed)
            )

    try:
        screen(args, render, keys, update=animate)
    except Back:
        raise KeyboardInterrupt from None


def reveal(args, entries, turn, remaining, record_id):
    console = Console(
        no_color=args.no_color or "NO_COLOR" in os.environ,
        highlight=False,
        markup=False,
        emoji=False,
    )
    console.print(
        f"第 {turn} / {args.rounds} 轮 · 抽中 {len(entries)} 人",
        style="bold bright_blue",
    )
    for i, entry in enumerate(entries, 1):
        if i > 1 and not args.no_animation and (args.animate or args.manual):
            sleep(min(0.18, 2 / len(entries)))
        console.print(
            f"  {i:02}   {entry['name']}   {entry['group']}   #{entry['id']}",
            style="bold #ffdf9a",
        )
    status = f"历史记录 #{record_id}" if record_id else "临时名单"
    console.print(f"剩余 {remaining} 人 · {status}\n")


def action_args(args, index, name, names, people, settings):
    if index < 4:
        cmd = ["draw", "-l", name]
        if index:
            cmd += ["-n", ask("每组人数" if index == 3 else "每轮人数")]
        if index == 2:
            cmd += ["-r", ask("轮数")]
        if index == 3:
            groups = list(
                dict.fromkeys(p["group_name"] for p in people if p["group_name"])
            )
            choice = select(args, "抽取范围", ["每组分别抽取", *groups])
            cmd += ["--group", groups[choice - 1]] if choice else ["--each-group"]
        if settings["repeat"]:
            cmd.append("--repeat")
        if not args.no_animation:
            method = select(args, "揭晓方式", ["自动滚动", "手动停止", "立即揭晓"])
            if method == 0:
                cmd += ["--animate", str(settings["duration"])]
            elif method == 1:
                cmd.append("--manual")
        return cmd
    if index == 4:
        size = select(args, "随机分组", ["按组数", "按每组人数"])
        cmd = [
            "group",
            "-l",
            name,
            "--size" if size else "-n",
            ask("每组人数" if size else "组数"),
        ]
        if select(args, "分组结果", ["仅展示", "保存到当前名单"]):
            cmd.append("--save")
        return cmd
    if index == 5:
        path = ask("名单文件路径").strip("\"'")
        if path == "-":
            raise ValueError("请输入文件路径。管道导入请使用 raffle import -。")
        layout = select(args, "导入格式", list(LAYOUTS.values()))
        cmd = ["import", path, "--layout", list(LAYOUTS)[layout], "-l", name]
        if select(args, "首行", ["包含姓名", "跳过表头"]):
            cmd.append("--skip-header")
        execute(parse([*cmd, "--preview"]))
        if select(
            args,
            "确认导入",
            ["追加到当前名单", "替换当前名单"],
            "按 Esc 取消导入",
            full=False,
        ):
            cmd.append("--replace")
        return cmd
    if index == 6:
        op = select(
            args,
            "名单管理",
            [
                "切换名单",
                "查看成员",
                "新建名单",
                "添加成员",
                "锁定",
                "解锁",
                "删除名单",
            ],
            name,
        )
        if op == 0:
            return ["list", "use", names[select(args, "切换名单", names)]]
        if op == 2:
            return ["list", "create", ask("新名单名称")]
        if op == 3:
            return ["list", "add", "-l", name, *ask("输入姓名，以空格分隔").split()]
        return ["list", {1: "show", 4: "lock", 5: "unlock", 6: "delete"}[op], name]
    if index == 7:
        op = select(
            args,
            "历史与统计",
            [
                "最近记录",
                "搜索",
                "查看快照",
                "中奖统计",
                "导出中奖名单",
                "导出完整日志",
            ],
        )
        if op == 0:
            return ["history", "-l", name]
        if op == 1:
            return ["history", "-l", name, "--search", ask("姓名或组名")]
        if op == 2:
            return ["history", "show", ask("记录编号")]
        if op == 3:
            return ["stats", "-l", name]
        return ["export", ask("导出文件路径"), "-l", name] + (
            ["--log"] if op == 5 else []
        )
    if index == 8:
        return ["reset", "-l", name]
    op = select(
        args,
        "设置与备份",
        [
            "切换重复抽取",
            "滚动时长",
            "查看全部设置",
            "备份",
            "恢复",
            "数据目录",
        ],
    )
    if op == 0:
        return ["config", "set", "repeat", str(not settings["repeat"])]
    if op == 1:
        return ["config", "set", "duration", ask("滚动秒数")]
    if op in (3, 4):
        return ["backup" if op == 3 else "restore", ask("ZIP 文件路径")]
    return ["config" if op == 2 else "data-dir"]


def menu(args):
    folder = data_directory()
    choices = [
        "单人抽签",
        "多人抽签",
        "连续抽签",
        "按组抽签",
        "随机分组",
        "导入名单",
        "名单管理",
        "历史记录",
        "重置候选池",
        "设置与备份",
    ]
    while True:
        settings = load_settings(folder)
        with closing(Store(folder / "raffle.db")) as store:
            name = current_list(store, settings["roster"])
            names = store.list_names()
            people = store.people(name)
        available = (
            len(people) if settings["repeat"] else sum(not p["used"] for p in people)
        )
        rule = "允许重复" if settings["repeat"] else "不重复"
        header = f"{name}   ·   可抽 {available}/{len(people)} 人   ·   {rule}"
        try:
            index = select(args, "抽签助手", choices, header)
        except Back:
            return
        try:
            cmd = action_args(args, index, name, names, people, settings)
            action = parse(cmd)
            action.no_color = args.no_color
            action.no_animation = args.no_animation
            action.yes = args.yes
            while True:
                execute(action)
                key = wait(args, index < 4)
                if index >= 4:
                    break
                if key == "history":
                    execute(parse(["history", "-l", name]))
                    wait(args)
                    break
        except Back:
            continue
        except (KeyboardInterrupt, SystemExit, *ERRORS) as exc:
            if isinstance(exc, KeyboardInterrupt):
                print("已中止。已完成的记录保留。", file=sys.stderr)
            elif not isinstance(exc, SystemExit):
                print(f"操作未完成：{exc}", file=sys.stderr)
            try:
                wait(args)
            except Back:
                continue
