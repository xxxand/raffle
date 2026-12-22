from __future__ import annotations

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDateTimeEdit,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..draw import DISPLAY_LABELS, MODE_LABELS, RULE_LABELS
from ..exporter import export_history, export_stats, export_winners
from ..scale import px
from ..storage import Storage
from .safe_combo import SafeComboBox


def _make_filter_row(storage: Storage, parent):
    row = QHBoxLayout()
    combo = SafeComboBox()
    combo.setMinimumContentsLength(8)
    combo.setSizeAdjustPolicy(SafeComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.addItem("全部名单", None)
    for r in storage.list_rosters():
        combo.addItem(r.name, r.id)
    label = QLabel("名单")
    label.setBuddy(combo)
    row.addWidget(label)
    row.addWidget(combo)
    start_check = QCheckBox("起始时间")
    start_edit = QDateTimeEdit(QDateTime.currentDateTime().addDays(-7))
    start_edit.setCalendarPopup(True)
    start_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
    start_edit.setEnabled(False)
    start_check.toggled.connect(start_edit.setEnabled)
    end_check = QCheckBox("结束时间")
    end_edit = QDateTimeEdit(QDateTime.currentDateTime())
    end_edit.setCalendarPopup(True)
    end_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
    end_edit.setEnabled(False)
    end_check.toggled.connect(end_edit.setEnabled)
    row.addWidget(start_check)
    row.addWidget(start_edit)
    row.addWidget(end_check)
    row.addWidget(end_edit)
    row.addStretch(1)
    return row, combo, start_check, start_edit, end_check, end_edit


class HistoryDialog(QDialog):
    def __init__(self, storage: Storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.setWindowTitle("抽签记录")
        self.resize(px(980), px(620))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(px(16), px(16), px(16), px(16))
        layout.setSpacing(px(10))
        row, self.roster_combo, self.start_check, self.start_edit, self.end_check, self.end_edit = (
            _make_filter_row(storage, self)
        )
        layout.addLayout(row)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["ID", "时间", "名单", "模式", "规则", "展示方式", "结果"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.setColumnWidth(0, px(55))
        self.table.setColumnWidth(1, px(205))
        for column in range(2, 6):
            self.table.setColumnWidth(column, px(100))
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        self.count_label = QLabel("")
        self.count_label.setProperty("role", "muted")
        layout.addWidget(self.count_label)

        btns = QHBoxLayout()
        for text, slot in [
            ("刷新", self.refresh),
            ("导出中奖名单…", self._export_winners),
            ("导出完整记录…", self._export_history),
            ("删除选中记录", self._delete_selected),
        ]:
            b = QPushButton(text)
            if slot == self._export_winners:
                b.setProperty("role", "confirm")
            b.clicked.connect(slot)
            btns.addWidget(b)
        btns.addStretch(1)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        btns.addWidget(close_btn)
        layout.addLayout(btns)
        for w in (self.roster_combo,):
            w.currentIndexChanged.connect(self.refresh)
        for c in (self.start_check, self.end_check):
            c.toggled.connect(self.refresh)
        for e in (self.start_edit, self.end_edit):
            e.dateTimeChanged.connect(self.refresh)
        self.refresh()

    def _filters(self):
        rid = self.roster_combo.currentData()
        start = self.start_edit.dateTime().toString(Qt.ISODate) if self.start_check.isChecked() else None
        end = self.end_edit.dateTime().toString(Qt.ISODate) if self.end_check.isChecked() else None
        return rid, start, end

    def records(self):
        rid, start, end = self._filters()
        return self.storage.list_draws(roster_id=rid, start=start, end=end)

    def refresh(self) -> None:
        self.table.setRowCount(0)
        records = self.records()
        for rec in records:
            row = self.table.rowCount()
            self.table.insertRow(row)
            names = "、".join(x.get("name", "") for x in rec.results)
            if any(x.get("group") for x in rec.results):
                names = "；".join(
                    f"{x.get('group') or '未分组'}：{x.get('name', '')}" for x in rec.results
                )
            values = [
                str(rec.id),
                rec.created_at.replace("T", " ", 1),
                rec.list_name,
                MODE_LABELS.get(rec.mode, rec.mode),
                RULE_LABELS.get(rec.rule, rec.rule),
                DISPLAY_LABELS.get(rec.display, rec.display),
                names,
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(row, col, item)
        self.count_label.setText(f"共 {len(records)} 条记录")

    def _save_dialog(self, title: str, default_name: str) -> str:
        path, _ = QFileDialog.getSaveFileName(
            self, title, default_name,
            "Excel (*.xlsx);;CSV (*.csv);;JSON (*.json);;文本 (*.txt)",
        )
        return path

    def _export_winners(self) -> None:
        path = self._save_dialog("导出中奖名单", "中奖名单.xlsx")
        if not path:
            return
        try:
            export_winners(path, self.records())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(exc))
            return
        QMessageBox.information(self, "导出成功", f"中奖名单已导出到：\n{path}")

    def _export_history(self) -> None:
        path = self._save_dialog("导出完整抽签记录", "抽签记录.json")
        if not path:
            return
        try:
            export_history(path, self.records())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(exc))
            return
        QMessageBox.information(self, "导出成功", f"抽签记录已导出到：\n{path}")

    def _delete_selected(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows:
            return
        if QMessageBox.warning(
            self, "确认删除", f"确定删除选中的 {len(rows)} 条抽签记录吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        ids = [int(self.table.item(r, 0).text()) for r in rows]
        for did in ids:
            self.storage.delete_draw(did)
        self.refresh()
        box = QMessageBox(self)
        box.setWindowTitle("已删除")
        box.setText("记录已删除，可在回收站恢复，或立即撤销。")
        undo_btn = box.addButton("撤销删除", QMessageBox.AcceptRole)
        box.addButton("关闭", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is undo_btn:
            for did in ids:
                self.storage.restore_draw(did)
            self.refresh()


class StatsDialog(QDialog):
    def __init__(self, storage: Storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.setWindowTitle("抽签统计")
        self.resize(px(680), px(520))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(px(16), px(16), px(16), px(16))
        layout.setSpacing(px(10))
        row, self.roster_combo, self.start_check, self.start_edit, self.end_check, self.end_edit = (
            _make_filter_row(storage, self)
        )
        layout.addLayout(row)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["姓名", "被抽中次数", "最近抽中时间"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.setColumnWidth(0, px(180))
        self.table.setColumnWidth(1, px(125))
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        btns = QHBoxLayout()
        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self.refresh)
        export_btn = QPushButton("导出统计…")
        export_btn.setProperty("role", "confirm")
        export_btn.clicked.connect(self._export)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        btns.addWidget(refresh_btn)
        btns.addWidget(export_btn)
        btns.addStretch(1)
        btns.addWidget(close_btn)
        layout.addLayout(btns)
        self.roster_combo.currentIndexChanged.connect(self.refresh)
        self.start_check.toggled.connect(self.refresh)
        self.end_check.toggled.connect(self.refresh)
        self.start_edit.dateTimeChanged.connect(self.refresh)
        self.end_edit.dateTimeChanged.connect(self.refresh)
        self.refresh()

    def rows(self):
        rid = self.roster_combo.currentData()
        start = self.start_edit.dateTime().toString(Qt.ISODate) if self.start_check.isChecked() else None
        end = self.end_edit.dateTime().toString(Qt.ISODate) if self.end_check.isChecked() else None
        return self.storage.stats(roster_id=rid, start=start, end=end)

    def refresh(self) -> None:
        data = self.rows()
        self.table.setRowCount(0)
        for item in data:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(item["name"]))
            self.table.setItem(row, 1, QTableWidgetItem(str(item["count"])))
            self.table.setItem(row, 2, QTableWidgetItem(item.get("last_at") or ""))

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "导出统计", "抽签统计.xlsx",
            "Excel (*.xlsx);;CSV (*.csv);;JSON (*.json);;文本 (*.txt)",
        )
        if not path:
            return
        try:
            export_stats(path, self.rows())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(exc))
            return
        QMessageBox.information(self, "导出成功", f"统计已导出到：\n{path}")
