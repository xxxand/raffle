from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QEvent, QTimer, Qt, QUrl
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__
from ..draw import (
    DISPLAY_LABELS,
    MODE_LABELS,
    RULE_LABELS,
    DrawError,
    display_compatible,
    draw_members,
    random_groups,
)
from ..models import AppSettings, Roster
from ..scale import get_ui_scale, px
from ..storage import Storage
from .history_dialog import HistoryDialog, StatsDialog
from .import_dialog import ImportDialog
from .roster_dialogs import RosterManagerDialog, TrashDialog
from .safe_combo import SafeComboBox
from .settings_dialog import SettingsDialog
from .theme import STAGE_MUTED, STAGE_TEXT
from .widgets import (
    CardsWidget,
    ResultLabel,
    ResultsView,
    RollWidget,
    StageWidget,
    WheelWidget,
    load_settings_fonts,
)


class AudioHelper:
    """本地音频播放；没有可用后端或文件时静默失败，不影响抽签。"""

    def __init__(self):
        self._music = None
        self._sfx = None
        self._backends_ok = True
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer  # noqa: F401
        except Exception:  # noqa: BLE001
            self._backends_ok = False

    def apply(self, settings: AppSettings) -> None:
        if not self._backends_ok:
            return
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

            if settings.music and Path(settings.music).exists():
                if self._music is None:
                    self._music = QMediaPlayer()
                    self._music_out = QAudioOutput()
                    self._music.setAudioOutput(self._music_out)
                self._music.stop()
                self._music.setSource(QUrl.fromLocalFile(settings.music))
                self._music_out.setVolume(settings.music_volume / 100.0)
                self._music.setLoops(QMediaPlayer.Loops.Infinite)
                self._music.play()
            elif self._music is not None:
                self._music.stop()
        except Exception:
            logging.getLogger(__name__).debug("背景音乐播放失败", exc_info=True)

    def play_sfx(self, settings: AppSettings) -> None:
        if not self._backends_ok or not settings.sfx:
            return
        if not Path(settings.sfx).exists():
            return
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

            if self._sfx is None:
                self._sfx = QMediaPlayer()
                self._sfx_out = QAudioOutput()
                self._sfx.setAudioOutput(self._sfx_out)
            self._sfx.stop()
            self._sfx.setSource(QUrl.fromLocalFile(settings.sfx))
            self._sfx_out.setVolume(settings.sfx_volume / 100.0)
            self._sfx.play()
        except Exception:
            logging.getLogger(__name__).debug("音效播放失败", exc_info=True)


