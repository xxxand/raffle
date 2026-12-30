"""抽签记录、按条目汇总和结果导出。"""

import json
from collections import Counter

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDateEdit, QLabel, QLineEdit, QPlainTextEdit

from .widgets import Panel, Table, ask, button, combo, export_dialog, guarded, line


def results(row, settings):
    names = json.loads(row["winners_json"])
    groups = settings.get("groups", [""] * len(names))
    ids = settings.get("winner_ids", [""] * len(names))
    return list(zip(ids, names, groups, strict=True))


class History(Panel):
    def __init__(self, parent):
        super().__init__(parent, "历史记录与统计")
        self.store = parent.store
        self.roster = combo(["全部名单", *self.store.list_names()])
        self.roster.setCurrentIndex(
            self.store.list_names().index(parent.selected_list()) + 1
        )
        self.mode = combo(
            [
                "全部模式",
                "单人抽签",
                "多人抽签",
                "连续抽签",
                "按组抽签",
                "随机分组",
                "重置候选池",
            ]
        )
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索抽中姓名或组名")
        self.start = QDateEdit(QDate(2000, 1, 1))
        self.end = QDateEdit(QDate.currentDate())
        for field in (self.start, self.end):
            field.setCalendarPopup(True)
            field.setDisplayFormat("yyyy-MM-dd")
        self.root.addLayout(
            line(self.roster, self.mode, self.start, "至", self.end, self.search)
        )
        self.table = Table(["时间", "名单", "模式", "轮次", "结果"])
        self.table.horizontalHeader().setSectionResizeMode(
            4, self.table.horizontalHeader().ResizeMode.Stretch
        )
        self.root.addWidget(self.table)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText(
            "点选一条记录查看规则、名单快照与结果。可多选导出。"
        )
        self.detail.setMaximumHeight(140)
        self.root.addWidget(self.detail)
        self.total = QLabel()
        self.root.addLayout(
            line(
                self.total,
                button("删除所选", self.remove),
                None,
                button("统计", self.stats),
                button("导出记录", lambda: self.export(False)),
                button("导出中奖名单", lambda: self.export(True)),
            )
        )
        self.table.itemSelectionChanged.connect(self.describe)
        for signal in (
            self.roster.currentIndexChanged,
            self.mode.currentIndexChanged,
            self.search.textChanged,
            self.start.dateChanged,
            self.end.dateChanged,
        ):
            signal.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.items = []
        data = []
        self.name = self.roster.currentText() if self.roster.currentIndex() else None
        for row in self.store.history(self.name):
            if self.mode.currentIndex() and self.mode.currentText() != row["mode"]:
                continue
            stamp = row["created_at"].replace("T", " ")
            if not self.start.text() <= stamp[:10] <= self.end.text():
                continue
            options = json.loads(row["settings_json"])
            entries = results(row, options)
            text = "、".join(
                f"{group}：{name}" if group else name for _, name, group in entries
            )
            if self.search.text().strip().casefold() not in text.casefold():
                continue
            self.items.append((row, options, entries))
            turn = f"{options.get('round', 1)} / {options.get('rounds', 1)}"
            data.append(
                [stamp, options.get("list", row["list_name"]), row["mode"], turn, text]
            )
        self.table.fill(data)
        self.total.setText(f"共 {len(data)} 条")
        self.detail.clear()

    def describe(self):
        selection = self.table.indices()
        if not selection:
            self.detail.clear()
            return
        row, opt, entries = self.items[selection[0]]
        rule = "允许重复" if opt.get("allow_repeat") else "不重复"
        text = "、".join(f"{group} {name} (#{pid})" for pid, name, group in entries)
        self.detail.setPlainText(
            f"记录 #{row['id']}　{opt.get('display', '')}　{rule}\n结果：{text}\n"
            f"候选名单：{'、'.join(json.loads(row['candidates_json']))}\n完整日志：{row['settings_json']}"
        )

    def selected(self):
        return [self.items[i] for i in self.table.indices()] or self.items

    @guarded
    def export(self, winners):
        rows = []
        for row, opt, entries in reversed(self.selected()):
            base = [
                row["created_at"],
                opt.get("list", row["list_name"]),
                row["mode"],
                opt.get("round", 1),
            ]
            if winners:
                if row["mode"] != "随机分组":
                    rows.extend(
                        [*base, group, pid, name] for pid, name, group in entries
                    )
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
        export_dialog(self, "中奖名单" if winners else "抽签日志", headers, rows)

    def stats(self):
        counts = Counter()
        for row, opt, entries in self.items:
            if row["mode"] != "随机分组":
                for pid, name, _ in entries:
                    counts[row["list_name"], pid or name] += 1
        data = []
        for roster in [self.name] if self.name else self.store.list_names():
            for p in self.store.people(roster):
                data.append(
                    [
                        roster,
                        p["id"],
                        p["name"],
                        counts.pop((roster, p["id"]), 0),
                        p["draw_count"],
                    ]
                )
        for (roster, key), count in counts.items():
            data.append([roster, key, "历史条目", count, "—"])
        dialog = Panel(self, "按筛选条件统计（累计包含已移至回收站的抽签）")
        table = Table(["名单", "编号", "姓名", "筛选内次数", "累计次数"])
        table.fill(data)
        dialog.root.addWidget(table)
        dialog.root.addWidget(
            button("导出统计", lambda: self.export_stats(table.headers, data))
        )
        dialog.exec()

    @guarded
    def export_stats(self, headers, data):
        export_dialog(self, "抽签统计", headers, data)

    def remove(self):
        if self.table.indices() and ask(
            self, "删除记录", "将所选记录移到回收站？累计次数和候选池保持不变。"
        ):
            for row, _, _ in self.selected():
                self.store.move_trash(row["list_name"], "记录", [row["id"]])
            self.refresh()
