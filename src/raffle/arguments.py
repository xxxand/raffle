"""命令行参数和中文帮助。"""

import argparse
import sys

from . import __version__

LAYOUTS = {
    "normal": "普通名单",
    "group-first": "组名在前",
    "name-first": "姓名在前",
    "headings": "组名标题行",
}


def positive(text):
    if not text.isdecimal() or not 1 <= int(text) <= 9999:
        raise argparse.ArgumentTypeError("请输入 1 到 9999 的整数。")
    return int(text)


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        super().__init__(add_help=False, allow_abbrev=False, **kwargs)
        self.color = False
        self._positionals.title = "参数"
        self._optionals.title = "选项"
        self.add_argument("-h", "--help", action="help", help="查看帮助")
        for flag, help_text in (
            ("--json", "输出 JSON"),
            ("--plain", "纯文本，抽签时每行一个姓名"),
            ("--yes", "确认覆盖、重置或删除"),
            ("--no-color", "关闭颜色"),
            ("--no-animation", "关闭动画"),
        ):
            self.add_argument(
                flag, action="store_true", default=argparse.SUPPRESS, help=help_text
            )

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"参数错误：{message}\n")


def roster(parser):
    parser.add_argument(
        "-l", "--list", dest="roster", metavar="名单", help="指定已保存的名单"
    )


def source(parser):
    roster(parser)
    parser.add_argument("--sheet", metavar="工作表", help="Excel 工作表名称")
    parser.add_argument("--range", metavar="区域", help="表格范围，例如 A2:B50")
    parser.add_argument(
        "--layout",
        choices=LAYOUTS,
        default="normal",
        help="普通、组名在前、姓名在前、组名标题行",
    )
    parser.add_argument(
        "--separator",
        metavar="分隔符",
        default="换行",
        help="换行、逗号、空格、制表符或自定义分隔符",
    )
    parser.add_argument("--regex", metavar="表达式", help="提取姓名，优先取第一捕获组")
    parser.add_argument("--skip-header", action="store_true", help="跳过首行")
    parser.add_argument("--dedup", action="store_true", help="按组名和姓名去重")


def parser():
    root = Parser(
        prog="raffle",
        description="抽签助手 · 不带参数启动图形界面。使用 raffle cli 进入中文终端。",
    )
    root.add_argument(
        "--version", action="version", version=f"raffle {__version__}", help="显示版本"
    )
    commands = root.add_subparsers(dest="command", title="命令", metavar="命令")
    commands.add_parser("gui", help="启动图形界面")
    commands.add_parser("cli", help="进入交互式终端")
    draw = commands.add_parser(
        "draw", help="抽签", description="例如：raffle draw 张三 李四 王五 -n 2"
    )
    group = commands.add_parser("group", help="随机分组")
    for cmd in (draw, group):
        source(cmd)
        cmd.add_argument(
            "names",
            nargs="*",
            metavar="姓名",
            help="临时名单，默认从当前名单或管道读取",
        )
        cmd.add_argument(
            "-f", "--file", metavar="文件", help="临时名单文件，- 表示标准输入"
        )
    draw.add_argument(
        "-n",
        "--count",
        metavar="人数",
        type=positive,
        default=1,
        help="每轮人数，按组时为每组人数",
    )
    draw.add_argument(
        "-r", "--rounds", metavar="轮数", type=positive, default=1, help="轮数"
    )
    draw.add_argument("--repeat", action="store_true", help="允许重复抽取")
    groups = draw.add_mutually_exclusive_group()
    groups.add_argument("--group", metavar="组名", help="只抽指定组")
    groups.add_argument("--each-group", action="store_true", help="每组分别抽取")
    display = draw.add_mutually_exclusive_group()
    display.add_argument("--animate", type=float, metavar="秒", help="滚动后揭晓")
    display.add_argument("--manual", action="store_true", help="按空格停止并揭晓")
    sizes = group.add_mutually_exclusive_group(required=True)
    sizes.add_argument(
        "-n", "--count", metavar="组数", type=positive, help="平均分成几组"
    )
    sizes.add_argument("--size", metavar="人数", type=positive, help="每组人数")
    group.add_argument("--save", action="store_true", help="写入名单和历史")

    imp = commands.add_parser("import", help="导入名单，默认追加")
    source(imp)
    imp.add_argument("file", metavar="文件", help="名单文件，- 表示标准输入")
    imp.add_argument("--preview", action="store_true", help="只预览，不写入")
    imp.add_argument("--replace", action="store_true", help="替换现有成员")
    lists = commands.add_parser("list", help="查看与管理名单")
    actions = lists.add_subparsers(dest="action", metavar="操作", title="名单管理")
    for action, label in (
        ("show", "查看成员"),
        ("use", "切换当前名单"),
        ("create", "新建并切换"),
        ("lock", "锁定"),
        ("unlock", "解锁"),
        ("delete", "移入回收站"),
    ):
        cmd = actions.add_parser(action, help=label)
        cmd.add_argument(
            "name", metavar="名单", **({"nargs": "?"} if action == "show" else {})
        )
    add = actions.add_parser("add", help="添加成员")
    roster(add)
    add.add_argument("names", nargs="+", metavar="姓名")
    add.add_argument("--group", metavar="组名", help="指定成员所属组")

    history = commands.add_parser("history", help="查看抽签记录")
    roster(history)
    history.add_argument(
        "-n",
        "--limit",
        metavar="条数",
        type=positive,
        default=10,
        help="最近记录数，默认 10",
    )
    history.add_argument("--search", metavar="关键词", help="搜索姓名或组名")
    detail = history.add_subparsers(dest="action", metavar="操作", title="记录")
    detail.add_parser("show", help="查看完整快照").add_argument(
        "id", type=int, metavar="编号"
    )
    for action, label in (("stats", "统计中奖次数"), ("reset", "重置候选池")):
        roster(commands.add_parser(action, help=label))
    for action, label in (
        ("export", "导出中奖名单或日志"),
        ("backup", "完整 ZIP 备份"),
        ("restore", "从 ZIP 恢复"),
    ):
        cmd = commands.add_parser(action, help=label)
        cmd.add_argument("path", metavar="文件")
        if action == "export":
            roster(cmd)
            cmd.add_argument("--log", action="store_true", help="导出完整抽签日志")
    config = commands.add_parser("config", help="查看或修改设置")
    change = config.add_subparsers(dest="action", metavar="操作", title="设置")
    setting = change.add_parser("set", help="修改设置，例如 config set duration 3")
    setting.add_argument("key", metavar="设置项")
    setting.add_argument("value", metavar="值")
    commands.add_parser("data-dir", help="显示数据目录")
    return root


def parse(argv):
    args = parser().parse_args(
        argv,
        argparse.Namespace(
            json=False,
            plain=False,
            no_color=False,
            no_animation=False,
            yes=False,
        ),
    )
    if args.json and args.plain:
        raise ValueError("--json 与 --plain 只能选择一项。")
    return args
