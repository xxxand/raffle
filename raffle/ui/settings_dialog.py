from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..exporter import export_bundle, import_bundle
from ..models import AppSettings
from ..scale import px
from ..storage import Storage
from .safe_combo import SafeComboBox
from .theme import STAGE_MUTED, STAGE_TEXT
from .widgets import available_font_families, load_font_file, make_font, paint_stage_background


def bundle_rosters(storage: Storage) -> list[dict]:
    result = []
    for r in storage.list_rosters():
        result.append(
            {
                "name": r.name,
                "members": [
                    {"name": m.name, "raw": m.raw, "group": m.group_name}
                    for m in r.members
                ],
            }
        )
    return result


def bundle_history(storage: Storage) -> list[dict]:
    result = []
    for d in storage.list_draws():
        result.append(
            {
                "id": d.id,
                "时间": d.created_at,
                "名单": d.list_name,
                "模式": d.mode,
                "规则": d.rule,
                "展示方式": d.display,
                "结果": d.results,
                "详情": _json(d.detail_json),
            }
        )
    return result


def _json(text: str):
    import json

    try:
        return json.loads(text)
    except ValueError:
        return {}


class FontPreviewWidget(QWidget):
    """按当前字体、字号、加粗与背景色绘制效果预览（字号按预览框等比缩小）。"""

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._image: QPixmap | None = None
        self.setMinimumHeight(px(190))

    def set_settings(self, settings: AppSettings) -> None:
        if settings.background_image != self.settings.background_image:
            self._image = QPixmap(settings.background_image) if settings.background_image else None
        self.settings = settings
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        paint_stage_background(p, QRectF(self.rect()), self.settings, self._image)
        h = self.height()
        title_size = min(round(self.settings.title_font_size * 0.75), 34)
        name_size = min(round(self.settings.name_font_size * 0.6), 48)
        p.setPen(QColor(STAGE_TEXT))
        p.setFont(make_font(self.settings, title_size, bold=self.settings.title_bold))
        p.drawText(
            QRectF(px(12), px(10), self.width() - px(24), h * 0.26),
            Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap,
            self.settings.title or "抽签助手",
        )
        p.setFont(make_font(self.settings, name_size, bold=self.settings.name_bold))
        p.drawText(
            QRectF(px(12), h * 0.30, self.width() - px(24), h * 0.50),
            Qt.AlignCenter | Qt.TextWordWrap,
            "陈雨桐 · Alex",
        )
        p.setPen(QColor(STAGE_MUTED))
        p.setFont(self.font())
        p.drawText(
            QRectF(px(10), h - px(26), self.width() - px(20), px(20)),
            Qt.AlignCenter,
            "预览中，字号按比例缩小",
        )
        p.end()


