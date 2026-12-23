from __future__ import annotations


from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..exporter import export_roster
from ..scale import px
from ..storage import Storage
from .import_dialog import ImportDialog


def request_unlock(parent, storage: Storage, roster) -> str:
    """要求解锁已上锁名单。返回 unlocked / deleted / cancel。"""
    if not roster.locked:
        return "unlocked"
    while True:
        pwd, ok = QInputDialog.getText(
            parent, "解锁名单", f"名单「{roster.name}」已上锁，请输入密码：",
            QLineEdit.Password,
        )
        if ok:
            if storage.unlock_roster(roster.id, pwd):
                return "unlocked"
            QMessageBox.warning(parent, "密码错误", "密码不正确，请重试。")
            continue
        ret = QMessageBox.question(
            parent,
            "忘记密码",
            "已上锁的名单无法绕过密码恢复编辑权限。\n\n"
            "你可以：\n"
            "• 取消后导出该名单作为备份；\n"
            "• 或删除该名单（移入回收站）后重新导入/新建。\n\n"
            "要立即删除该名单吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ret == QMessageBox.Yes:
            ret2 = QMessageBox.warning(
                parent,
                "确认删除",
                f"确定删除已上锁的名单「{roster.name}」吗？\n名单将移入回收站，可撤销。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ret2 == QMessageBox.Yes:
                storage.delete_roster(roster.id)
                return "deleted"
        return "cancel"


class MemberEditorDialog(QDialog):
    def __init__(self, storage: Storage, roster, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.roster = roster
        self.setWindowTitle(f"编辑名单 - {roster.name}")
        self.resize(px(640), px(560))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(px(16), px(16), px(16), px(16))
        layout.setSpacing(px(10))
        info = QLabel(f"共 {roster.member_count} 人。双击单元格编辑；分组名可留空。")
        info.setProperty("role", "muted")
        layout.addWidget(info)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["姓名", "分组", "原始内容"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table, 1)
        for m in roster.members:
            self._append_row(m.name, m.group_name or "", m.raw)

        btns = QHBoxLayout()
        add_btn = QPushButton("添加一行")
        add_btn.clicked.connect(lambda: self._append_row("", "", ""))
        del_btn = QPushButton("删除选中行")
        del_btn.clicked.connect(self._delete_selected)
        btns.addWidget(add_btn)
        btns.addWidget(del_btn)
        btns.addStretch(1)
        layout.addLayout(btns)

        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Save).setText("保存")
        box.button(QDialogButtonBox.Cancel).setText("取消")
        box.accepted.connect(self._save)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def _append_row(self, name: str, group: str, raw: str) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(name))
        self.table.setItem(row, 1, QTableWidgetItem(group))
        item = QTableWidgetItem(raw)
        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
        self.table.setItem(row, 2, item)

    def _delete_selected(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for row in rows:
            self.table.removeRow(row)

    def _save(self) -> None:
        items = []
        for row in range(self.table.rowCount()):
            name = (self.table.item(row, 0).text() if self.table.item(row, 0) else "").strip()
            group = (self.table.item(row, 1).text() if self.table.item(row, 1) else "").strip() or None
            raw = (self.table.item(row, 2).text() if self.table.item(row, 2) else name).strip()
            if name:
                items.append((name, raw or name, group))
        if not items:
            QMessageBox.warning(self, "名单为空", "名单至少需要保留一个姓名。")
            return
        try:
            self.storage.replace_members(self.roster.id, items)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(exc))
            return
        self.accept()


class TrashDialog(QDialog):
    rosters_restored = Signal()

    def __init__(self, storage: Storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.setWindowTitle("回收站")
        self.resize(px(720), px(460))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(px(16), px(16), px(16), px(16))
        layout.setSpacing(px(10))
        layout.addWidget(QLabel("以下为已删除的名单和抽签记录，可恢复。"))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["类型", "名称 / 内容", "删除时间", "ID"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        row = QHBoxLayout()
        restore_btn = QPushButton("恢复选中项")
        restore_btn.clicked.connect(self._restore)
        clear_btn = QPushButton("清空回收站")
        clear_btn.clicked.connect(self._clear)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        row.addWidget(restore_btn)
        row.addWidget(clear_btn)
        row.addStretch(1)
        row.addWidget(close_btn)
        layout.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        self.table.setRowCount(0)
        for r in self.storage.list_rosters(include_deleted=True):
            if r.deleted_at:
                self._add_row("名单", f"{r.name}（{r.member_count} 人）", r.deleted_at, f"roster:{r.id}")
        for d in self.storage.list_draws(include_deleted=True):
            if d.deleted_at:
                names = "、".join(x.get("name", "") for x in d.results)
                self._add_row("抽签记录", f"{d.list_name}：{names}", d.deleted_at, f"draw:{d.id}")

    def _add_row(self, kind: str, name: str, deleted_at: str, key: str) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        for col, value in enumerate([kind, name, deleted_at, key]):
            self.table.setItem(row, col, QTableWidgetItem(value))

    def _restore(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows:
            return
        rosters_restored = False
        for row in rows:
            key = self.table.item(row, 3).text()
            kind, sid = key.split(":", 1)
            if kind == "roster":
                self.storage.restore_roster(int(sid))
                rosters_restored = True
            else:
                self.storage.restore_draw(int(sid))
        self.refresh()
        if rosters_restored:
            self.rosters_restored.emit()

    def _clear(self) -> None:
        if self.table.rowCount() == 0:
            return
        if QMessageBox.warning(
            self, "清空回收站", "确定永久删除回收站中的全部内容吗？此操作不可撤销。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) == QMessageBox.Yes:
            self.storage.purge_trash()
            self.refresh()


class RosterManagerDialog(QDialog):
    changed = Signal()

    def __init__(self, storage: Storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.setWindowTitle("名单管理")
        self.resize(px(820), px(540))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(px(16), px(16), px(16), px(16))
        layout.setSpacing(px(10))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["名单名称", "人数", "分组数", "状态"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.doubleClicked.connect(self._edit_members)
        layout.addWidget(self.table, 1)

        grid1 = QHBoxLayout()
        for text, slot in [
            ("导入名单", self._import_roster),
            ("新建空名单", self._new_roster),
            ("编辑成员", self._edit_members),
            ("重命名", self._rename_roster),
            ("上锁 / 解锁", self._toggle_lock),
        ]:
            b = QPushButton(text)
            if slot == self._import_roster:
                b.setProperty("role", "confirm")
            b.clicked.connect(slot)
            grid1.addWidget(b)
        layout.addLayout(grid1)
        grid2 = QHBoxLayout()
        for text, slot in [
            ("删除名单", self._delete_roster),
            ("导出名单", self._export_roster),
            ("回收站", self._open_trash),
        ]:
            b = QPushButton(text)
            b.clicked.connect(slot)
            grid2.addWidget(b)
        grid2.addStretch(1)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        grid2.addWidget(close_btn)
        layout.addLayout(grid2)
        self.refresh()

    def refresh(self, select_id: int | None = None) -> None:
        if select_id is None:
            select_id = self.selected_id()
        self.table.setRowCount(0)
        rosters = self.storage.list_rosters()
        for r in rosters:
            row = self.table.rowCount()
            self.table.insertRow(row)
            name_item = QTableWidgetItem(r.name)
            name_item.setData(Qt.UserRole, r.id)
            name_item.setToolTip(r.name)
            self.table.setItem(row, 0, name_item)
            self.table.setItem(row, 1, QTableWidgetItem(str(r.member_count)))
            self.table.setItem(row, 2, QTableWidgetItem(str(len(r.groups))))
            self.table.setItem(row, 3, QTableWidgetItem("已上锁" if r.locked else "可编辑"))
        if rosters and select_id is not None:
            for row in range(self.table.rowCount()):
                if self.table.item(row, 0).data(Qt.UserRole) == select_id:
                    self.table.selectRow(row)
                    break

    def selected_id(self) -> int | None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows:
            return None
        return int(self.table.item(rows[0], 0).data(Qt.UserRole))

    def _selected_roster(self):
        rid = self.selected_id()
        if rid is None:
            QMessageBox.information(self, "提示", "请先选择一个名单。")
            return None
        return self.storage.get_roster(rid)

    def _new_roster(self) -> None:
        name, ok = QInputDialog.getText(self, "新建空名单", "名单名称：")
        if not ok or not name.strip():
            return
        rid = self.storage.create_roster(name.strip())
        self.refresh(rid)
        self.changed.emit()
        roster = self.storage.get_roster(rid)
        if roster and MemberEditorDialog(self.storage, roster, self).exec() == QDialog.Accepted:
            self.refresh(rid)
            self.changed.emit()

    def _import_roster(self) -> None:
        dlg = ImportDialog(self.storage, self)
        if dlg.exec() == QDialog.Accepted:
            self.refresh()
            self.changed.emit()

    def _edit_members(self) -> None:
        roster = self._selected_roster()
        if not roster:
            return
        status = request_unlock(self, self.storage, roster)
        if status == "deleted":
            self.refresh()
            self.changed.emit()
            return
        if status != "unlocked":
            return
        roster = self.storage.get_roster(roster.id)
        if roster and MemberEditorDialog(self.storage, roster, self).exec() == QDialog.Accepted:
            self.refresh(roster.id)
            self.changed.emit()

    def _rename_roster(self) -> None:
        roster = self._selected_roster()
        if not roster:
            return
        if request_unlock(self, self.storage, roster) != "unlocked":
            return
        name, ok = QInputDialog.getText(self, "重命名名单", "新名称：", text=roster.name)
        if ok and name.strip():
            self.storage.rename_roster(roster.id, name.strip())
            self.refresh(roster.id)
            self.changed.emit()

    def _toggle_lock(self) -> None:
        roster = self._selected_roster()
        if not roster:
            return
        if roster.locked:
            if request_unlock(self, self.storage, roster) == "unlocked":
                self.refresh(roster.id)
                self.changed.emit()
            return
        pwd1, ok = QInputDialog.getText(
            self, "上锁名单", f"为名单「{roster.name}」设置密码：", QLineEdit.Password
        )
        if not ok:
            return
        if not pwd1:
            QMessageBox.warning(self, "密码为空", "密码不能为空。")
            return
        pwd2, ok = QInputDialog.getText(self, "确认密码", "请再次输入密码：", QLineEdit.Password)
        if not ok:
            return
        if pwd1 != pwd2:
            QMessageBox.warning(self, "密码不一致", "两次输入的密码不一致。")
            return
        self.storage.lock_roster(roster.id, pwd1)
        QMessageBox.information(self, "已上锁", "名单已上锁，编辑需要密码；仍可抽签和导出。")
        self.refresh(roster.id)
        self.changed.emit()

    def _delete_roster(self) -> None:
        roster = self._selected_roster()
        if not roster:
            return
        msg = f"确定删除名单「{roster.name}」吗？\n名单将移入回收站，可撤销。"
        if roster.locked:
            msg += "\n\n注意：该名单已上锁。"
        if QMessageBox.warning(
            self, "二次确认", msg, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        ) != QMessageBox.Yes:
            return
        self.storage.delete_roster(roster.id)
        self.refresh()
        self.changed.emit()
        ret = QMessageBox.question(
            self, "已删除", f"名单「{roster.name}」已移入回收站。\n要立即撤销删除吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if ret == QMessageBox.Yes:
            self.storage.restore_roster(roster.id)
            self.refresh(roster.id)
            self.changed.emit()

    def _export_roster(self) -> None:
        roster = self._selected_roster()
        if not roster:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出名单",
            f"{roster.name}.xlsx",
            "Excel (*.xlsx);;CSV (*.csv);;JSON (*.json);;文本 (*.txt)",
        )
        if not path:
            return
        try:
            export_roster(path, roster)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(exc))
            return
        QMessageBox.information(self, "导出成功", f"名单已导出到：\n{path}")

    def _open_trash(self) -> None:
        TrashDialog(self.storage, self).exec()
        self.refresh()
        self.changed.emit()
