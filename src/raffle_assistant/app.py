"""PySide6 中文桌面界面。"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import secrets
import sys
import zipfile
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from raffle_assistant.draw import DrawError, draw, split_groups
from raffle_assistant.importers import PRESET_PATTERNS, load_file, split_text
from raffle_assistant.storage import Store

APP_NAME = "抽签助手"


def data_directory() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    return Path(base) if base else Path.home() / ".chouqian-zhushou"


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return f"{salt.hex()}:{digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split(":", 1)
        salt = bytes.fromhex(salt_hex)
    except (ValueError, AttributeError):
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return secrets.compare_digest(digest.hex(), digest_hex)


class ImportDialog(QDialog):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle("导入名单")
        self.setMinimumWidth(460)
        self.file_path: str | None = None
        layout = QFormLayout(self)
        self.source = QComboBox()
        self.source.addItems(["粘贴/输入文本", "从文件导入"])
        self.text = QTextEdit()
        self.text.setMaximumHeight(120)
        self.text.setPlaceholderText("每行一项，也可以选择其他分隔符")
        self.separator = QComboBox()
        self.separator.addItems(["换行", "逗号", "制表符", "空格"])
        self.custom_separator = QLineEdit()
        self.custom_separator.setPlaceholderText("可选：自定义分隔符")
        self.pattern = QComboBox()
        self.pattern.addItem("不提取", None)
        for label, expression in PRESET_PATTERNS.items():
            self.pattern.addItem(label, expression)
        self.pattern.addItem("自定义正则…", "__custom__")
        self.range = QLineEdit()
        self.range.setPlaceholderText("Excel 范围，可留空，例如 A1:B40")
        self.browse = QPushButton("选择文件…")
        self.browse.clicked.connect(self.choose_file)
        self.file_label = QLabel("未选择文件")
        layout.addRow("导入方式", self.source)
        layout.addRow("文本内容", self.text)
        layout.addRow("分隔符", self.separator)
        layout.addRow("自定义分隔符", self.custom_separator)
        layout.addRow("正则提取", self.pattern)
        layout.addRow("Excel 范围", self.range)
        layout.addRow(self.browse, self.file_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择名单文件",
            "",
            "支持的文件 (*.txt *.md *.docx *.csv *.xlsx *.xlsm);;所有文件 (*)",
        )
        if path:
            self.file_path = path
            self.file_label.setText(Path(path).name)
            self.source.setCurrentIndex(1)

    def parsed_names(self) -> list[str]:
        if self.source.currentIndex() == 0:
            separator = self.custom_separator.text() or self.separator.currentText()
            names = split_text(self.text.toPlainText(), separator)
        else:
            if not self.file_path:
                raise ValueError("请先选择名单文件。")
            separator = self.custom_separator.text() or self.separator.currentText()
            names = load_file(
                self.file_path,
                separator=separator,
                cell_range=self.range.text().strip() or None,
            )
        pattern = self.pattern.currentData()
        if pattern == "__custom__":
            pattern, ok = QInputDialog.getText(self, "自定义正则", "输入正则表达式：")
            if not ok or not pattern:
                return names
        if pattern:
            from raffle_assistant.importers import apply_extractor

            names = apply_extractor(names, pattern)
        return names


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1280, 800)
        self.setMinimumSize(760, 520)
        self.data_dir = data_directory()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.data_dir / "raffle.db")
        self.settings_path = self.data_dir / "settings.json"
        self.settings = self.read_settings()
        self.store.ensure_list()
        self.candidates: list[str] = []
        self.active = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.roll_tick)
        self.remaining_ticks = 0
        self.result_names: list[str] = []
        self.last_result: list[str] = []
        self.build_ui()
        self.refresh_lists()
        self.apply_theme()

    def read_settings(self) -> dict[str, object]:
        try:
            return json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"title": APP_NAME, "duration": 2, "background": "#04055f"}

    def save_settings(self) -> None:
        self.settings_path.write_text(
            json.dumps(self.settings, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("central")
        root = QVBoxLayout(central)
        root.setContentsMargins(44, 30, 44, 28)
        top = QHBoxLayout()
        self.title = QLineEdit(str(self.settings.get("title", APP_NAME)))
        self.title.setObjectName("title")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setMaxLength(80)
        self.title.editingFinished.connect(self.update_title)
        top.addWidget(self.title, 1)
        self.fullscreen_button = QPushButton("全屏")
        self.fullscreen_button.clicked.connect(self.toggle_fullscreen)
        top.addWidget(self.fullscreen_button)
        root.addLayout(top)

        self.result = QLabel("准备开始")
        self.result.setObjectName("result")
        self.result.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result.setWordWrap(True)
        root.addWidget(self.result, 1)

        self.detail = QLabel("选择名单并设置抽签方式")
        self.detail.setObjectName("detail")
        self.detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.detail)

        controls = QHBoxLayout()
        self.list_box = QComboBox()
        self.list_box.currentTextChanged.connect(self.refresh_people)
        self.mode = QComboBox()
        self.mode.addItems(["单人抽签", "多人抽签", "连续抽签"])
        self.count = QSpinBox()
        self.count.setRange(1, 9999)
        self.count.setValue(1)
        self.allow_repeat = QCheckBox("允许重复")
        self.method = QComboBox()
        self.method.addItems(["自动滚动", "手动停止"])
        self.start_button = QPushButton("开始抽签")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self.start_draw)
        controls.addWidget(QLabel("名单"))
        controls.addWidget(self.list_box, 2)
        controls.addWidget(QLabel("模式"))
        controls.addWidget(self.mode)
        controls.addWidget(QLabel("人数/轮数"))
        controls.addWidget(self.count)
        controls.addWidget(self.allow_repeat)
        controls.addWidget(self.method)
        controls.addWidget(self.start_button)
        root.addLayout(controls)

        actions = QHBoxLayout()
        for label, callback in [
            ("名单管理", self.create_list),
            ("导入名单", self.import_people),
            ("随机分组", self.make_groups),
            ("查看历史", self.show_history),
            ("导出中奖名单", self.export_winners),
            ("导出完整配置", self.export_configuration),
            ("设置", self.open_settings),
        ]:
            button = QPushButton(label)
            button.clicked.connect(callback)
            actions.addWidget(button)
        root.addLayout(actions)
        self.setCentralWidget(central)

    def apply_theme(self) -> None:
        background = str(self.settings.get("background", "#04055f"))
        self.setStyleSheet(
            f"""
            QWidget#central {{ background: {background}; color: white; }}
            QLineEdit, QComboBox, QSpinBox, QListWidget {{
                background: #ffffff; color: #172033; border: 1px solid #d3d8e3;
                border-radius: 7px; padding: 8px;
            }}
            QLineEdit#title {{ background: transparent; color: white; border: 0; font-size: 32px; font-weight: 600; }}
            QLabel#result {{ color: white; font-size: 58px; font-weight: 600; }}
            QLabel#detail {{ color: #d9dcf0; font-size: 16px; padding: 10px; }}
            QPushButton {{
                background: #ffffff; color: #15192a; border: 0; border-radius: 8px;
                padding: 10px 15px; font-size: 14px;
            }}
            QPushButton:hover {{ background: #e8eaff; }}
            QPushButton#primary {{ background: #ffd166; color: #182044; font-weight: 700; }}
            QCheckBox {{ color: white; }}
            """
        )
        font = QFont("Noto Serif CJK SC", 10)
        QApplication.instance().setFont(font)

    def selected_list(self) -> str:
        return self.list_box.currentText() or "默认名单"

    def refresh_lists(self) -> None:
        selected = self.list_box.currentText()
        self.list_box.blockSignals(True)
        self.list_box.clear()
        self.list_box.addItems(self.store.list_names())
        if selected:
            index = self.list_box.findText(selected)
            if index >= 0:
                self.list_box.setCurrentIndex(index)
        self.list_box.blockSignals(False)
        self.refresh_people()

    def refresh_people(self) -> None:
        if not hasattr(self, "detail"):
            return
        people = self.store.people(self.selected_list())
        self.candidates = [person["name"] for person in people]
        self.detail.setText(f"{self.selected_list()} · 共 {len(self.candidates)} 人")

    def import_people(self) -> None:
        dialog = ImportDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            names = dialog.parsed_names()
        except (ValueError, OSError, re.error) as error:
            QMessageBox.warning(self, "导入失败", str(error))
            return
        if not names:
            QMessageBox.warning(self, "没有名单", "没有解析出有效项目，请检查导入内容和正则设置。")
            return
        replace = QMessageBox.question(
            self,
            "导入名单",
            f"解析出 {len(names)} 项。替换当前名单吗？\n选择“否”将追加到当前名单。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Yes,
        )
        try:
            if replace == QMessageBox.StandardButton.Yes:
                self.store.replace_people(self.selected_list(), names)
            elif replace == QMessageBox.StandardButton.No:
                self.store.add_people(self.selected_list(), names)
            else:
                return
        except PermissionError as error:
            QMessageBox.warning(self, "名单已锁定", str(error))
            return
        self.refresh_people()
        self.result.setText(f"已导入 {len(names)} 项")

    def start_draw(self) -> None:
        if self.active:
            if self.method.currentText() == "手动停止":
                self.finish_draw()
            return
        if self.last_result:
            confirmation = QMessageBox.question(
                self,
                "重新抽签",
                "已有抽签结果。重新抽签会保留旧记录，并从当前名单重新抽取，是否继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if confirmation != QMessageBox.StandardButton.Yes:
                return
        try:
            if self.mode.currentText() == "连续抽签":
                if not self.allow_repeat.isChecked() and self.count.value() > len(self.candidates):
                    raise DrawError("连续抽签轮数不能超过当前人数。")
                self.pending_count = self.count.value()
            else:
                self.pending_count = self.count.value() if self.mode.currentText() == "多人抽签" else 1
            if not self.candidates:
                raise DrawError("名单为空，请先导入名单。")
            if not self.allow_repeat.isChecked() and self.pending_count > len(self.candidates):
                raise DrawError(f"抽取人数不能超过当前候选人数（{len(self.candidates)} 人）。")
        except DrawError as error:
            QMessageBox.warning(self, "无法抽签", str(error))
            return
        duration = max(0, int(self.settings.get("duration", 2)))
        if self.method.currentText() == "自动滚动" and duration == 0:
            self.finish_draw()
            return
        self.active = True
        self.start_button.setText("停止并揭晓" if self.method.currentText() == "手动停止" else "滚动中…")
        self.remaining_ticks = duration * 24
        self.timer.start(42)
        if self.method.currentText() == "自动滚动":
            self.remaining_ticks = max(1, self.remaining_ticks)

    def roll_tick(self) -> None:
        if self.candidates:
            self.result.setText(secrets.choice(self.candidates))
        if self.method.currentText() == "自动滚动":
            self.remaining_ticks -= 1
            if self.remaining_ticks <= 0:
                self.finish_draw()

    def finish_draw(self) -> None:
        if not self.active and not getattr(self, "pending_count", 0):
            return
        self.timer.stop()
        self.active = False
        self.start_button.setText("开始抽签")
        try:
            result = draw(
                self.candidates,
                self.pending_count,
                allow_repeat=self.allow_repeat.isChecked(),
            )
        except DrawError as error:
            QMessageBox.warning(self, "无法完成抽签", str(error))
            self.pending_count = 0
            return
        self.result_names = list(result.winners)
        self.result.setText("　 · 　".join(self.result_names))
        self.store.record_draw(
            self.selected_list(),
            mode=self.mode.currentText(),
            settings={
                "count": len(self.result_names),
                "allow_repeat": self.allow_repeat.isChecked(),
                "display": self.method.currentText(),
            },
            candidates=self.candidates.copy(),
            winners=self.result_names.copy(),
        )
        self.last_result = self.result_names.copy()
        self.result_names = []
        self.pending_count = 0
        self.refresh_people()

    def create_list(self) -> None:
        name, ok = QInputDialog.getText(self, "新建名单", "输入名单名称：")
        if not ok or not name.strip():
            return
        self.store.ensure_list(name.strip())
        self.refresh_lists()
        self.list_box.setCurrentText(name.strip())

    def make_groups(self) -> None:
        if not self.candidates:
            QMessageBox.warning(self, "名单为空", "请先导入名单。")
            return
        count, ok = QInputDialog.getInt(self, "随机分组", "分成几组？", 2, 1, len(self.candidates))
        if not ok:
            return
        groups = split_groups(self.candidates, group_count=count)
        text = "\n\n".join(f"第 {index} 组：{'、'.join(group)}" for index, group in enumerate(groups, 1))
        QMessageBox.information(self, "随机分组结果", text)

    def show_history(self) -> None:
        history = self.store.history(self.selected_list())
        if not history:
            QMessageBox.information(self, "抽签记录", "当前名单还没有抽签记录。")
            return
        lines = [
            f"{row['created_at']}  {row['mode']}  →  {'、'.join(json.loads(row['winners_json']))}"
            for row in history[:100]
        ]
        QMessageBox.information(self, "抽签记录（最近 100 条）", "\n".join(lines))

    def export_winners(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出抽签记录", "抽签记录.csv", "CSV 文件 (*.csv)")
        if not path:
            return
        history = self.store.history(self.selected_list())
        with open(path, "w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["时间", "抽签模式", "中奖名单", "名单快照", "设置"])
            for row in reversed(history):
                writer.writerow([
                    row["created_at"],
                    row["mode"],
                    "、".join(json.loads(row["winners_json"])),
                    "、".join(json.loads(row["candidates_json"])),
                    row["settings_json"],
                ])
        QMessageBox.information(self, "导出完成", f"已导出 {len(history)} 条抽签记录。")

    def export_configuration(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出完整配置",
            "抽签助手-完整配置.zip",
            "ZIP 文件 (*.zip)",
        )
        if not path:
            return
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(self.settings_path, "settings.json")
            archive.write(self.store.path, "raffle.db")
            assets = self.data_dir / "assets"
            if assets.exists():
                for resource in assets.rglob("*"):
                    if resource.is_file():
                        archive.write(resource, str(Path("assets") / resource.relative_to(assets)))
        QMessageBox.information(self, "导出完成", "已打包本机设置、名单、抽签记录及资源文件。")

    def open_settings(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("设置")
        form = QFormLayout(dialog)
        duration = QSpinBox()
        duration.setRange(0, 120)
        duration.setValue(int(self.settings.get("duration", 2)))
        color = QLineEdit(str(self.settings.get("background", "#04055f")))
        form.addRow("自动滚动时长（秒）", duration)
        form.addRow("背景颜色（十六进制）", color)
        location = QLabel(str(self.data_dir))
        location.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow("数据保存位置", location)
        lock_button = QPushButton("锁定/解锁当前名单…")
        lock_button.clicked.connect(self.toggle_lock)
        form.addRow(lock_button)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if not color.text().startswith("#") or len(color.text()) != 7:
                QMessageBox.warning(self, "颜色格式错误", "请输入 #RRGGBB 格式颜色。")
                return
            self.settings["duration"] = duration.value()
            self.settings["background"] = color.text()
            self.save_settings()
            self.apply_theme()

    def toggle_lock(self) -> None:
        name = self.selected_list()
        digest = self.store.password_hash(name)
        if digest:
            password, ok = QInputDialog.getText(self, "解锁名单", "输入名单密码：", QLineEdit.EchoMode.Password)
            if ok and verify_password(password, digest):
                self.store.set_locked(name, False)
                QMessageBox.information(self, "名单已解锁", "现在可以编辑名单。")
            elif ok:
                QMessageBox.warning(self, "密码错误", "密码不正确。")
        else:
            password, ok = QInputDialog.getText(self, "锁定名单", "设置名单密码：", QLineEdit.EchoMode.Password)
            if ok and password:
                self.store.set_locked(name, True, hash_password(password))
                QMessageBox.information(self, "名单已锁定", "请妥善保管密码；遗忘后需从备份恢复或删除名单数据。")

    def update_title(self) -> None:
        self.settings["title"] = self.title.text().strip() or APP_NAME
        self.title.setText(str(self.settings["title"]))
        self.save_settings()

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.fullscreen_button.setText("全屏")
        else:
            self.showFullScreen()
            self.fullscreen_button.setText("退出全屏")

    def closeEvent(self, event) -> None:
        self.timer.stop()
        self.store.close()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    window = MainWindow()
    window.show()
    return app.exec()
