from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..importers import (
    REGEX_PRESETS,
    format_import_preview,
    parse_import,
    read_docx_text,
    read_text_file,
)
from ..scale import px
from ..storage import Storage
from .safe_combo import SafeComboBox


DELIMITERS = [
    ("自动识别", "auto"),
    ("换行", "newline"),
    ("制表符 Tab", "tab"),
    ("逗号", "comma"),
    ("分号", "semicolon"),
    ("空格", "space"),
    ("自定义正则分隔符", "custom"),
]

GROUP_MODES = [
    ("不分组", "none"),
    ("按组标题行（[组名] 或 # 组名）", "heading"),
    ("每行两列：姓名 + 组名", "two_columns"),
    ("按人数自动分组", "chunk"),
]


class ImportDialog(QDialog):
    imported = Signal(int)

    def __init__(self, storage: Storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.setWindowTitle("导入名单")
        self.resize(px(860), px(720))
        self._items = []
        self._unmatched = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(px(16), px(16), px(16), px(16))
        outer.setSpacing(px(10))
        scroll = QScrollArea(self)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidgetResizable(True)
        content = QWidget(scroll)
        content.setObjectName("importPage")
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, px(4), 0)
        layout.setSpacing(px(8))
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 3)

        # --- 文本页 ---
        text_page = QWidget()
        tl = QVBoxLayout(text_page)
        row = QHBoxLayout()
        row.addWidget(QLabel("文本 / 文档文件："))
        self.text_path = QLineEdit()
        self.text_path.setReadOnly(True)
        self.text_path.setPlaceholderText("可直接粘贴到下方，或选择 .txt / .csv / .docx 文件")
        row.addWidget(self.text_path, 1)
        btn = QPushButton("选择文件…")
        btn.clicked.connect(self._choose_text_file)
        row.addWidget(btn)
        tl.addLayout(row)
        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlaceholderText("在这里粘贴名单，例如：\n张三\n李四\n王五")
        self.text_edit.textChanged.connect(self.refresh_preview)
        tl.addWidget(self.text_edit, 1)
        self.tabs.addTab(text_page, "文本和文档")

        # --- 表格页 ---
        table_page = QWidget()
        fl = QFormLayout(table_page)
        file_row = QHBoxLayout()
        self.table_path = QLineEdit()
        self.table_path.setPlaceholderText("选择 .xlsx / .xlsm / .csv / .tsv 文件")
        file_row.addWidget(self.table_path, 1)
        tbtn = QPushButton("选择文件…")
        tbtn.clicked.connect(self._choose_table_file)
        file_row.addWidget(tbtn)
        fl.addRow("表格文件：", file_row)
        self.sheet_combo = SafeComboBox()
        self.sheet_combo.setEditable(True)
        fl.addRow("工作表（留空用当前表）：", self.sheet_combo)
        self.range_edit = QLineEdit()
        self.range_edit.setPlaceholderText("例如 A1:B40；留空则读取整张表，每个非空单元格为一个项目")
        self.range_edit.textChanged.connect(self.refresh_preview)
        fl.addRow("单元格范围：", self.range_edit)
        fl.addRow(QLabel("表格文件的每个非空单元格视为一个项目，提取规则同样适用。"))
        self.tabs.addTab(table_page, "表格文件")

        # --- 解析选项 ---
        opt_box = QGroupBox("解析选项")
        form = QFormLayout(opt_box)
        self.delimiter_combo = SafeComboBox()
        for label, key in DELIMITERS:
            self.delimiter_combo.addItem(label, key)
        self.delimiter_combo.currentIndexChanged.connect(self._delimiter_changed)
        form.addRow("分隔符（仅文本）：", self.delimiter_combo)
        self.custom_delim = QLineEdit()
        self.custom_delim.setPlaceholderText(r"自定义正则，例如 [，,;；]+")
        self.custom_delim.setEnabled(False)
        self.custom_delim.textChanged.connect(self.refresh_preview)
        form.addRow("自定义分隔正则：", self.custom_delim)

        regex_row = QHBoxLayout()
        self.regex_preset = SafeComboBox()
        for preset in REGEX_PRESETS:
            self.regex_preset.addItem(preset["label"], preset["pattern"])
        self.regex_preset.currentIndexChanged.connect(self._preset_changed)
        regex_row.addWidget(self.regex_preset)
        self.regex_edit = QLineEdit()
        self.regex_edit.setPlaceholderText("统一提取正则，留空不处理；有分组取第一个非空分组")
        self.regex_edit.textChanged.connect(self.refresh_preview)
        regex_row.addWidget(self.regex_edit, 1)
        form.addRow("每项提取正则：", regex_row)

        group_row = QHBoxLayout()
        self.group_mode = SafeComboBox()
        for label, key in GROUP_MODES:
            self.group_mode.addItem(label, key)
        self.group_mode.currentIndexChanged.connect(self._group_mode_changed)
        group_row.addWidget(self.group_mode, 2)
        self.group_size = QSpinBox()
        self.group_size.setRange(1, 10000)
        self.group_size.setValue(5)
        self.group_size.setPrefix("每组 ")
        self.group_size.setSuffix(" 人")
        self.group_size.setEnabled(False)
        self.group_size.valueChanged.connect(self.refresh_preview)
        group_row.addWidget(self.group_size, 1)
        form.addRow("分组方式：", group_row)
        self.keep_unmatched = QCheckBox("正则未匹配时保留原项（默认丢弃）")
        self.keep_unmatched.stateChanged.connect(self.refresh_preview)
        form.addRow("", self.keep_unmatched)
        layout.addWidget(opt_box)

        # --- 目标名单 ---
        target_box = QGroupBox("保存到")
        tf = QFormLayout(target_box)
        self.target_mode = SafeComboBox()
        self.target_mode.addItem("导入为新名单", "new")
        self.target_mode.addItem("替换现有名单", "replace")
        self.target_mode.currentIndexChanged.connect(self._target_changed)
        tf.addRow("目标：", self.target_mode)
        self.new_name = QLineEdit()
        self.new_name.setPlaceholderText("新名单名称")
        tf.addRow("新名单名称：", self.new_name)
        self.existing_combo = SafeComboBox()
        self.existing_combo.setEnabled(False)
        tf.addRow("现有名单：", self.existing_combo)
        layout.addWidget(target_box)

        self.preview_label = QLabel("预览：0 项")
        self.preview_label.setTextFormat(Qt.PlainText)
        self.preview_label.setProperty("role", "muted")
        layout.addWidget(self.preview_label)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(px(150))
        layout.addWidget(self.preview)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("导入")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._do_import)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self.tabs.currentChanged.connect(self._source_changed)
        self.table_path.editingFinished.connect(self._load_sheets)
        self.sheet_combo.currentTextChanged.connect(self.refresh_preview)
        self._reload_rosters()
        self._source_changed()

    def _reload_rosters(self) -> None:
        self.existing_combo.clear()
        for r in self.storage.list_rosters():
            suffix = "（已上锁，需先解锁）" if r.locked else ""
            self.existing_combo.addItem(f"{r.name}（{r.member_count} 人）{suffix}", r.id)

    def _choose_text_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择文本或文档文件",
            "",
            "支持的文件 (*.txt *.csv *.tsv *.md *.docx);;文本文件 (*.txt *.csv *.tsv *.md);;Word 文档 (*.docx);;所有文件 (*)",
        )
        if not path:
            return
        try:
            if path.lower().endswith(".docx"):
                text = read_docx_text(path)
            else:
                text = read_text_file(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "读取失败", f"无法读取文件：\n{exc}")
            return
        self.text_path.setText(path)
        self.text_edit.setPlainText(text)
        if not self.new_name.text().strip():
            self.new_name.setText(Path(path).stem)

    def _choose_table_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择表格文件",
            "",
            "表格文件 (*.xlsx *.xlsm *.csv *.tsv);;所有文件 (*)",
        )
        if not path:
            return
        self.table_path.setText(path)
        self._load_sheets()
        if not self.new_name.text().strip():
            self.new_name.setText(Path(path).stem)

    def _load_sheets(self) -> None:
        path = self.table_path.text().strip()
        with QSignalBlocker(self.sheet_combo):
            self.sheet_combo.clear()
            if path.lower().endswith((".xlsx", ".xlsm")):
                try:
                    from openpyxl import load_workbook

                    workbook = load_workbook(path, read_only=True)
                    try:
                        self.sheet_combo.addItem("")
                        self.sheet_combo.addItems(workbook.sheetnames)
                    finally:
                        workbook.close()
                except Exception as exc:  # noqa: BLE001
                    self._show_parse_error(exc)
                    return
        self.refresh_preview()

    def _source_changed(self) -> None:
        table = self._is_table_tab()
        self.delimiter_combo.setEnabled(not table)
        self.custom_delim.setEnabled(not table and self.delimiter_combo.currentData() == "custom")
        for index, (_, mode) in enumerate(GROUP_MODES):
            if mode in ("heading", "two_columns"):
                self.group_mode.model().item(index).setEnabled(not table)
        if table and self.group_mode.currentData() in ("heading", "two_columns"):
            with QSignalBlocker(self.group_mode):
                self.group_mode.setCurrentIndex(self.group_mode.findData("none"))
        self._group_mode_changed()

    def _delimiter_changed(self) -> None:
        self.custom_delim.setEnabled(self.delimiter_combo.currentData() == "custom")
        self.refresh_preview()

    def _preset_changed(self) -> None:
        pattern = self.regex_preset.currentData() or ""
        self.regex_edit.blockSignals(True)
        self.regex_edit.setText(pattern)
        self.regex_edit.blockSignals(False)
        self.refresh_preview()

    def _group_mode_changed(self) -> None:
        self.group_size.setEnabled(self.group_mode.currentData() == "chunk")
        self.refresh_preview()

    def _target_changed(self) -> None:
        is_new = self.target_mode.currentData() == "new"
        self.new_name.setEnabled(is_new)
        self.existing_combo.setEnabled(not is_new)

    def _is_table_tab(self) -> bool:
        return self.tabs.currentIndex() == 1

    def _parse(self):
        regex = self.regex_edit.text()
        group_mode = self.group_mode.currentData()
        group_size = self.group_size.value()
        if self._is_table_tab():
            path = self.table_path.text().strip()
            if not path:
                return [], 0
            sheet = self.sheet_combo.currentText() or None
            return parse_import(
                file_kind="table",
                file_path=path,
                regex=regex,
                keep_unmatched=self.keep_unmatched.isChecked(),
                sheet=sheet,
                cell_range=self.range_edit.text().strip() or None,
                group_mode=group_mode,
                group_size=group_size,
            )
        delimiter = self.delimiter_combo.currentData()
        if delimiter == "custom":
            delimiter = self.custom_delim.text().strip() or "newline"
        return parse_import(
            text=self.text_edit.toPlainText(),
            file_kind="text",
            delimiter=delimiter,
            regex=regex,
            keep_unmatched=self.keep_unmatched.isChecked(),
            group_mode=group_mode,
            group_size=group_size,
        )

    def refresh_preview(self) -> None:
        try:
            items, unmatched = self._parse()
        except Exception as exc:  # noqa: BLE001
            self._show_parse_error(exc)
            return
        self._items = items
        self._unmatched = unmatched
        self.preview_label.setText(
            f"预览：共 {len(items)} 项；正则未匹配 {unmatched} 项"
            f"（分组数：{len({i.group for i in items if i.group})}）"
        )
        self.preview.setPlainText(format_import_preview(items))

    def _show_parse_error(self, exc: Exception) -> None:
        self.preview_label.setText(f"解析出错：{exc}")
        self.preview.clear()
        self._items = []

    def _do_import(self) -> None:
        self.refresh_preview()
        items = self._items
        if not items:
            QMessageBox.warning(self, "无法导入", "没有解析到任何项目，请检查内容或解析选项。")
            return
        if self.target_mode.currentData() == "new":
            name = self.new_name.text().strip()
            if not name:
                QMessageBox.warning(self, "缺少名称", "请填写新名单名称。")
                return
        else:
            roster_id = self.existing_combo.currentData()
            if roster_id is None:
                QMessageBox.warning(self, "缺少目标", "没有可替换的现有名单。")
                return
            roster = self.storage.get_roster(roster_id)
            if roster and roster.locked:
                QMessageBox.warning(self, "名单已上锁", "该名单已上锁，请先在名单管理中解锁，或改为导入为新名单。")
                return
        try:
            members = [(it.name, it.raw, it.group) for it in items]
            if self.target_mode.currentData() == "new":
                roster_id = self.storage.create_roster(name, members)
            else:
                self.storage.replace_members(roster_id, members)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        self.imported.emit(int(roster_id))
        self.accept()
