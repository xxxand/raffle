"""导入预览、名单维护及回收站。"""

import hashlib
import secrets
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
)

from .importers import PRESET_PATTERNS, parse_rows, read_source
from .widgets import Panel, Table, ask, button, combo, export_dialog, guarded, line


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


class ImportDialog(Panel):
    def __init__(self, parent):
        super().__init__(parent, "导入名单")
        self.file = None
        self.source = combo(["粘贴文本", "选择文件"])
        self.sheet = combo([])
        self.area = QLineEdit()
        self.area.setPlaceholderText("范围，例如 A1:B40")
        self.browse = button("打开文件…", self.choose)
        self.root.addLayout(line(self.source, self.browse, self.sheet, self.area))
        self.text = QPlainTextEdit()
        self.text.setMaximumHeight(105)
        self.text.setPlaceholderText(
            "粘贴姓名，每行一个。分组可粘贴 Excel 的两列，或使用 [组名] 标题行。"
        )
        self.root.addWidget(self.text)
        self.layout_mode = combo(["普通名单", "组名在前", "姓名在前", "组名标题行"])
        self.sep = combo(["换行", "逗号", "制表符", "空格", "自定义", "正则分隔"])
        self.delimiter = QLineEdit()
        self.delimiter.setPlaceholderText("分隔符或分隔正则")
        self.root.addLayout(
            line("格式", self.layout_mode, "文本分隔", self.sep, self.delimiter)
        )
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.root.addWidget(self.hint)
        self.preset = combo(["保留原文", *PRESET_PATTERNS, "自定义正则"])
        self.preset.setMinimumContentsLength(16)
        self.regex = QLineEdit()
        self.regex.setPlaceholderText("取第 1 个捕获组；没有捕获组时取整段匹配")
        self.skip = QCheckBox("跳过首行")
        self.dedup = QCheckBox("组内去重")
        self.root.addLayout(line(self.preset, self.regex, self.skip, self.dedup))
        self.table = Table(["组名", "显示姓名", "原始项"])
        self.root.addWidget(self.table)
        self.summary = QLabel("预览后确认导入")
        self.target = combo(["追加到当前名单", "替换当前名单", "新建名单"])
        self.target.setMinimumContentsLength(9)
        self.commit = button("确认导入", self.submit)
        self.root.addLayout(
            line(
                self.summary,
                None,
                self.target,
                button("预览", self.preview),
                self.commit,
            )
        )
        for widget in (
            self.source,
            self.sheet,
            self.sep,
            self.layout_mode,
            self.preset,
        ):
            widget.currentIndexChanged.connect(self.invalidate)
        for widget in (self.area, self.text, self.regex, self.delimiter):
            widget.textChanged.connect(self.invalidate)
        for widget in (self.dedup, self.skip):
            widget.toggled.connect(self.invalidate)
        self.invalidate()

    def invalidate(self):
        self.commit.setEnabled(False)
        self.table.setRowCount(0)
        self.summary.setText("请先预览")
        self.text.setVisible(self.source.currentIndex() == 0)
        self.delimiter.setEnabled(self.sep.currentIndex() >= 4)
        self.regex.setEnabled(self.preset.currentText() == "自定义正则")
        self.hint.setText(
            [
                "文本按分隔符拆分；表格每个非空单元格为一项。按组抽签可切换到两列格式。",
                "每行前两列：一组，张三。默认按制表符或逗号分列，自动建立组。",
                "每行前两列：张三，一组。默认按制表符或逗号分列，自动建立组。",
                "单独一行写 [一组]，下面写成员；下一组另起一行写 [二组]。",
            ][self.layout_mode.currentIndex()]
        )

    @guarded
    def choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择名单",
            "",
            "名单 (*.txt *.md *.docx *.csv *.tsv *.xlsx *.xlsm);;所有文件 (*)",
        )
        if path:
            _, sheets = read_source(path, cell_range="A1:A1")
            self.file = path
            self.browse.setText(Path(path).name[:18])
            self.source.setCurrentIndex(1)
            self.sheet.clear()
            self.sheet.addItems(sheets)
            self.invalidate()

    @guarded
    def preview(self):
        self.invalidate()
        source = self.text.toPlainText()
        if self.source.currentIndex():
            if not self.file:
                raise ValueError("请先打开文件。")
            source, _ = read_source(
                self.file, self.sheet.currentText(), self.area.text().strip()
            )
        sep = self.sep.currentText()
        if self.delimiter.isEnabled():
            sep = ("正则:" if sep == "正则分隔" else "") + self.delimiter.text()
        pattern = (
            self.regex.text()
            if self.regex.isEnabled()
            else PRESET_PATTERNS.get(self.preset.currentText())
        )
        self.rows, missed, dupes = parse_rows(
            source,
            sep,
            self.layout_mode.currentText(),
            pattern,
            self.skip.isChecked(),
            self.dedup.isChecked(),
        )
        self.table.fill(self.rows)
        self.summary.setText(
            f"{len(self.rows)} 项，未匹配 {missed} 项，重复 {dupes} 项"
        )
        self.commit.setEnabled(bool(self.rows))

    @guarded
    def submit(self):
        app = self.parent()
        name = app.selected_list()
        replace = self.target.currentIndex() == 1
        if replace and not ask(
            self, "替换名单", "原有成员将移至回收站，导入的新成员从零次开始。确认替换？"
        ):
            return
        if self.target.currentIndex() == 2:
            name = new_name(self, app.store)
            if not name:
                return
            app.store.ensure_list(name)
        app.store.import_rows(name, self.rows, replace)
        app.refresh_lists(name)
        self.accept()