class SettingsDialog(QDialog):
    def __init__(self, storage: Storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self._font_files: dict[str, str | None] = {"chinese": None, "english": None}
        self._font_buttons: dict[str, QPushButton] = {}
        self.setWindowTitle("设置")
        self.resize(px(700), px(680))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(px(16), px(16), px(16), px(16))
        outer.setSpacing(px(12))
        tabs = QTabWidget(self)
        outer.addWidget(tabs, 1)
        form = self._form_tab(tabs, "舞台外观")
        audio = self._form_tab(tabs, "声音与动画")
        system = self._form_tab(tabs, "窗口与备份")

        self.preview = FontPreviewWidget(AppSettings(), self)
        form.addRow(self.preview)

        self.title_edit = QLineEdit()
        form.addRow("标题：", self.title_edit)

        color_row = QHBoxLayout()
        self.color_btn = QPushButton()
        self.color_btn.clicked.connect(self._pick_color)
        color_row.addWidget(self.color_btn)
        self.color_label = QLabel()
        color_row.addWidget(self.color_label, 1)
        form.addRow("背景颜色：", color_row)

        self.bg_image = self._path_row(form, "背景图片：", "图片 (*.png *.jpg *.jpeg *.bmp *.webp)", "选择背景图片")
        self.music = self._path_row(audio, "背景音乐：", "音频 (*.mp3 *.wav *.ogg *.flac *.m4a)", "选择背景音乐")

        self.music_volume = QSpinBox()
        self.music_volume.setRange(0, 100)
        self.music_volume.setSuffix("%")
        audio.addRow("音乐音量：", self.music_volume)
        self.sfx = self._path_row(audio, "抽中音效：", "音频 (*.mp3 *.wav *.ogg *.flac *.m4a)", "选择抽中音效")
        self.sfx_volume = QSpinBox()
        self.sfx_volume.setRange(0, 100)
        self.sfx_volume.setSuffix("%")
        audio.addRow("音效音量：", self.sfx_volume)

        self.auto_duration = QDoubleSpinBox()
        self.auto_duration.setRange(0.0, 120.0)
        self.auto_duration.setSingleStep(0.1)
        self.auto_duration.setDecimals(1)
        self.auto_duration.setSuffix(" 秒")
        self.auto_duration.setSpecialValueText("直接揭晓")
        self.auto_duration.setToolTip("设为 0 秒时直接揭晓。自动滚动开始后无法跳过。")
        audio.addRow("自动滚动时长：", self.auto_duration)
        self.wheel_duration = QDoubleSpinBox()
        self.wheel_duration.setRange(0.2, 60.0)
        self.wheel_duration.setSingleStep(0.1)
        self.wheel_duration.setDecimals(1)
        self.wheel_duration.setSuffix(" 秒")
        audio.addRow("转盘旋转时长：", self.wheel_duration)

        self.chinese_font = self._font_row(form, "中文字体：", "chinese")
        self.chinese_font.setToolTip("中文及未在英文字体中出现的字符使用该字体；可选已有字体或导入字体文件")
        self.english_font = self._font_row(form, "英文字体：", "english")
        self.english_font.setToolTip("英文与数字优先使用该字体；可选已有字体或导入字体文件")
        self.title_size = QSpinBox()
        self.title_size.setRange(16, 120)
        form.addRow("标题字号（像素）：", self.title_size)
        self.title_bold = QCheckBox("标题加粗")
        form.addRow("", self.title_bold)
        self.name_size = QSpinBox()
        self.name_size.setRange(24, 240)
        form.addRow("姓名字号（像素）：", self.name_size)
        self.name_bold = QCheckBox("姓名加粗")
        form.addRow("", self.name_bold)

        self.win_w = QSpinBox()
        self.win_w.setRange(640, 3840)
        system.addRow("默认窗口宽度：", self.win_w)
        self.win_h = QSpinBox()
        self.win_h.setRange(480, 2160)
        system.addRow("默认窗口高度：", self.win_h)
        self.win_w.setToolTip("窗口会按可用屏幕大小缩小")
        self.win_h.setToolTip(self.win_w.toolTip())
        self.ui_scale = QDoubleSpinBox()
        self.ui_scale.setRange(0.0, 3.0)
        self.ui_scale.setSingleStep(0.05)
        self.ui_scale.setDecimals(2)
        self.ui_scale.setSpecialValueText("自动（WSLg 读取 Windows 缩放）")
        self.ui_scale.setSuffix(" 倍")
        self.ui_scale.setToolTip("界面整体缩放，修改后重启程序生效。默认自动。")
        system.addRow("界面缩放（重启生效）：", self.ui_scale)

        bundle_row = QHBoxLayout()
        exp = QPushButton("导出全套配置…")
        exp.setToolTip("包含资源、名单和历史记录")
        exp.clicked.connect(self._export_bundle)
        imp = QPushButton("导入全套配置…")
        imp.clicked.connect(self._import_bundle)
        bundle_row.addWidget(exp)
        bundle_row.addWidget(imp)
        system.addRow("备份与迁移：", bundle_row)

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("保存")
        box.button(QDialogButtonBox.Cancel).setText("取消")
        box.accepted.connect(self._save)
        box.rejected.connect(self.reject)
        outer.addWidget(box)

        self._load(self.storage.load_settings())
        self._connect_preview()

    @staticmethod
    def _form_tab(tabs: QTabWidget, title: str) -> QFormLayout:
        scroll = QScrollArea(tabs)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        content = QWidget(scroll)
        content.setObjectName("settingsPage")
        form = QFormLayout(content)
        form.setContentsMargins(px(16), px(16), px(16), px(16))
        form.setSpacing(px(10))
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        scroll.setWidget(content)
        tabs.addTab(scroll, title)
        return form

    def _font_row(self, form: QFormLayout, label: str, role: str) -> SafeComboBox:
        row = QHBoxLayout()
        combo = SafeComboBox()
        combo.setEditable(True)
        combo.setInsertPolicy(SafeComboBox.NoInsert)
        combo.setMinimumContentsLength(12)
        combo.setSizeAdjustPolicy(SafeComboBox.AdjustToMinimumContentsLengthWithIcon)
        self._add_families(combo, available_font_families())
        btn = QPushButton("导入字体文件…")
        btn.clicked.connect(lambda: self._import_font(role))
        row.addWidget(combo, 1)
        row.addWidget(btn)
        form.addRow(label, row)
        self._font_buttons[role] = btn
        return combo

    @staticmethod
    def _add_families(combo: SafeComboBox, families: list[str]) -> None:
        existing = {combo.itemText(i) for i in range(combo.count())}
        for family in families:
            if family not in existing:
                combo.addItem(family)

    def _import_font(self, role: str) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择字体文件",
            "",
            "字体文件 (*.ttf *.otf *.ttc);;所有文件 (*)",
        )
        if not path:
            return
        suffix = Path(path).suffix.lower() or ".ttf"
        target_dir = Path(self.storage.data_dir) / "assets" / "fonts"
        target_dir.mkdir(parents=True, exist_ok=True)
        dest = target_dir / f"imported_{role}{suffix}"
        try:
            shutil.copy2(path, dest)
        except OSError as exc:
            QMessageBox.warning(self, "导入失败", f"无法复制字体文件：\n{exc}")
            return
        families = load_font_file(dest)
        if not families:
            try:
                dest.unlink(missing_ok=True)
            except OSError:
                pass
            QMessageBox.warning(self, "导入失败", "无法识别该字体文件，请确认是有效的 .ttf / .otf / .ttc 字体。")
            return
        combo = self.chinese_font if role == "chinese" else self.english_font
        self._add_families(combo, families)
        combo.setCurrentText(families[0])
        self._font_files[role] = str(dest)
        self._font_buttons[role].setToolTip(f"已导入字体文件：{dest.name}（字体族：{families[0]}）")
        self._refresh_preview()

    def _connect_preview(self) -> None:
        self.title_edit.textChanged.connect(self._refresh_preview)
        self.bg_image.textChanged.connect(self._refresh_preview)
        self.chinese_font.currentTextChanged.connect(self._refresh_preview)
        self.english_font.currentTextChanged.connect(self._refresh_preview)
        self.title_size.valueChanged.connect(self._refresh_preview)
        self.title_bold.toggled.connect(self._refresh_preview)
        self.name_size.valueChanged.connect(self._refresh_preview)
        self.name_bold.toggled.connect(self._refresh_preview)
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        if hasattr(self, "preview"):
            self.preview.set_settings(self.settings_from_form())

    def _path_row(self, form: QFormLayout, label: str, filters: str, title: str) -> QLineEdit:
        row = QHBoxLayout()
        edit = QLineEdit()
        edit.setPlaceholderText("留空表示不使用")
        row.addWidget(edit, 1)
        btn = QPushButton("选择…")
        clear = QPushButton("清除")

        def choose():
            path, _ = QFileDialog.getOpenFileName(self, title, "", filters)
            if path:
                edit.setText(path)

        btn.clicked.connect(choose)
        clear.clicked.connect(edit.clear)
        row.addWidget(btn)
        row.addWidget(clear)
        form.addRow(label, row)
        return edit

    def _load(self, s: AppSettings) -> None:
        self.title_edit.setText(s.title)
        self._color = list(s.background_color)
        self._update_color_ui()
        self.bg_image.setText(s.background_image or "")
        self.music.setText(s.music or "")
        self.sfx.setText(s.sfx or "")
        self.music_volume.setValue(s.music_volume)
        self.sfx_volume.setValue(s.sfx_volume)
        self.auto_duration.setValue(s.auto_duration)
        self.wheel_duration.setValue(s.wheel_duration)
        for role, file_path, combo, family in (
            ("chinese", s.chinese_font_file, self.chinese_font, s.chinese_font),
            ("english", s.english_font_file, self.english_font, s.english_font),
        ):
            self._font_files[role] = file_path or None
            if file_path:
                families = load_font_file(file_path)
                if families:
                    self._add_families(combo, families)
                self._font_buttons[role].setToolTip(f"已导入字体文件：{Path(file_path).name}")
            combo.setCurrentText(family)
        self.title_size.setValue(s.title_font_size)
        self.title_bold.setChecked(s.title_bold)
        self.name_size.setValue(s.name_font_size)
        self.name_bold.setChecked(s.name_bold)
        self.win_w.setValue(s.window_width)
        self.win_h.setValue(s.window_height)
        self.ui_scale.setValue(s.ui_scale)

    def _update_color_ui(self) -> None:
        r, g, b = self._color
        color = QColor(r, g, b)
        text_color = "#203442" if color.lightness() > 155 else "#ffffff"
        self.color_btn.setText("更改颜色")
        self.color_btn.setStyleSheet(
            f"background: {color.name()}; color: {text_color};"
        )
        self.color_label.setText(f"RGB ({r}, {g}, {b})")

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(QColor(*self._color), self, "选择背景颜色")
        if color.isValid():
            self._color = [color.red(), color.green(), color.blue()]
            self._update_color_ui()
            self._refresh_preview()

    def settings_from_form(self) -> AppSettings:
        base = self.storage.load_settings()
        data = base.to_dict()
        data.update(
            {
                "title": self.title_edit.text().strip() or "抽签助手",
                "background_color": list(self._color),
                "background_image": self.bg_image.text().strip() or None,
                "music": self.music.text().strip() or None,
                "sfx": self.sfx.text().strip() or None,
                "music_volume": self.music_volume.value(),
                "sfx_volume": self.sfx_volume.value(),
                "auto_duration": self.auto_duration.value(),
                "wheel_duration": self.wheel_duration.value(),
                "chinese_font": self.chinese_font.currentText().strip() or "Noto Serif CJK SC",
                "english_font": self.english_font.currentText().strip() or "Lora",
                "chinese_font_file": self._font_files["chinese"],
                "english_font_file": self._font_files["english"],
                "title_font_size": self.title_size.value(),
                "title_bold": self.title_bold.isChecked(),
                "name_font_size": self.name_size.value(),
                "name_bold": self.name_bold.isChecked(),
                "window_width": self.win_w.value(),
                "window_height": self.win_h.value(),
                "ui_scale": self.ui_scale.value(),
            }
        )
        return AppSettings.from_dict(data)

    def _save(self) -> None:
        old_scale = self.storage.load_settings().ui_scale
        new_settings = self.settings_from_form()
        self.storage.save_settings(new_settings)
        if abs(new_settings.ui_scale - old_scale) > 0.001:
            QMessageBox.information(self, "界面缩放", "界面缩放将在重启程序后生效。")
        self.accept()

    def _export_bundle(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "导出全套配置", "抽签助手配置.zip", "配置包 (*.zip)"
        )
        if not path:
            return
        try:
            export_bundle(
                path,
                self.settings_from_form(),
                self.storage.data_dir,
                include_lists=bundle_rosters(self.storage),
                include_history=bundle_history(self.storage),
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(exc))
            return
        QMessageBox.information(self, "导出成功", f"全套配置已导出到：\n{path}")

    def _import_bundle(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入全套配置", "", "配置包 (*.zip)")
        if not path:
            return
        try:
            settings, restored = import_bundle(path, self.storage.data_dir)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        self._load(settings)
        added_rosters = 0
        if restored.get("rosters") and QMessageBox.question(
            self,
            "恢复名单",
            f"配置包中包含 {len(restored['rosters'])} 套名单，要一并导入吗？\n"
            "将以新名单形式添加，不会覆盖现有名单。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        ) == QMessageBox.Yes:
            for item in restored["rosters"]:
                name = item.get("name") or "导入名单"
                rid = self.storage.create_roster(f"{name}（配置包导入）")
                members = item.get("members") or []
                self.storage.replace_members(
                    rid,
                    [
                        (m.get("name", ""), m.get("raw", m.get("name", "")), m.get("group"))
                        for m in members
                        if m.get("name")
                    ],
                )
                added_rosters += 1
        added_history = 0
        if restored.get("history") and QMessageBox.question(
            self,
            "恢复历史",
            f"配置包中包含 {len(restored['history'])} 条抽签记录，要一并导入吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        ) == QMessageBox.Yes:
            for rec in restored["history"]:
                self.storage.import_draw_record(rec)
                added_history += 1
        QMessageBox.information(
            self,
            "导入完成",
            f"配置和资源已载入（点击“保存”后生效）。\n"
            f"已导入名单 {added_rosters} 套，历史记录 {added_history} 条。",
        )