class MainWindow(QMainWindow):
    def __init__(self, storage: Storage | None = None):
        super().__init__()
        self.storage = storage or Storage()
        self.settings = self.storage.load_settings()
        self.audio = AudioHelper()
        self.session_used: set[str] = set()
        self.session_key: tuple | None = None
        self.session_active = False
        self.pending: dict | None = None
        self.current_results: list[dict] = []
        self.last_draw_id: int | None = None
        self.is_animating = False
        self._was_maximized = False
        self._roster_cache: Roster | None = None
        self._cards_widget: CardsWidget | None = None
        self._cards_done = False

        self.setWindowTitle(APP_NAME)
        self._build_menu()
        self._build_ui()
        self._apply_window_geometry()
        self._apply_settings()
        self._reload_rosters()
        self.primary_actions.currentWidget().setFocus()

    # ---------------- UI ----------------
    def _build_ui(self) -> None:
        central = QWidget(self)
        self._layout = QVBoxLayout(central)
        self._layout.setContentsMargins(px(20), px(10), px(20), px(12))
        self._layout.setSpacing(px(10))

        self.toolbar = QWidget()
        toolbar = QHBoxLayout(self.toolbar)
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(px(6))
        brand = QLabel(APP_NAME)
        brand.setProperty("role", "heading")
        toolbar.addWidget(brand)
        toolbar.addStretch(1)
        for text, slot in (("名单管理", self._open_roster_manager), ("抽签记录", self._open_history)):
            button = QPushButton(text)
            button.setProperty("role", "quiet")
            button.clicked.connect(slot)
            toolbar.addWidget(button)
        self.fullscreen_btn = QPushButton("全屏投影")
        self.fullscreen_btn.setProperty("role", "quiet")
        self.fullscreen_btn.setToolTip("F11 切换全屏")
        self.fullscreen_btn.clicked.connect(self.toggle_fullscreen)
        toolbar.addWidget(self.fullscreen_btn)
        more_btn = QPushButton("更多")
        more_btn.setMenu(self._menu)
        more_btn.setAccessibleName("更多操作")
        toolbar.addWidget(more_btn)
        self._layout.addWidget(self.toolbar)

        self.stage = StageWidget(self.settings, central)
        self.exit_projection_btn = QPushButton("退出全屏")
        self.exit_projection_btn.setProperty("role", "onStage")
        self.exit_projection_btn.setToolTip("Esc 或 F11 退出全屏")
        self.exit_projection_btn.clicked.connect(self.toggle_fullscreen)
        self.exit_projection_btn.hide()
        self.stage.header.addWidget(self.exit_projection_btn, alignment=Qt.AlignRight)

        self.primary_actions = QStackedWidget()
        self.start_btn = QPushButton("开始抽签")
        self.start_btn.clicked.connect(self.start_draw)
        self.stop_btn = QPushButton("停止并揭晓")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_manual)
        self.import_btn = QPushButton("导入名单")
        self.import_btn.clicked.connect(self._import_roster)
        for button in (self.start_btn, self.stop_btn, self.import_btn):
            button.setProperty("role", "primaryDraw")
            button.setMinimumWidth(px(160))
            self.primary_actions.addWidget(button)
        self.stage.actions.addWidget(self.primary_actions, alignment=Qt.AlignHCenter)

        self.reveal_btn = QPushButton("展示所有牌")
        self.reveal_btn.setProperty("role", "onStage")
        self.reveal_btn.setEnabled(False)
        self.reveal_btn.hide()
        self.reveal_btn.clicked.connect(self.reveal_all_cards)
        self.stage.actions.addWidget(self.reveal_btn, alignment=Qt.AlignHCenter)
        self._layout.addWidget(self.stage, 1)

        self.controls = QWidget()
        panel_layout = QVBoxLayout(self.controls)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(px(8))

        quick = QHBoxLayout()
        quick.setSpacing(px(8))
        roster_label = QLabel("名单")
        self.roster_combo = SafeComboBox()
        self.roster_combo.setMinimumContentsLength(10)
        self.roster_combo.setSizeAdjustPolicy(SafeComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.roster_combo.currentIndexChanged.connect(self._on_roster_changed)
        roster_label.setBuddy(self.roster_combo)
        quick.addWidget(roster_label)
        quick.addWidget(self.roster_combo, 3)

        mode_label = QLabel("模式")
        self.mode_combo = SafeComboBox()
        for key, label in MODE_LABELS.items():
            self.mode_combo.addItem(label, key)
        self.mode_combo.currentIndexChanged.connect(self._on_option_changed)
        mode_label.setBuddy(self.mode_combo)
        quick.addSpacing(px(4))
        quick.addWidget(mode_label)
        quick.addWidget(self.mode_combo, 2)

        self.status_label = QLabel()
        self.status_label.setProperty("role", "muted")
        quick.addWidget(self.status_label)
        self.options_btn = QPushButton("抽签设置 ▸")
        self.options_btn.setCheckable(True)
        self.options_btn.toggled.connect(self._toggle_options)
        quick.addWidget(self.options_btn)
        panel_layout.addLayout(quick)

        self.options = QFrame()
        options = QGridLayout(self.options)
        options.setContentsMargins(0, 0, 0, 0)
        options.setHorizontalSpacing(px(8))
        options.setVerticalSpacing(px(8))
        options.setColumnStretch(1, 1)
        options.setColumnStretch(3, 1)

        self.rule_combo = SafeComboBox()
        for key, label in RULE_LABELS.items():
            self.rule_combo.addItem(label, key)
        self.rule_combo.setCurrentIndex(1)
        self.rule_combo.currentIndexChanged.connect(self._on_option_changed)
        self.display_combo = SafeComboBox()
        self.display_combo.currentIndexChanged.connect(self._on_option_changed)
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 99999)
        self.count_spin.setValue(1)
        self.count_spin.valueChanged.connect(self._on_option_changed)
        self.group_combo = SafeComboBox()
        self.group_combo.setMinimumContentsLength(7)
        self.group_combo.setSizeAdjustPolicy(SafeComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.group_combo.currentIndexChanged.connect(self._on_option_changed)
        self.group_size_spin = QSpinBox()
        self.group_size_spin.setRange(0, 9999)
        self.group_size_spin.setSpecialValueText("按组数")
        self.group_size_spin.valueChanged.connect(self._on_option_changed)
        self.rule_label = QLabel("规则")
        self.count_label = QLabel("抽取人数")
        self.group_label = QLabel("候选分组")
        self.group_size_label = QLabel("每组人数")
        for label, field, row, col in (
            (self.rule_label, self.rule_combo, 0, 0),
            (QLabel("展示方式"), self.display_combo, 0, 2),
            (self.count_label, self.count_spin, 1, 0),
            (self.group_label, self.group_combo, 1, 2),
            (self.group_size_label, self.group_size_spin, 1, 2),
        ):
            label.setBuddy(field)
            options.addWidget(label, row, col)
            options.addWidget(field, row, col + 1)
        self.options.hide()
        panel_layout.addWidget(self.options)

        self._layout.addWidget(self.controls)
        self.setCentralWidget(central)

    def _toggle_options(self, expanded: bool) -> None:
        self.options_btn.setText("抽签设置 ▾" if expanded else "抽签设置 ▸")
        self.options.setVisible(expanded)

    def _build_menu(self) -> None:
        self._menu = QMenu(self)
        self._menu.addAction("导入名单…", self._import_roster)
        self._menu.addAction("抽签统计…", self._open_stats)
        self._menu.addAction("回收站…", lambda: TrashDialog(self.storage, self).exec())
        self._menu.addSeparator()
        self._menu.addAction("开始新一轮（清空已抽名单）", self._new_round)
        self._menu.addAction("重新抽签…", self.redraw_draw)
        self._menu.addSeparator()
        self._menu.addAction("设置…", self._open_settings)
        self._menu.addAction("公平性与使用说明", self._show_help)
        self._menu.addAction("关于", self._show_about)
        self._menu.addSeparator()
        self._menu.addAction("退出", self.close)
        for text, shortcut, slot in (
            ("舞台主操作", "Ctrl+Return", self._activate_primary),
            ("切换全屏", "F11", self.toggle_fullscreen),
        ):
            action = QAction(text, self)
            action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(slot)
            self.addAction(action)

    def _activate_primary(self) -> None:
        self.primary_actions.currentWidget().click()

    # ---------------- window ----------------
    def _target_geometry(self) -> tuple[int, int, int, int]:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return 100, 100, 1280, 800
        avail = screen.availableGeometry()
        scale = get_ui_scale()
        width = min(round(self.settings.window_width * scale), 1920, avail.width())
        height = min(round(self.settings.window_height * scale), 1080, avail.height())
        width = max(min(width, avail.width()), min(round(800 * scale), avail.width()))
        height = max(min(height, avail.height()), min(round(560 * scale), avail.height()))
        x = avail.x() + (avail.width() - width) // 2
        y = avail.y() + (avail.height() - height) // 2
        return x, y, width, height

    def _apply_window_geometry(self) -> None:
        x, y, w, h = self._target_geometry()
        self.setGeometry(x, y, w, h)

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            move_focus = self.exit_projection_btn.hasFocus()
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
            if move_focus:
                self.fullscreen_btn.setFocus()
        else:
            move_focus = self.fullscreen_btn.hasFocus()
            self._was_maximized = self.isMaximized()
            self.showFullScreen()
            if move_focus:
                self.exit_projection_btn.setFocus()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            fullscreen = self.isFullScreen()
            self.toolbar.setVisible(not fullscreen)
            self.controls.setVisible(not fullscreen)
            self.exit_projection_btn.setVisible(fullscreen)
            self.stage.set_projection(fullscreen)
            margins = (0, 0, 0, 0) if fullscreen else (px(20), px(10), px(20), px(12))
            self._layout.setContentsMargins(*margins)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape and self.isFullScreen():
            self.toggle_fullscreen()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        self.pending = None
        self.audio.apply(AppSettings(music=None))
        self.storage.close()
        super().closeEvent(event)

    # ---------------- settings & audio ----------------
    def _apply_settings(self) -> None:
        load_settings_fonts(self.settings)
        self.stage.update_settings(self.settings)
        self.audio.apply(self.settings)
        self._set_title()

    def _open_settings(self) -> None:
        if self.is_animating:
            QMessageBox.information(self, "请稍候", "当前抽签尚未结束。")
            return
        dlg = SettingsDialog(self.storage, self)
        accepted = dlg.exec() == SettingsDialog.Accepted
        dlg.deleteLater()
        if accepted:
            self.settings = self.storage.load_settings()
            self._apply_settings()
            self._reload_rosters(select_id=self._current_roster_id())

    def _set_title(self) -> None:
        self.setWindowTitle(APP_NAME if self.settings.title == "抽签助手" else f"{self.settings.title} - {APP_NAME}")

    def _show_help(self) -> None:
        QMessageBox.information(
            self,
            "公平性与使用说明",
            "• 所有抽取均使用操作系统安全随机源均匀抽样，不设权重、不设后门。\n"
            "• 名单中重复出现同一个名字，会被视为多个独立项目。\n"
            "• 自动滚动期间不能跳过；0 秒表示直接揭晓。\n"
            "• 转盘仅用于每次抽 1 人的模式（单人抽签、连续抽签、分组抽签）。\n"
            "• 不重复抽签会在当前一轮中排除已抽中的人；点击“重新抽签”或切换条件会开启新一轮，并保留旧记录。\n"
            "• 每次结果自动写入本地日志，可在“抽签记录”中查看与导出。\n"
            "• 名单上锁后可照常抽签和导出；忘记密码无法绕过，只能从备份恢复或删除重建。\n"
            "• Ctrl+Enter 执行舞台上的主操作。按 F11 切换全屏，也可按 Esc 退出全屏。",
        )

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "关于",
            f"{APP_NAME} {__version__}\n\n离线、公平、可回溯的抽签工具。\n数据仅保存在本机。",
        )

    def _show_ready(self, subtitle: str = "") -> None:
        roster = self._roster_cache
        ready = bool(roster and roster.members)
        if ready and not subtitle:
            population = self._candidate_pool(roster, self.mode_combo.currentData())
            subtitle = f"{len(population)} 位候选人"
        elif not ready and not subtitle:
            subtitle = "导入成员名单后即可开始抽签" if roster is None else "这个名单还没有成员"

        intro = QWidget()
        layout = QVBoxLayout(intro)
        layout.setContentsMargins(0, 0, 0, px(10))
        layout.setSpacing(px(6))
        layout.setAlignment(Qt.AlignBottom)
        for text, size, color, weight in (
            (roster.name if roster else "还没有名单", 46, STAGE_TEXT, 700),
            (subtitle, 16, STAGE_MUTED, 400),
        ):
            label = QLabel(text)
            label.setAlignment(Qt.AlignCenter)
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            label.setStyleSheet(
                f"background: transparent; color: {color}; font-size: {px(size)}px; font-weight: {weight};"
            )
            layout.addWidget(label)
        self.stage.set_content(intro)
        self._show_primary(self.start_btn if ready else self.import_btn)

    def _show_primary(self, button: QPushButton) -> None:
        had_focus = self.primary_actions.currentWidget().hasFocus()
        self.primary_actions.setCurrentWidget(button)
        if had_focus:
            button.setFocus()

    # ---------------- roster ----------------
    def _reload_rosters(self, select_id: int | None = None) -> None:
        if select_id is None:
            select_id = self._current_roster_id()
        self.roster_combo.blockSignals(True)
        self.roster_combo.clear()
        rosters = self.storage.list_rosters()
        for r in rosters:
            lock = " 🔒" if r.locked else ""
            self.roster_combo.addItem(f"{r.name}（{r.member_count} 人）{lock}", r.id)
        if not rosters:
            self.roster_combo.addItem("暂无名单", None)
        if select_id is not None:
            idx = self.roster_combo.findData(select_id)
            if idx >= 0:
                self.roster_combo.setCurrentIndex(idx)
        self.roster_combo.blockSignals(False)
        self._on_roster_changed()

    def _current_roster_id(self) -> int | None:
        data = self.roster_combo.currentData()
        return int(data) if data is not None else None

    def _current_roster(self) -> Roster | None:
        rid = self._current_roster_id()
        if rid is None:
            return None
        return self.storage.get_roster(rid)

    def _on_roster_changed(self) -> None:
        roster = self._current_roster()
        self._roster_cache = roster
        self._reset_session()
        self._reset_stage_widget()
        self._reload_groups(roster)
        self._update_option_state()
        self._show_ready()
        self._update_status()

    def _reload_groups(self, roster: Roster | None) -> None:
        self.group_combo.blockSignals(True)
        self.group_combo.clear()
        if roster:
            for g in roster.groups:
                self.group_combo.addItem(f"{g.name}（{sum(1 for m in roster.members if m.group_id == g.id)} 人）", g.id)
        self.group_combo.blockSignals(False)

    def _reset_session(self) -> None:
        self.session_used = set()
        self.session_key = None
        self.session_active = False

    def _new_round(self) -> None:
        if self.is_animating:
            QMessageBox.information(self, "请稍候", "当前动画尚未结束。")
            return
        self._reset_session()
        self._reset_stage_widget()
        self._update_option_state()
        self._show_ready("新一轮已开始，所有候选人重新参与抽签")
        self._update_status()

    def _reset_stage_widget(self) -> None:
        self.is_animating = False
        self.pending = None
        self._cards_widget = None
        self._cards_done = False
        self.current_results = []
        self.stop_btn.setEnabled(False)
        self.reveal_btn.setEnabled(False)
        self.reveal_btn.hide()

    def _open_roster_manager(self) -> None:
        if self.is_animating:
            QMessageBox.information(self, "请稍候", "当前动画尚未结束。")
            return
        dlg = RosterManagerDialog(self.storage, self)
        dlg.exec()
        self._reload_rosters(select_id=self._current_roster_id())

    def _import_roster(self) -> None:
        if self.is_animating:
            QMessageBox.information(self, "请稍候", "当前动画尚未结束。")
            return
        imported_id: dict[str, int | None] = {"id": None}
        dlg = ImportDialog(self.storage, self)
        dlg.imported.connect(lambda rid: imported_id.__setitem__("id", rid))
        if dlg.exec() == ImportDialog.Accepted:
            self._reload_rosters(select_id=imported_id["id"])

    def _open_history(self) -> None:
        HistoryDialog(self.storage, self).exec()

    def _open_stats(self) -> None:
        StatsDialog(self.storage, self).exec()

    # ---------------- options ----------------
    def _effective_count(self) -> int:
        mode = self.mode_combo.currentData()
        if mode == "single":
            return 1
        if mode == "random_groups":
            return self.count_spin.value()
        return self.count_spin.value()

    def _on_option_changed(self) -> None:
        if self.is_animating:
            return
        self._reset_session()
        self._reset_stage_widget()
        self._update_option_state()
        self._show_ready()
        self._update_status()

    def _update_option_state(self, allow_display_change: bool = True) -> None:
        mode = self.mode_combo.currentData()
        count = self._effective_count()
        is_single = mode == "single"
        by_size = mode == "random_groups" and self.group_size_spin.value() > 0
        self.count_spin.setEnabled(not is_single and not by_size)
        self.count_label.setText("组数" if mode == "random_groups" else "抽取人数")
        self.count_label.setVisible(not is_single)
        self.count_spin.setVisible(not is_single)
        self.group_label.setVisible(mode == "group")
        self.group_combo.setVisible(mode == "group")
        self.group_size_label.setVisible(mode == "random_groups")
        self.group_size_spin.setVisible(mode == "random_groups")
        self.rule_label.setVisible(mode != "random_groups")
        self.rule_combo.setVisible(mode != "random_groups")
        self.rule_combo.setEnabled(mode != "random_groups")
        self.group_combo.setEnabled(mode == "group")
        self.group_size_spin.setEnabled(mode == "random_groups")
        if mode == "random_groups":
            action = "再次分组" if self.current_results else "随机分组"
        elif self.session_active:
            action = "继续抽签"
        elif self.current_results:
            action = "再抽一次"
        else:
            action = "开始抽签"
        self.start_btn.setText(action)
        # 重建展示方式选项，过滤不兼容项
        current = self.display_combo.currentData()
        if allow_display_change:
            self.display_combo.blockSignals(True)
            self.display_combo.clear()
            chosen_idx = 0
            for key, label in DISPLAY_LABELS.items():
                if not display_compatible(mode, key, count):
                    continue
                self.display_combo.addItem(label, key)
                if key == current:
                    chosen_idx = self.display_combo.count() - 1
            self.display_combo.setCurrentIndex(chosen_idx)
            self.display_combo.blockSignals(False)

    def _update_status(self) -> None:
        mode = self.mode_combo.currentData()
        rule = self.rule_combo.currentData()
        text = f"本轮已抽 {len(self.session_used)} 人" if self._roster_cache and rule == "norepeat" and mode != "random_groups" else ""
        self.status_label.setText(text)
        self.status_label.setVisible(bool(text))
        display = self.display_combo.currentText()
        self.options_btn.setToolTip(display if mode == "random_groups" else f"{self.rule_combo.currentText()}，{display}")

    # ---------------- draw logic ----------------
    def _candidate_pool(self, roster: Roster, mode: str) -> list:
        members = list(roster.members)
        if mode == "group":
            gid = self.group_combo.currentData()
            members = [m for m in members if m.group_id == gid]
        return members

    def _session_identity(self, roster: Roster, mode: str) -> tuple:
        return (
            roster.id,
            mode,
            self.rule_combo.currentData(),
            self.group_combo.currentData() if mode == "group" else None,
        )

    def _check_ready(self) -> Roster | None:
        roster = self._current_roster()
        if not roster:
            QMessageBox.information(self, "暂无名单", "请先导入名单。")
            return None
        if not roster.members:
            QMessageBox.information(self, "名单为空", "当前名单没有成员，请先导入或编辑名单。")
            return None
        return roster

    def _make_results_from_members(self, picked: list) -> list[dict]:
        return [{"name": m.name, "group": m.group_name} for m in picked]

    def _compute_draw(self, pending: dict) -> list[dict]:
        if pending["mode"] == "random_groups":
            groups = random_groups(
                pending["population"],
                group_count=pending["group_count"],
                per_group=pending["per_group"],
            )
            pending["groups"] = groups
            return [
                {"name": name, "group": g["name"]}
                for g in groups
                for name in g["members"]
            ]
        picked = draw_members(
            pending["population"],
            pending["count"],
            allow_repeat=pending["rule"] == "repeat",
            excluded_names=self.session_used if pending["rule"] == "norepeat" else None,
        )
        return self._make_results_from_members(picked)

    def start_draw(self) -> None:
        if self.is_animating:
            return
        roster = self._check_ready()
        if not roster:
            return
        mode = self.mode_combo.currentData()
        rule = self.rule_combo.currentData() if mode != "random_groups" else "norepeat"
        display = self.display_combo.currentData() or "auto"
        count = 1 if mode == "single" else self.count_spin.value()
        if mode == "random_groups":
            count = self.count_spin.value()
        # 会话身份变化时开新一轮
        key = self._session_identity(roster, mode)
        if self.session_key != key:
            self.session_used = set()
            self.session_key = key
        if mode == "random_groups":
            population = list(roster.members)
            if not population:
                QMessageBox.information(self, "名单为空", "当前名单没有成员。")
                return
            group_size = self.group_size_spin.value()
            group_count = None if group_size > 0 else max(1, count)
            if group_count is not None and group_count > len(population):
                QMessageBox.warning(self, "组数过多", f"名单只有 {len(population)} 人，无法分成 {group_count} 组。")
                return
            pending = {
                "roster": roster, "mode": mode, "rule": rule, "display": display,
                "population": population, "count": count,
                "group_count": group_count, "per_group": group_size or None,
            }
            self._start_animation(pending)
            return

        population = self._candidate_pool(roster, mode)
        if not population:
            QMessageBox.information(self, "没有候选人", "当前选择的分组没有成员，请检查分组设置或名单。")
            return
        if not display_compatible(mode, display, count):
            QMessageBox.warning(self, "展示方式不兼容", "当前展示方式不适用于该模式或抽取人数，请切换展示方式。")
            return
        if rule == "norepeat":
            available = [m for m in population if m.name not in self.session_used]
        else:
            available = population
        if count > len(available):
            QMessageBox.warning(
                self,
                "候选人不足",
                f"需要抽取 {count} 人，但当前可用候选人仅剩 {len(available)} 人。\n"
                "不重复模式下可在「更多」中选择「开始新一轮」重置本轮。",
            )
            return
        pending = {
            "roster": roster, "mode": mode, "rule": rule, "display": display,
            "population": population, "count": count, "available": available,
        }
        self._start_animation(pending)

    def _start_animation(self, pending: dict) -> None:
        self.pending = pending
        self.current_results = []
        self.last_draw_id = None
        self._cards_widget = None
        self._cards_done = False
        display = pending["display"]
        mode = pending["mode"]
        self._set_busy(True, manual=display == "manual")

        if display == "cards":
            # 翻牌通过用户选牌得到结果，候选在洗牌前确定
            names = [member.name for member in pending["available"]]
            self.is_animating = True
            widget = CardsWidget(self.settings)
            self._cards_widget = widget
            widget.finished.connect(self._on_cards_finished)
            self.stage.set_content(widget, expanded=True)
            widget.start(names, pending["count"])
            return

        if display == "wheel":
            # 转盘每次只抽 1 人；此时 count 必为 1
            try:
                picked = draw_members(
                    pending["population"],
                    1,
                    allow_repeat=pending["rule"] == "repeat",
                    excluded_names=self.session_used if pending["rule"] == "norepeat" else None,
                )
            except DrawError as exc:
                self._set_busy(False)
                QMessageBox.warning(self, "无法抽取", str(exc))
                return
            results = self._make_results_from_members(picked)
            pending["precomputed"] = results
            available = pending["available"]
            names = [member.name for member in available]
            # 使用对象身份定位索引，避免同名重复项定位错误
            idx = next(i for i, member in enumerate(available) if member is picked[0])
            widget = WheelWidget(self.settings)
            widget.finished.connect(lambda w=widget, p=pending: self._finish_draw(p))
            self.stage.set_content(widget, "转盘旋转中", expanded=True)
            widget.start_spin(names, idx, int(self.settings.wheel_duration * 1000))
            self.is_animating = True
            return

        # 自动 / 手动 / 随机分组
        if display == "auto" or mode == "random_groups":
            try:
                results = self._compute_draw(pending)
            except DrawError as exc:
                self._set_busy(False)
                QMessageBox.warning(self, "无法抽取", str(exc))
                return
            pending["precomputed"] = results
        # 滚动显示用姓名池
        if mode == "random_groups":
            roll_names = [m.name for m in pending["population"]]
        else:
            roll_names = [member.name for member in pending["available"]]
        widget = RollWidget(self.settings)
        widget.apply_font(self.settings.name_font_size)
        self.stage.set_content(widget, "正在分组" if mode == "random_groups" else "正在抽签")
        if mode == "random_groups":
            # 随机分组没有“手动停止”的语义，按自动滚动时长动画后直接展示
            duration_ms = int(self.settings.auto_duration * 1000)
            self.is_animating = True
            if display == "manual":
                widget.start_rolling(roll_names, 0, manual=True)
            else:
                widget.finished.connect(lambda p=pending: self._finish_draw(p))
                widget.start_rolling(roll_names, duration_ms, manual=False)
        elif display == "manual":
            self.is_animating = True
            widget.start_rolling(roll_names, 0, manual=True)
        else:
            duration_ms = int(self.settings.auto_duration * 1000)
            self.is_animating = True
            if duration_ms == 0:
                # 直接揭晓，不经过滚动
                QTimer.singleShot(0, lambda p=pending: self._finish_draw(p))
            else:
                widget.finished.connect(lambda p=pending: self._finish_draw(p))
                widget.start_rolling(roll_names, duration_ms, manual=False)

    def stop_manual(self) -> None:
        if not self.is_animating or not self.pending or self.pending["display"] != "manual":
            return
        pending = self.pending
        widget = self.stage._current
        if isinstance(widget, RollWidget):
            widget.stop_rolling()
        if pending["mode"] != "random_groups" and "precomputed" not in pending:
            try:
                pending["precomputed"] = self._compute_draw(pending)
            except DrawError as exc:
                self._set_busy(False)
                self.is_animating = False
                self._show_ready()
                QMessageBox.warning(self, "无法抽取", str(exc))
                return
        self._finish_draw(pending)

    def _on_cards_finished(self, names: list) -> None:
        pending = self.pending
        if not pending:
            return
        member_by_name = {}
        for m in pending["population"]:
            member_by_name.setdefault(m.name, m)
        results = []
        for name in names:
            m = member_by_name.get(name)
            results.append({"name": name, "group": m.group_name if m else None})
        pending["precomputed"] = results
        self._cards_done = True
        self.is_animating = False
        self._record_and_show(pending, results, keep_widget=True)
        self.reveal_btn.setText("展示所有牌")
        self.reveal_btn.setEnabled(True)
        self.reveal_btn.show()

    def _finish_draw(self, pending: dict) -> None:
        if not self.is_animating or self.pending is not pending:
            return
        results = pending.get("precomputed")
        if results is None:
            try:
                results = self._compute_draw(pending)
            except DrawError as exc:
                self.is_animating = False
                self._set_busy(False)
                self._show_ready()
                QMessageBox.warning(self, "无法抽取", str(exc))
                return
        self.is_animating = False
        self._record_and_show(pending, results)

    def _record_and_show(self, pending: dict, results: list[dict], keep_widget: bool = False) -> None:
        roster = pending["roster"]
        mode = pending["mode"]
        rule = pending["rule"]
        display = pending["display"]
        detail = {"count": pending["count"], "used_before": sorted(self.session_used)}
        if pending.get("groups"):
            detail["groups"] = pending["groups"]
            detail["group_count"] = len(pending["groups"])
            detail["per_group"] = pending.get("per_group")
        try:
            self.last_draw_id = self.storage.add_draw(
                roster, mode, rule, display, results, detail
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "保存记录失败", f"抽签结果已产生，但写入日志失败：\n{exc}")
        if rule == "norepeat" and mode != "random_groups":
            for item in results:
                self.session_used.add(item["name"])
        if mode in ("continuous",) or (mode in ("single", "multi", "group") and rule == "norepeat"):
            self.session_active = True
        self.current_results = results

        names = [item["name"] for item in results]
        groups = pending.get("groups") or []
        caption = f"分组完成 · {len(groups)} 组" if groups else f"抽签结果 · {len(names)} 人"
        if keep_widget:
            self.stage.set_expanded(len(names) > 1)
            self.stage.set_caption(caption, revealed=True)
        elif len(names) <= 6 and not groups:
            size = None if len(names) == 1 else max(18, round(self.settings.name_font_size * 0.64))
            label = ResultLabel(self.settings, font_size=size)
            label.setText("　".join(names))
            self.stage.set_content(label, "抽中" if len(names) == 1 else caption, revealed=True)
        else:
            self.stage.set_content(ResultsView(self.settings, names, groups), caption, expanded=True, revealed=True)
        self.audio.play_sfx(self.settings)
        self._set_busy(False)
        self.pending = pending

    def _set_busy(self, busy: bool, *, manual: bool = False) -> None:
        for w in (
            self.roster_combo, self.mode_combo, self.rule_combo,
            self.count_spin, self.group_combo, self.group_size_spin, self.display_combo,
        ):
            w.setEnabled(not busy)
        if busy:
            self.stop_btn.setEnabled(manual)
            self._show_primary(self.stop_btn if manual else self.start_btn)
            self.start_btn.setEnabled(False)
            self.reveal_btn.setEnabled(False)
            self.reveal_btn.hide()
        else:
            self.start_btn.setEnabled(True)
            self._show_primary(self.start_btn)
            self.stop_btn.setEnabled(False)
            self._update_option_state(allow_display_change=False)
            self._update_status()

    def reveal_all_cards(self) -> None:
        if self._cards_widget is not None and self._cards_done:
            if self._cards_widget.board.isHidden():
                self._cards_widget.show_all_cards()
                self.stage.set_expanded(True)
                self.reveal_btn.setText("返回抽签结果")
            else:
                self._cards_widget.show_results()
                self.stage.set_expanded(len(self.current_results) > 1)
                self.reveal_btn.setText("展示所有牌")

    def redraw_draw(self) -> None:
        if self.is_animating:
            QMessageBox.information(self, "请稍候", "当前动画尚未结束，不能重新抽签。")
            return
        mode = self.mode_combo.currentData()
        msg = "确定重新抽签吗？\n\n旧结果会保留在抽签记录中，这次操作会追加一条新记录。"
        if mode != "random_groups" and self.rule_combo.currentData() == "norepeat":
            msg += (
                "\n\n当前为不重复抽签：重新抽签将开启新一轮，"
                "清空本轮已抽中名单，所有候选人重新参与，以保证公平性。"
            )
        if QMessageBox.warning(
            self, "二次确认", msg, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        ) != QMessageBox.Yes:
            return
        self._reset_session()
        self._reset_stage_widget()
        self.start_draw()


def run() -> int:
    from ..main import main

    return main()
