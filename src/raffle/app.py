"""抽签助手：主窗口及逐轮抽签流程。"""

import secrets
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from time import monotonic

from PySide6.QtCore import (
    QLocale,
    QLibraryInfo,
    QStandardPaths,
    Qt,
    QTimer,
    QTranslator,
    QUrl,
)
from PySide6.QtGui import QFontDatabase, QImageReader, QPixmap, QShortcut
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .draw import draw, pools, split_groups
from .files import DEFAULTS, backup, restore, save_settings, settings_from
from .history import History
from .lists import ImportDialog, Lists
from .settings import Settings
from .stage import Background, Cards, Stage
from .storage import Store
from .widgets import Panel, ask, button, combo, guarded, line, number


APP_NAME = "抽签助手"
STYLE = """
QWidget#top, QWidget#dock, QWidget#rules, QWidget#scroll {background:transparent;border:0}
QWidget#top QPushButton, QWidget#dock QPushButton, QWidget#rules QComboBox,
QWidget#rules QSpinBox, QWidget#rules QCheckBox, QWidget#rules QLabel {
    color:white; font-size:15px; padding:7px 10px;
}
QWidget#top QPushButton, QWidget#dock QPushButton {
    background:rgba(8,10,73,105); border-radius:6px;border:1px solid rgba(255,255,255,48)
}
QWidget#rules QComboBox, QWidget#rules QSpinBox {
    background:#1b206c; border:1px solid #6166a2; border-radius:6px;
}
/* 使用列表绘制选项，避免原生菜单沿用按钮的白色文字。 */
QWidget#rules QComboBox {combobox-popup:0}
QWidget#rules QComboBox QAbstractItemView {
    color:#16194d; background:white; selection-background-color:#e2e6ff; selection-color:#16194d;
}
QWidget#rules QComboBox QAbstractItemView::item {min-height:32px; padding:0 6px}
QWidget#top QPushButton:hover, QWidget#dock QPushButton:hover {background:#363a85}
QWidget#dock QPushButton#primary {
    background:#ffdf9a; border:0; color:#131645; font-size:19px; font-weight:bold;
    border-radius:22px; padding:10px 38px;
}
QWidget#dock QPushButton#primary:hover {background:#ffedc2}
QWidget#top QPushButton:disabled, QWidget#dock QPushButton:disabled {color:#9598c2}
QWidget#top QPushButton:focus, QWidget#dock QPushButton:focus {border:1px solid #ffdf9a}
QLabel#detail {font-size:15px;color:#e3e6ff;padding:4px}
"""


def data_directory():
    path = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
    return Path(path) if path else Path.home() / ".raffle"