def new_name(parent, store):
    name, ok = QInputDialog.getText(parent, "名单名称", "输入新名称")
    if not ok or not name.strip():
        return None
    name = name.strip()
    if name in store.list_names(include_deleted=True):
        raise ValueError("名称已使用，请检查现有名单和回收站。")
    return name


class Trash(Panel):
    def __init__(self, parent, store):
        super().__init__(parent, "回收站")
        self.store = store
        self.table = Table(["类型", "所属名单", "内容", "删除时间"])
        self.root.addWidget(self.table)
        self.root.addWidget(button("恢复选中项", self.restore))
        self.reload()

    def reload(self):
        self.rows = self.store.trash()
        self.table.fill(
            [[r["kind"], r["owner"], r["name"], r["deleted_at"]] for r in self.rows]
        )

    @guarded
    def restore(self):
        for i in self.table.indices():
            r = self.rows[i]
            self.store.move_trash(r["owner"], r["kind"], [r["id"]], True)
        self.reload()


class Lists(Panel):
    def __init__(self, parent):
        super().__init__(parent, "名单管理")
        self.store = parent.store
        self.box = combo([])
        self.box.currentTextChanged.connect(self.refresh)
        self.lock = button("锁定", self.toggle_lock)
        self.root.addLayout(
            line(
                self.box,
                button("新建", self.create),
                button("复制", self.duplicate),
                button("改名", self.rename),
                self.lock,
                button("删除名单", self.remove_list),
                button("回收站", self.trash),
            )
        )
        self.table = Table(["编号", "姓名", "组名", "累计抽中", "不重复池", "原始项"])
        self.root.addWidget(self.table)
        self.table.cellDoubleClicked.connect(lambda: self.edit(True))
        self.root.addLayout(
            line(
                button("添加", lambda: self.edit(False)),
                button("编辑", lambda: self.edit(True)),
                button("删除成员", self.remove_people),
                None,
                button("导出名单", self.export),
                button("完成", self.accept),
            )
        )
        self.reload(parent.selected_list())

    def reload(self, name=""):
        self.parent().refresh_lists(name)
        self.box.blockSignals(True)
        self.box.clear()
        self.box.addItems(self.store.list_names())
        self.box.setCurrentText(self.parent().selected_list())
        self.box.blockSignals(False)
        self.refresh()

    def refresh(self):
        self.name = self.box.currentText()
        self.parent().list_box.setCurrentText(self.name)
        self.lock.setText("解锁" if self.store.password_hash(self.name) else "锁定")
        self.rows = self.store.people(self.name)
        self.data = [
            [
                p["id"],
                p["name"],
                p["group_name"] or "",
                p["draw_count"],
                "已抽中" if p["used"] else "可抽",
                p["imported_value"],
            ]
            for p in self.rows
        ]
        self.table.fill(self.data)
        self.parent().refresh_lists(self.name)

    @guarded
    def create(self):
        if name := new_name(self, self.store):
            self.store.ensure_list(name)
            self.reload(name)

    @guarded
    def duplicate(self):
        if name := new_name(self, self.store):
            self.store.ensure_list(name)
            if self.rows:
                self.store.import_rows(
                    name,
                    [
                        (p["group_name"], p["name"], p["imported_value"])
                        for p in self.rows
                    ],
                )
            self.reload(name)

    @guarded
    def rename(self):
        if name := new_name(self, self.store):
            self.store.rename(self.name, name)
            self.reload(name)

    @guarded
    def edit(self, editing):
        self.store.list_id(self.name, edit=True)
        if editing and self.table.currentRow() < 0:
            raise ValueError("请选择成员。")
        dialog = Panel(self, "编辑成员" if editing else "添加成员")
        name, group = QLineEdit(), QLineEdit()
        if editing:
            row = self.rows[self.table.currentRow()]
            name.setText(row["name"])
            group.setText(row["group_name"] or "")
        form = QFormLayout()
        form.addRow("姓名", name)
        form.addRow("组名", group)
        dialog.root.addLayout(form)
        dialog.footer()
        dialog.adjustSize()
        if dialog.exec() and name.text().strip():
            if editing:
                self.store.edit_person(
                    self.name, row["id"], name.text().strip(), group.text().strip()
                )
            else:
                self.store.add_people(
                    self.name, [name.text().strip()], group_name=group.text().strip()
                )
            self.refresh()

    @guarded
    def remove_people(self):
        ids = [self.rows[i]["id"] for i in self.table.indices()]
        if ids and ask(self, "删除成员", f"将选中的 {len(ids)} 名成员移到回收站？"):
            self.store.move_trash(self.name, "成员", ids)
            self.refresh()

    def remove_list(self):
        if ask(
            self,
            "删除名单",
            f"将“{self.name}”及其记录移至回收站？恢复时会保留锁定状态。",
        ):
            self.store.move_trash(self.name, "名单", [])
            self.reload()

    def trash(self):
        Trash(self, self.store).exec()
        self.reload(self.name)

    @guarded
    def export(self):
        export_dialog(self, "抽签名单", self.table.headers, self.data)

    def toggle_lock(self):
        digest = self.store.password_hash(self.name)
        password, ok = QInputDialog.getText(
            self,
            "解锁名单" if digest else "锁定名单",
            "请输入密码。忘记密码可复制为新名单，原名单仍保持锁定。"
            if digest
            else "设置密码。锁定后仍允许抽签和导出。",
            QLineEdit.Password,
        )
        if not ok or not password:
            return
        if digest and not verify_password(password, digest):
            QMessageBox.warning(self, "解锁失败", "密码不正确。")
            return
        if not digest:
            check, ok = QInputDialog.getText(
                self, "确认密码", "再次输入密码", QLineEdit.Password
            )
            if not ok:
                return
            if password != check:
                QMessageBox.warning(self, "锁定失败", "两次输入的密码不一致。")
                return
        self.store.set_locked(
            self.name, not digest, None if digest else hash_password(password)
        )
        self.refresh()
