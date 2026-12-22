from __future__ import annotations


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
    QVBoxLayout,
    QWidget,
)

from ..exporter import export_bundle, import_bundle
from ..models import AppSettings
from ..storage import Storage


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


class SettingsDialog(QDialog):
    def __init__(self, storage: Storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.setWindowTitle("设置")
        self.resize(720, 700)
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        form = QFormLayout(content)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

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
        self.music = self._path_row(form, "背景音乐：", "音频 (*.mp3 *.wav *.ogg *.flac *.m4a)", "选择背景音乐")
        self.sfx = self._path_row(form, "抽中音效：", "音频 (*.mp3 *.wav *.ogg *.flac *.m4a)", "选择抽中音效")

        self.music_volume = QSpinBox()
        self.music_volume.setRange(0, 100)
        self.music_volume.setSuffix("%")
        form.addRow("音乐音量：", self.music_volume)
        self.sfx_volume = QSpinBox()
        self.sfx_volume.setRange(0, 100)
        self.sfx_volume.setSuffix("%")
        form.addRow("音效音量：", self.sfx_volume)

        self.auto_duration = QDoubleSpinBox()
        self.auto_duration.setRange(0.0, 120.0)
        self.auto_duration.setSingleStep(0.1)
        self.auto_duration.setDecimals(1)
        self.auto_duration.setSuffix(" 秒")
        form.addRow("自动滚动时长（0 秒=直接揭晓，不可跳过）：", self.auto_duration)
        self.wheel_duration = QDoubleSpinBox()
        self.wheel_duration.setRange(0.2, 60.0)
        self.wheel_duration.setSingleStep(0.1)
        self.wheel_duration.setDecimals(1)
        self.wheel_duration.setSuffix(" 秒")
        form.addRow("转盘旋转时长：", self.wheel_duration)

        self.chinese_font = QLineEdit()
        form.addRow("中文字体：", self.chinese_font)
        self.english_font = QLineEdit()
        form.addRow("英文字体：", self.english_font)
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
        form.addRow("默认窗口宽度（会按屏幕缩小）：", self.win_w)
        self.win_h = QSpinBox()
        self.win_h.setRange(480, 2160)
        form.addRow("默认窗口高度（会按屏幕缩小）：", self.win_h)

        bundle_row = QHBoxLayout()
        exp = QPushButton("导出全套配置（含资源/名单/历史）…")
        exp.clicked.connect(self._export_bundle)
        imp = QPushButton("导入全套配置…")
        imp.clicked.connect(self._import_bundle)
        bundle_row.addWidget(exp)
        bundle_row.addWidget(imp)
        form.addRow("备份与迁移：", bundle_row)
        form.addRow(QLabel("默认背景 RGB(4, 5, 95)；中文字体默认思源宋体，英文默认 Lora。"))

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("保存")
        box.button(QDialogButtonBox.Cancel).setText("取消")
        box.accepted.connect(self._save)
        box.rejected.connect(self.reject)
        outer.addWidget(box)

        self._color = [4, 5, 95]
        self._load(self.storage.load_settings())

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
        self.chinese_font.setText(s.chinese_font)
        self.english_font.setText(s.english_font)
        self.title_size.setValue(s.title_font_size)
        self.title_bold.setChecked(s.title_bold)
        self.name_size.setValue(s.name_font_size)
        self.name_bold.setChecked(s.name_bold)
        self.win_w.setValue(s.window_width)
        self.win_h.setValue(s.window_height)

    def _update_color_ui(self) -> None:
        r, g, b = self._color
        self.color_btn.setText(f"  {r}, {g}, {b}  ")
        self.color_btn.setStyleSheet(
            f"background: rgb({r},{g},{b}); color: white; border: 1px solid #888; min-width: 120px;"
        )
        self.color_label.setText(f"RGB ({r}, {g}, {b})")

    def _pick_color(self) -> None:
        from PySide6.QtGui import QColor

        color = QColorDialog.getColor(QColor(*self._color), self, "选择背景颜色")
        if color.isValid():
            self._color = [color.red(), color.green(), color.blue()]
            self._update_color_ui()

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
                "chinese_font": self.chinese_font.text().strip() or "Noto Serif CJK SC",
                "english_font": self.english_font.text().strip() or "Lora",
                "title_font_size": self.title_size.value(),
                "title_bold": self.title_bold.isChecked(),
                "name_font_size": self.name_size.value(),
                "name_bold": self.name_bold.isChecked(),
                "window_width": self.win_w.value(),
                "window_height": self.win_h.value(),
            }
        )
        return AppSettings.from_dict(data)

    def _save(self) -> None:
        self.storage.save_settings(self.settings_from_form())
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