class MainWindow(QMainWindow):
    def __init__(self, folder=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.data_dir = Path(folder) if folder else data_directory()
        self.store = Store(self.data_dir / "raffle.db")
        try:
            self.settings = settings_from(
                (self.data_dir / "settings.json").read_text(encoding="utf8")
            )
        except (OSError, ValueError, TypeError):
            self.settings = DEFAULTS.copy()
        self.active = False
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.pause = QTimer(self)
        self.pause.setSingleShot(True)
        self.pause.timeout.connect(self.begin_round)
        self.music, self.effect = QMediaPlayer(self), QMediaPlayer(self)
        for player in (self.music, self.effect):
            player.setAudioOutput(QAudioOutput(player))
            player.errorOccurred.connect(
                lambda _, msg: self.detail.setText("音频播放失败：" + msg)
            )
        self.music.setLoops(QMediaPlayer.Infinite)
        self.build_ui()
        self.load_controls()
        self.apply_theme()
        self.fit_screen()
        if self.settings["fullscreen"]:
            self.toggle_fullscreen()

    def fit_screen(self):
        area = self.screen().availableGeometry()
        self.resize(min(1920, area.width() - 24), min(1080, area.height() - 64))
        self.move(area.center() - self.rect().center())

    def build_ui(self):
        self.background = Background()
        self.setCentralWidget(self.background)
        root = QVBoxLayout(self.background)
        root.setContentsMargins(16, 12, 16, 16)
        self.top = QWidget()
        self.top.setObjectName("top")
        self.full = button("全屏", self.toggle_fullscreen)
        self.actions = [
            button("导入名单", self.import_people),
            button("名单管理", lambda: Lists(self).exec()),
            button("历史与导出", lambda: History(self).exec()),
            button("设置", self.open_settings),
        ]
        self.top.setLayout(line(*self.actions, None, self.full))
        root.addWidget(self.top)
        self.stage = Stage()
        root.addWidget(self.stage, 1)
        self.detail = QLabel()
        self.detail.setTextFormat(Qt.PlainText)
        self.detail.setAlignment(Qt.AlignCenter)
        self.detail.setObjectName("detail")
        self.detail.setWordWrap(True)
        root.addWidget(self.detail)
        self.list_box = combo([])
        self.list_box.setMinimumContentsLength(8)
        self.mode = combo(["单人抽签", "多人抽签", "连续抽签", "按组抽签", "随机分组"])
        self.method = combo(["自动滚动", "手动停止", "转盘", "翻牌", "直接分组"])
        self.group_box = combo([])
        self.group_by = combo(["按组数", "按每组人数"])
        self.group_by.setMinimumContentsLength(6)
        self.count = number()
        self.rounds = number(3)
        self.count_label = QLabel("人数")
        self.round_label = QLabel("轮数")
        self.allow_repeat = QCheckBox("允许重复")
        self.rules = QWidget()
        self.rules.setObjectName("rules")
        self.rules.setLayout(
            line(
                None,
                self.list_box,
                self.mode,
                self.group_box,
                self.group_by,
                self.count_label,
                self.count,
                self.round_label,
                self.rounds,
                self.allow_repeat,
                self.method,
                None,
            )
        )
        scroll = QScrollArea()
        scroll.setObjectName("scroll")
        scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(self.rules)
        scroll.setFixedHeight(self.rules.sizeHint().height() + 24)
        root.addWidget(scroll)
        dock = QWidget()
        dock.setObjectName("dock")
        self.start_button = button("开始抽签", self.start_draw)
        self.start_button.setObjectName("primary")
        self.reset = button("重置候选池", self.reset_pool)
        self.redraw = button("重新抽签", lambda: self.start_draw(True))
        self.stop_series = button("本轮后结束", self.end_series)
        self.stop_series.hide()
        dock.setLayout(
            line(
                None, self.reset, self.start_button, self.redraw, self.stop_series, None
            )
        )
        root.addWidget(dock)
        self.setStyleSheet(STYLE)
        self.list_box.currentTextChanged.connect(self.refresh_people)
        self.mode.currentTextChanged.connect(self.mode_changed)
        self.group_box.currentIndexChanged.connect(self.status)
        self.count.valueChanged.connect(self.mode_changed)
        self.allow_repeat.toggled.connect(self.status)
        QShortcut("F11", self, activated=self.toggle_fullscreen)
        QShortcut(
            "Esc",
            self,
            activated=lambda: self.toggle_fullscreen() if self.isFullScreen() else None,
        )

    def load_controls(self):
        s = self.settings
        self.refresh_lists(s["roster"])
        self.count.setValue(s["count"])
        self.rounds.setValue(s["rounds"])
        self.allow_repeat.setChecked(s["repeat"])
        self.group_by.setCurrentText(s["group_by"])
        self.group_box.setCurrentIndex(max(0, self.group_box.findData(s["group"])))
        self.mode.setCurrentText(s["mode"])
        self.method.setCurrentText(s["method"])
        self.mode_changed()

    def save_controls(self):
        self.settings.update(
            roster=self.selected_list(),
            mode=self.mode.currentText(),
            method=self.method.currentText(),
            count=self.count.value(),
            rounds=self.rounds.value(),
            repeat=self.allow_repeat.isChecked(),
            group=self.group_box.currentData() or "",
            group_by=self.group_by.currentText(),
        )
        save_settings(self.data_dir, self.settings)

    def apply_theme(self):
        s = self.settings
        self.stage.title = s["title"]
        self.stage.size_limit = s["size"]
        self.stage.update()
        self.background.color = s["background"]
        self.background.pixmap = None
        if s["image"]:
            reader = QImageReader(str(self.data_dir / "assets" / s["image"]))
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid() and max(size.width(), size.height()) > 4096:
                reader.setScaledSize(size.scaled(4096, 4096, Qt.KeepAspectRatio))
            self.background.pixmap = QPixmap.fromImage(reader.read())
        self.background.update()
        for player, key, volume in (
            (self.music, "music", "volume"),
            (self.effect, "effect", "effect_volume"),
        ):
            player.stop()
            player.setSource(
                QUrl.fromLocalFile(str(self.data_dir / "assets" / s[key]))
                if s[key]
                else QUrl()
            )
            player.audioOutput().setVolume(s[volume] / 100)

    def selected_list(self):
        return self.list_box.currentText()

    def refresh_lists(self, name=""):
        selected = name or self.selected_list()
        names = self.store.list_names()
        if not names:
            fallback = "默认名单"
            while fallback in self.store.list_names(include_deleted=True):
                fallback += "（新）"
            self.store.ensure_list(fallback)
            names = [fallback]
        self.list_box.blockSignals(True)
        self.list_box.clear()
        self.list_box.addItems(names)
        self.list_box.setCurrentText(selected)
        self.list_box.blockSignals(False)
        self.refresh_people()

    def refresh_people(self):
        self.people = self.store.people(self.selected_list())
        self.group_box.blockSignals(True)
        self.group_box.clear()
        self.group_box.addItem("全部分组", "")
        for name in dict.fromkeys(
            p["group_name"] for p in self.people if p["group_name"]
        ):
            self.group_box.addItem(name, name)
        self.group_box.blockSignals(False)
        self.stage.show_text("准备开始" if self.people else "请导入名单")
        self.mode_changed()

    def mode_changed(self):
        mode = self.mode.currentText()
        grouped = mode == "按组抽签"
        split = mode == "随机分组"
        self.group_by.setVisible(split)
        self.group_box.setVisible(grouped)
        self.count.setVisible(mode != "单人抽签")
        self.count_label.setVisible(not split and mode != "单人抽签")
        self.count_label.setText(
            "每组" if grouped else "每轮" if mode == "连续抽签" else "人数"
        )
        self.rounds.setVisible(mode == "连续抽签")
        self.round_label.setVisible(mode == "连续抽签")
        self.allow_repeat.setVisible(not split)
        permitted = {"直接分组", "翻牌"} if split else {"自动滚动", "手动停止", "翻牌"}
        if mode == "单人抽签" or (mode == "连续抽签" and self.count.value() == 1):
            permitted.add("转盘")
        for i in range(self.method.count()):
            enabled = self.method.itemText(i) in permitted
            self.method.model().item(i).setEnabled(enabled)
            self.method.view().setRowHidden(i, not enabled)
        if self.method.currentText() not in permitted:
            self.method.setCurrentText("直接分组" if split else "自动滚动")
        self.status()

    def status(self):
        split = self.mode.currentText() == "随机分组"
        group = (
            self.group_box.currentData()
            if self.mode.currentText() == "按组抽签"
            else ""
        )
        entries = [p for p in self.people if not group or p["group_name"] == group]
        remaining = sum(not p["used"] for p in entries)
        available = (
            len(entries) if self.allow_repeat.isChecked() or split else remaining
        )
        text = f"共 {len(entries)} 人　可抽 {available} 人"
        if self.mode.currentText() == "按组抽签" and not group:
            text += f"　共 {self.group_box.count() - 1} 组"
        if not self.people:
            text = "可直接粘贴姓名，或从 Word、Excel 和文本文件导入"
        self.detail.setText(text)
        self.start_button.setText(
            "导入名单" if not self.people else "开始分组" if split else "开始抽签"
        )
        self.reset.setEnabled(not split and any(p["used"] for p in self.people))
        self.redraw.setVisible(not split)
        self.redraw.setEnabled(bool(self.people))

    def import_people(self):
        ImportDialog(self).exec()

    @guarded
    def open_settings(self):
        self.save_controls()
        Settings(self).exec()

    @guarded
    def transfer(self, importing):
        if not importing:
            path, _ = QFileDialog.getSaveFileName(
                self, "导出完整配置", "抽签助手.zip", "ZIP (*.zip)"
            )
            if path:
                backup(path, self.store, self.settings)
                QMessageBox.information(
                    self, "导出完成", "设置、名单、记录及媒体资源已打包。"
                )
            return
        path, _ = QFileDialog.getOpenFileName(self, "导入完整配置", "", "ZIP (*.zip)")
        if not path:
            return
        dest = self.data_dir / datetime.now().strftime("恢复前-%Y%m%d-%H%M%S-%f.zip")

        def confirm(names, count):
            if not ask(
                self,
                "确认覆盖本机数据",
                f"即将恢复 {len(names)} 套名单、{count} 条记录：\n"
                f"{'、'.join(names[:8])}\n当前数据将自动备份到：\n{dest}\n继续恢复？",
            ):
                return False
            backup(dest, self.store, self.settings)
            return True

        values = restore(path, self.store, confirm)
        if values:
            self.settings = values
            self.load_controls()
            self.apply_theme()
            return True

    @guarded
    def reset_pool(self):
        if ask(
            self,
            "重置候选池",
            "确认让本名单所有人重新参与？历史和累计次数保留，本次重置将写入日志。",
        ):
            self.store.record_draw(
                self.selected_list(),
                mode="重置候选池",
                settings={},
                candidates=self.people,
                winners=[],
            )
            self.refresh_people()

    def set_busy(self, busy):
        self.active = busy
        self.ending = False
        self.stop_series.setVisible(busy and self.total > 1)
        self.stop_series.setEnabled(True)
        self.stop_series.setText("本轮后结束")
        for control in [*self.actions, self.rules, self.reset, self.redraw]:
            control.setEnabled(not busy)
        self.start_button.setEnabled(not busy)
        if not busy:
            self.timer.stop()
            self.pause.stop()
            self.music.stop()
            self.people = self.store.people(self.selected_list())
            self.status()

    def end_series(self):
        if self.pause.isActive():
            self.set_busy(False)
        else:
            self.ending = True
            self.stop_series.setEnabled(False)
            self.stop_series.setText("本轮结束后停止")

    @guarded
    def start_draw(self, redraw=False):
        if self.active:
            if self.method.currentText() == "手动停止" and self.timer.isActive():
                self.finish_round()
            return
        if not self.people:
            self.import_people()
            return
        self.save_controls()
        mode = self.mode.currentText()
        if mode == "随机分组":
            self.make_groups()
            return
        self.n = 1 if mode == "单人抽签" else self.count.value()
        self.total = self.rounds.value() if mode == "连续抽签" else 1
        self.repeat = self.allow_repeat.isChecked()
        self.group = self.group_box.currentData() if mode == "按组抽签" else ""
        self.turn = 1
        self.task = secrets.token_hex(8)
        self.again = redraw
        if redraw and not ask(
            self,
            "确认重新抽签",
            "本次重抽将另记一条结果，原结果和累计次数保留。不重复时仍从剩余人员中抽取。继续？",
        ):
            return
        self.groups = pools(
            self.people,
            repeat=self.repeat,
            grouped=mode == "按组抽签",
            group=self.group,
            count=self.n,
            rounds=self.total,
        )
        self.set_busy(True)
        if self.settings["music"]:
            self.music.play()
        self.begin_round()

    def begin_round(self):
        self.candidates = [p for group in self.groups.values() for p in group]
        self.stop_series.setText("本轮后结束")
        self.cards = None
        method = self.method.currentText()
        self.start_button.setText("抽签中…")
        self.detail.setText(
            f"第 {self.turn} / {self.total} 轮　候选 {len(self.candidates)} 人"
        )
        if method == "翻牌":
            self.cards = Cards(self, self.groups, self.n, self.repeat)
            if not self.cards.exec():
                self.cards.deleteLater()
                self.set_busy(False)
                return
            self.winners = self.cards.winners
        else:
            self.winners = [
                p
                for group in self.groups.values()
                for p in draw(group, self.n, allow_repeat=self.repeat).winners
            ]
        self.duration = self.settings["wheel" if method == "转盘" else "duration"]
        self.started = monotonic()
        self.next_change = self.started
        self.cursor = 0
        if method == "手动停止":
            self.start_button.setText("停止并揭晓")
            self.start_button.setEnabled(True)
        if method == "转盘":
            self.stage.make_wheel(self.candidates)
            self.stage.text = ""
            self.target = 1800 - self.candidates.index(self.winners[0]) * 360 / len(
                self.candidates
            )
        if method == "翻牌" or (not self.duration and method != "手动停止"):
            self.finish_round()
        else:
            self.timer.start(16)
            self.tick()

    def tick(self):
        now = monotonic()
        method = self.method.currentText()
        fraction = 0 if method == "手动停止" else (now - self.started) / self.duration
        if fraction >= 1:
            self.finish_round()
        elif method == "转盘":
            self.stage.angle = self.target * (1 - (1 - fraction) ** 3)
            self.stage.update()
        elif now >= self.next_change:
            index = (
                secrets.randbelow(len(self.candidates))
                if self.settings["shuffle"]
                else self.cursor % len(self.candidates)
            )
            self.stage.show_text(self.candidates[index]["name"])
            self.cursor += 1
            self.next_change = now + self.settings["speed"] / 1000 * (
                1 + 5 * fraction**4
            )

    def finish_round(self):
        self.timer.stop()
        self.start_button.setEnabled(False)
        mode = self.mode.currentText()
        method = self.method.currentText()
        opts = {
            "task": self.task,
            "round": self.turn,
            "rounds": self.total,
            "count": self.n,
            "allow_repeat": self.repeat,
            "display": method,
            "redraw": self.again,
            "group": self.group,
            "groups": [p["group_name"] or "" for p in self.winners],
        }
        try:
            self.store.record_draw(
                self.selected_list(),
                mode=mode,
                settings=opts,
                candidates=self.candidates,
                winners=self.winners,
            )
        except (ValueError, sqlite3.Error) as exc:
            self.set_busy(False)
            QMessageBox.warning(self, "结果未保存", str(exc))
            return
        if self.settings["effect"]:
            self.effect.stop()
            self.effect.play()
        names = [
            f"{p['group_name']}：{p['name']}" if mode == "按组抽签" else p["name"]
            for p in self.winners
        ]
        text = "　·　".join(names)
        long_result = len(text) > 160
        if long_result:
            text = f"本轮抽中 {len(names)} 人"
        if method == "转盘":
            self.stage.angle = self.target
            self.stage.text = text
            self.stage.update()
        else:
            self.stage.show_text(text)
        if self.cards:
            self.cards.reveal(self.settings["all_cards"])
            self.cards.deleteLater()
        if long_result:
            dialog = Panel(self, "本轮抽签结果")
            area = QScrollArea()
            area.setWidgetResizable(True)
            label = QLabel("\n".join(names))
            label.setTextFormat(Qt.PlainText)
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            label.setStyleSheet("font-size:24px")
            area.setWidget(label)
            dialog.root.addWidget(area)
            dialog.root.addWidget(button("完成", dialog.accept))
            dialog.exec()
        if self.turn < self.total and not self.ending:
            if not self.repeat:
                used = {p["id"] for p in self.winners}
                self.groups = {
                    k: [p for p in entries if p["id"] not in used]
                    for k, entries in self.groups.items()
                }
            self.turn += 1
            self.start_button.setText("下一轮…")
            self.stop_series.setText("结束连续抽签")
            self.pause.start(1100)
        else:
            self.set_busy(False)
            if self.total > 1:
                self.detail.setText(f"已完成 {self.turn} 轮，可在历史中查看每轮结果")

    def make_groups(self):
        name = self.selected_list()
        self.store.list_id(name, edit=True)
        if any(p["group_name"] for p in self.people) and not ask(
            self, "重新分组", "将重新分配所有成员的组别，并保留本次分组记录。继续？"
        ):
            return
        key = "people_per_group" if self.group_by.currentIndex() else "group_count"
        groups = split_groups(self.people, **{key: self.count.value()})
        assigned = [
            dict(p, group_name=f"第 {i} 组") for i, g in enumerate(groups, 1) for p in g
        ]
        self.store.record_draw(
            name,
            mode="随机分组",
            candidates=self.people,
            winners=assigned,
            settings={
                key: self.count.value(),
                "display": self.method.currentText(),
                "groups": [p["group_name"] for p in assigned],
            },
        )
        self.refresh_people()
        self.stage.show_text(f"已分为 {len(groups)} 组")
        dialog = Panel(self, "分组结果已保存至当前名单")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        scroll.setWidget(content)
        dialog.root.addWidget(scroll)
        labels = []
        for i, group in enumerate(groups, 1):
            label = QLabel("、".join(p["name"] for p in group))
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            label.setVisible(self.method.currentText() != "翻牌")
            labels.append(label)
            layout.addLayout(line(button(f"第 {i} 组", label.show), label))
        dialog.root.addLayout(
            line(
                button("全部揭晓", lambda: [label.show() for label in labels]),
                None,
                button("完成", dialog.accept),
            )
        )
        dialog.exec()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.full.setText("全屏")
        else:
            self.showFullScreen()
            self.full.setText("退出全屏")

    def closeEvent(self, event):
        if self.active:
            event.ignore()
            self.detail.setText("抽签进行中，请在揭晓后关闭窗口。")
            return
        self.save_controls()
        self.effect.stop()
        self.store.close()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    QLocale.setDefault(QLocale(QLocale.Chinese, QLocale.China))
    translator = QTranslator()
    translator.load("qtbase_zh_CN", QLibraryInfo.path(QLibraryInfo.TranslationsPath))
    app.installTranslator(translator)
    for font in Path(__file__).with_name("fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(font))
    window = MainWindow()
    window.show()
    return app.exec()
