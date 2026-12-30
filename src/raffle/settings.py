from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices, QImageReader
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
    QTabWidget,
    QWidget,
)
from .files import MEDIA, add_asset, save_settings, settings_from
from .widgets import Panel, button, guarded, line, number
import json


class Settings(Panel):
    def __init__(self, parent):
        super().__init__(parent, "设置")
        self.resize(
            min(980, parent.screen().availableGeometry().width() - 32),
            min(760, parent.screen().availableGeometry().height() - 64),
        )
        self.setStyleSheet("""
            QDialog { background:#101344; color:#f4f4ff; }
            QTabWidget::pane { border:1px solid #34396f; border-radius:10px; top:-1px; }
            QTabBar::tab {
                background:#181b50; color:#c8cbed; padding:13px 24px;
                margin:0 3px; border-top-left-radius:8px; border-top-right-radius:8px;
                font-size:16px; min-width:112px;
            }
            QTabBar::tab:selected { background:#272c70; color:white; }
            QLineEdit, QDoubleSpinBox, QSpinBox {
                background:#222654; color:white; border:1px solid #474d83;
                border-radius:7px; padding:9px 12px; min-height:27px; font-size:16px;
            }
            QCheckBox { color:#f4f4ff; font-size:16px; spacing:10px; padding:7px; }
            QCheckBox::indicator { width:20px; height:20px; }
            QLabel { font-size:16px; color:#eef0ff; }
            QPushButton {
                background:#272c70; color:white; border:1px solid #484e8a;
                border-radius:8px; padding:11px 17px; font-size:15px;
            }
            QPushButton:hover { background:#353a82; }
        """)
        self.values = parent.settings.copy()
        self.fields = {}
        self.paths = {}
        tabs = QTabWidget()
        self.root.addWidget(tabs)
        for title in ("显示与抽签", "图片和声音", "数据与备份"):
            page = QWidget()
            form = QFormLayout(page)
            form.setVerticalSpacing(20)
            form.setHorizontalSpacing(22)
            form.setContentsMargins(28, 24, 28, 26)
            tabs.addTab(page, title)
            if title == "显示与抽签":
                self.title = QLineEdit(self.values["title"])
                self.color = QLineEdit(self.values["background"])
                form.addRow("活动标题", self.title)
                form.addRow(
                    "背景色", line(self.color, button("选择颜色", self.pick_color))
                )
                for k, text in (
                    ("duration", "自动滚动（秒）"),
                    ("wheel", "转盘时长（秒）"),
                ):
                    field = QDoubleSpinBox()
                    field.setRange(0, 86400)
                    field.setValue(self.values[k])
                    self.fields[k] = field
                    form.addRow(text, field)
                self.fields["speed"] = number(self.values["speed"], 10, 500)
                self.fields["size"] = number(self.values["size"], 0, 300)
                self.fields["size"].setSpecialValueText("自动")
                form.addRow("起始换名间隔（毫秒）", self.fields["speed"])
                form.addRow("姓名字号（像素）", self.fields["size"])
                for k, text in (
                    ("shuffle", "随机顺序滚动"),
                    ("all_cards", "选完展示全部牌面"),
                    ("fullscreen", "启动时全屏"),
                ):
                    field = QCheckBox(text)
                    field.setChecked(self.values[k])
                    self.fields[k] = field
                    form.addRow(field)
            elif title == "图片和声音":
                for k, label in zip(
                    MEDIA, ("背景图片", "背景音乐", "揭晓音效"), strict=True
                ):
                    self.paths[k] = QLabel("已设置" if self.values[k] else "未选择")
                    form.addRow(
                        label,
                        line(
                            self.paths[k],
                            None,
                            button("浏览…", lambda k=k: self.choose(k)),
                            button("清除", lambda k=k: self.clear(k)),
                        ),
                    )
                for k, label in (("volume", "音乐音量"), ("effect_volume", "音效音量")):
                    self.fields[k] = number(self.values[k], 0, 100)
                    self.fields[k].setSuffix(" %")
                    form.addRow(label, self.fields[k])
            else:
                form.addRow(
                    button(
                        "打开数据目录",
                        lambda: QDesktopServices.openUrl(
                            QUrl.fromLocalFile(str(parent.data_dir))
                        ),
                    )
                )
                form.addRow(button("导出完整配置…", lambda: self.transfer(False)))
                form.addRow(button("导入完整配置…", lambda: self.transfer(True)))
                note = QLabel(
                    "配置包包含已保存的设置、名单、历史、回收站和图片音频。请妥善保管。"
                    "\n\n每条名单记录的抽取机会相等。重复姓名按独立条目计。展示顺序不影响概率。"
                    "\n名单锁仅限制程序内的编辑，数据文件未加密。"
                )
                note.setWordWrap(True)
                note.setMinimumHeight(145)
                form.addRow(note)
        self.footer("保存", self.submit)

    def pick_color(self):
        color = QColorDialog.getColor(QColor(self.color.text()), self, "选择背景色")
        if color.isValid():
            self.color.setText(color.name())

    def clear(self, k):
        self.values[k] = ""
        self.paths[k].setText("未选择")

    @guarded
    def choose(self, k):
        filters = (
            "图片 (*.jpg *.jpeg *.png *.bmp *.webp)"
            if k == "image"
            else "音频 (*.mp3 *.wav *.ogg *.m4a *.flac *.aac)"
        )
        path, _ = QFileDialog.getOpenFileName(self, "选择文件", "", filters)
        if path:
            if k == "image" and not QImageReader(path).canRead():
                raise ValueError("无法读取图片。")
            self.values[k] = path
            self.paths[k].setText(Path(path).name[:24])

    def transfer(self, restore):
        if self.parent().transfer(restore) and restore:
            self.accept()

    @guarded
    def submit(self):
        app = self.parent()
        for k, field in self.fields.items():
            self.values[k] = (
                field.isChecked() if isinstance(field, QCheckBox) else field.value()
            )
        self.values["title"] = self.title.text().strip() or "抽签助手"
        self.values["background"] = self.color.text().strip()
        for k in MEDIA:
            path = Path(self.values[k])
            if path.is_absolute():
                with path.open("rb") as stream:
                    self.values[k] = add_asset(app.data_dir, stream, path.suffix)
        values = settings_from(json.dumps(self.values))
        save_settings(app.data_dir, values)
        app.settings = values
        app.apply_theme()
        self.accept()
