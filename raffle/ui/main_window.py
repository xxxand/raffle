from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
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
from .widgets import (
    CardsWidget,
    ResultLabel,
    RollWidget,
    StageWidget,
    WheelWidget,
    load_settings_fonts,
    make_font,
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
        self._fullscreen = False
        self._roster_cache: Roster | None = None
        self._cards_widget: CardsWidget | None = None
        self._cards_done = False

        self.setWindowTitle(APP_NAME)
        self._build_menu()
        self._build_ui()
        self._apply_window_geometry()
        self._apply_settings(initial=True)
        self._reload_rosters()

    # ---------------- UI ----------------
    def _build_ui(self) -> None:
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.stage = StageWidget(self.settings, central)
        layout.addWidget(self.stage, 1)

        panel = QFrame(central)
        panel.setObjectName("controlPanel")
        panel.setStyleSheet(
            "#controlPanel { background: #11162e; border-top: 1px solid #303b66; }"
            f"QLabel {{ color: #e6ecff; font-size: {px(14)}px; }}"
            f"QPushButton {{ padding: {px(7)}px {px(14)}px; font-size: {px(14)}px; min-height: {px(26)}px; }}"
            f"QComboBox, SafeComboBox, QSpinBox {{ font-size: {px(14)}px; min-height: {px(28)}px; padding: {px(2)}px {px(6)}px; }}"
        )
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(px(14), px(10), px(14), px(10))
        panel_layout.setSpacing(px(8))

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("名单："))
        self.roster_combo = SafeComboBox()
        self.roster_combo.setMinimumWidth(220)
        self.roster_combo.currentIndexChanged.connect(self._on_roster_changed)
        row1.addWidget(self.roster_combo, 1)
        btn_manage = QPushButton("名单管理 / 导入")
        btn_manage.clicked.connect(self._open_roster_manager)
        row1.addWidget(btn_manage)
        btn_stats = QPushButton("统计")
        btn_stats.clicked.connect(self._open_stats)
        row1.addWidget(btn_stats)
        panel_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("抽签模式："))
        self.mode_combo = SafeComboBox()
        for key, label in MODE_LABELS.items():
            self.mode_combo.addItem(label, key)
        self.mode_combo.currentIndexChanged.connect(self._on_option_changed)
        row2.addWidget(self.mode_combo)

        row2.addWidget(QLabel("规则："))
        self.rule_combo = SafeComboBox()
        for key, label in RULE_LABELS.items():
            self.rule_combo.addItem(label, key)
        self.rule_combo.setCurrentIndex(1)
        self.rule_combo.currentIndexChanged.connect(self._on_option_changed)
        row2.addWidget(self.rule_combo)

        self.count_label = QLabel("人数：")
        row2.addWidget(self.count_label)
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 99999)
        self.count_spin.setValue(1)
        self.count_spin.valueChanged.connect(self._on_option_changed)
        row2.addWidget(self.count_spin)

        self.group_label = QLabel("分组：")
        row2.addWidget(self.group_label)
        self.group_combo = SafeComboBox()
        self.group_combo.setMinimumWidth(100)
        self.group_combo.currentIndexChanged.connect(self._on_option_changed)
        row2.addWidget(self.group_combo)

        self.group_size_label = QLabel("每组人数(0=按组数)：")
        row2.addWidget(self.group_size_label)
        self.group_size_spin = QSpinBox()
        self.group_size_spin.setRange(0, 9999)
        self.group_size_spin.setValue(0)
        self.group_size_spin.valueChanged.connect(self._on_option_changed)
        row2.addWidget(self.group_size_spin)

        row2.addWidget(QLabel("展示："))
        self.display_combo = SafeComboBox()
        self.display_combo.currentIndexChanged.connect(self._on_option_changed)
        row2.addWidget(self.display_combo)
        row2.addStretch(1)
        panel_layout.addLayout(row2)

        row3 = QHBoxLayout()
        self.start_btn = QPushButton("开始抽签")
        self.start_btn.setObjectName("startButton")
        self.start_btn.setStyleSheet(
            "#startButton { background: #e6b422; color: #141414; font-weight: bold;"
            f" font-size: {px(17)}px; padding: {px(10)}px {px(28)}px; border-radius: 6px; }}"
            "#startButton:disabled { background: #5a5f73; color: #aab; }"
        )
        self.start_btn.clicked.connect(self.start_draw)
        row3.addWidget(self.start_btn)

        self.stop_btn = QPushButton("停止")
        self.stop_btn.setStyleSheet(
            f"QPushButton {{ background: #c0392b; color: white; font-weight: bold; padding: {px(10)}px {px(24)}px; }}"
            "QPushButton:disabled { background: #555; color: #999; }"
        )
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_manual)
        row3.addWidget(self.stop_btn)

        self.redraw_btn = QPushButton("重新抽签")
        self.redraw_btn.clicked.connect(self.redraw_draw)
        row3.addWidget(self.redraw_btn)

        self.reveal_btn = QPushButton("展示所有牌")
        self.reveal_btn.setEnabled(False)
        self.reveal_btn.clicked.connect(self.reveal_all_cards)
        row3.addWidget(self.reveal_btn)

        self.history_btn = QPushButton("抽签记录")
        self.history_btn.clicked.connect(self._open_history)
        row3.addWidget(self.history_btn)

        row3.addStretch(1)
        self.status_label = QLabel("准备就绪")
        self.status_label.setStyleSheet("color: #a9b8e8;")
        row3.addWidget(self.status_label)
        panel_layout.addLayout(row3)

        layout.addWidget(panel)
        self.setCentralWidget(central)

    def _build_menu(self) -> None:
        bars = self.menuBar()
        m_file = bars.addMenu("文件(&F)")
        a_import = QAction("导入名单…", self)
        a_import.triggered.connect(self._import_roster)
        m_file.addAction(a_import)
        a_manage = QAction("名单管理…", self)
        a_manage.triggered.connect(self._open_roster_manager)
        m_file.addAction(a_manage)
        m_file.addSeparator()
        a_recycle = QAction("回收站…", self)
        a_recycle.triggered.connect(lambda: TrashDialog(self.storage, self).exec())
        m_file.addAction(a_recycle)
        m_file.addSeparator()
        a_quit = QAction("退出", self)
        a_quit.triggered.connect(self.close)
        m_file.addAction(a_quit)

        m_draw = bars.addMenu("抽签(&D)")
        a_start = QAction("开始抽签", self)
        a_start.setShortcut(QKeySequence("Ctrl+Return"))
        a_start.triggered.connect(self.start_draw)
        m_draw.addAction(a_start)
        a_stop = QAction("停止", self)
        a_stop.triggered.connect(self.stop_manual)
        m_draw.addAction(a_stop)
        m_draw.addSeparator()
        a_new = QAction("开始新一轮（清空已抽名单）", self)
        a_new.triggered.connect(self._new_round)
        m_draw.addAction(a_new)
        a_redraw = QAction("重新抽签…", self)
        a_redraw.triggered.connect(self.redraw_draw)
        m_draw.addAction(a_redraw)
        m_draw.addSeparator()
        a_history = QAction("抽签记录…", self)
        a_history.triggered.connect(self._open_history)
        m_draw.addAction(a_history)
        a_stats = QAction("抽签统计…", self)
        a_stats.triggered.connect(self._open_stats)
        m_draw.addAction(a_stats)

        m_view = bars.addMenu("视图(&V)")
        a_full = QAction("切换全屏 / 窗口", self)
        a_full.setShortcut(QKeySequence("F11"))
        a_full.triggered.connect(self.toggle_fullscreen)
        m_view.addAction(a_full)

        m_set = bars.addMenu("设置(&S)")
        a_settings = QAction("设置…", self)
        a_settings.triggered.connect(self._open_settings)
        m_set.addAction(a_settings)

        m_help = bars.addMenu("帮助(&H)")
        a_fair = QAction("公平性与使用说明", self)
        a_fair.triggered.connect(self._show_help)
        m_help.addAction(a_fair)
        a_about = QAction("关于", self)
        a_about.triggered.connect(self._show_about)
        m_help.addAction(a_about)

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
            self.showNormal()
            self._apply_window_geometry()
        else:
            self.showFullScreen()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape and self.isFullScreen():
            self.showNormal()
            self._apply_window_geometry()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        self.audio.apply(AppSettings(music=None))
        self.storage.close()
        super().closeEvent(event)

    # ---------------- settings & audio ----------------
    def _apply_settings(self, initial: bool = False) -> None:
        load_settings_fonts(self.settings)
        self.stage.update_settings(self.settings)
        self.stage.title_label.setFont(
            make_font(
                self.settings,
                self.settings.title_font_size,
                bold=self.settings.title_bold,
            )
        )
        self.audio.apply(self.settings)
        if initial:
            self._show_message("请选择名单并点击“开始抽签”")
        else:
            self._show_message("设置已保存")
        self._set_title()

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.storage, self)
        if dlg.exec() == SettingsDialog.Accepted:
            self.settings = self.storage.load_settings()
            self._set_title()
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
            "• 窗口尺寸不会超过当前显示器，全屏时按 Esc 或 F11 退出。",
        )

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "关于",
            f"{APP_NAME} {__version__}\n\n离线、公平、可回溯的抽签工具。\n数据仅保存在本机。",
        )

    def _show_message(self, text: str) -> None:
        self.stage.set_content(self._make_result_label(self.settings))
        widget = self.stage._current
        if isinstance(widget, ResultLabel):
            widget.apply_font(max(28, int(self.settings.name_font_size * 0.55)))
            widget.setText(text)

    def _make_result_label(self, settings: AppSettings) -> ResultLabel:
        return ResultLabel(settings)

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
            self.roster_combo.addItem("（暂无名单，请点击“名单管理 / 导入”）", None)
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
        if roster and roster.members:
            self._show_message(f"{roster.name}\n共 {roster.member_count} 人，请点击“开始抽签”")
        elif roster:
            self._show_message(f"{roster.name} 暂无成员，请先导入或编辑名单")
        else:
            self._show_message("请先导入名单")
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
        self._show_message("已开始新一轮，所有候选人重新参与抽取")
        self._update_option_state()
        self._update_status()

    def _reset_stage_widget(self) -> None:
        self.is_animating = False
        self.pending = None
        self._cards_widget = None
        self._cards_done = False
        self.current_results = []
        self.stop_btn.setEnabled(False)
        self.reveal_btn.setEnabled(False)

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
        self._update_option_state()
        self._reset_stage_widget()
        roster = self._current_roster()
        if roster and roster.members:
            self._show_message(f"{roster.name}\n共 {roster.member_count} 人，请点击“开始抽签”")
        self._update_status()

    def _update_option_state(self, allow_display_change: bool = True) -> None:
        mode = self.mode_combo.currentData()
        count = self._effective_count()
        is_single = mode == "single"
        self.count_spin.setEnabled(not is_single)
        self.count_label.setText("组数：" if mode == "random_groups" else "人数：")
        self.group_label.setVisible(mode == "group")
        self.group_combo.setVisible(mode == "group")
        self.group_size_label.setVisible(mode == "random_groups")
        self.group_size_spin.setVisible(mode == "random_groups")
        self.rule_combo.setEnabled(mode != "random_groups")
        self.start_btn.setText(
            "随机分组" if mode == "random_groups"
            else ("继续抽签" if (mode == "continuous" and self.session_active) else "开始抽签")
        )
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
        roster = self._current_roster()
        if not roster:
            self.status_label.setText("暂无名单")
            return
        text = f"候选 {roster.member_count} 人"
        mode = self.mode_combo.currentData()
        rule = self.rule_combo.currentData()
        if mode == "group":
            gid = self.group_combo.currentData()
            text = f"{roster.name} · 分组候选 {sum(1 for m in roster.members if m.group_id == gid)} 人"
        if rule == "norepeat" and mode in ("single", "multi", "continuous", "group"):
            text += f" · 本轮已抽 {len(self.session_used)} 人"
        self.status_label.setText(text)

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
            QMessageBox.information(self, "暂无名单", "请先在“名单管理 / 导入”中导入名单。")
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
                "不重复模式下可以点击“重新抽签”或菜单“开始新一轮”重置本轮。",
            )
            return
        pending = {
            "roster": roster, "mode": mode, "rule": rule, "display": display,
            "population": population, "count": count, "available_names": [m.name for m in available],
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
        self._set_busy(True)
        self.stop_btn.setEnabled(display == "manual")
        self.reveal_btn.setEnabled(False)

        if display == "cards":
            # 翻牌通过用户选牌得到结果，候选在洗牌前确定
            names = list(pending["available_names"])
            self._set_busy(True)
            self.is_animating = True
            widget = CardsWidget(self.settings)
            self._cards_widget = widget
            widget.finished.connect(self._on_cards_finished)
            self.stage.set_content(widget)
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
            names = [m.name for m in pending["population"]]
            # 使用对象身份定位索引，避免同名重复项定位错误
            idx = next(i for i, m in enumerate(pending["population"]) if m is picked[0])
            widget = WheelWidget(self.settings)
            widget.finished.connect(lambda w=widget, p=pending: self._finish_draw(p))
            self.stage.set_content(widget)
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
            roll_names = pending["available_names"]
        widget = RollWidget(self.settings)
        widget.apply_font(self.settings.name_font_size)
        self.stage.set_content(widget)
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
                QMessageBox.warning(self, "无法抽取", str(exc))
                self._update_option_state()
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
        self.reveal_btn.setEnabled(True)
        # 翻牌组件保留在舞台上，直到用户再次开始或展示全部牌
        self._set_busy(False)
        self.reveal_btn.setEnabled(True)

    def _finish_draw(self, pending: dict) -> None:
        results = pending.get("precomputed")
        if results is None:
            try:
                results = self._compute_draw(pending)
            except DrawError as exc:
                self.is_animating = False
                self._set_busy(False)
                QMessageBox.warning(self, "无法抽取", str(exc))
                return
        self.is_animating = False
        self._record_and_show(pending, results)

    def _format_results(self, pending: dict, results: list[dict]) -> list[str]:
        mode = pending["mode"]
        if mode == "random_groups":
            groups = pending.get("groups") or []
            if not groups:
                names = {}
                for item in results:
                    names.setdefault(item.get("group") or "未分组", []).append(item["name"])
                groups = [{"name": g, "members": ns} for g, ns in names.items()]
            return [f"{g['name']}：{'、'.join(g['members'])}" for g in groups]
        return [item["name"] for item in results]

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

        label = ResultLabel(self.settings)
        lines = self._format_results(pending, results)
        if mode == "random_groups":
            count = len(lines)
            size = int(max(22, self.settings.name_font_size * min(0.75, 1.8 / (count ** 0.5))))
            label.apply_font(size)
            label.setText("\n".join(lines))
        else:
            label.show_names(lines)
        if not keep_widget:
            self.stage.set_content(label)
        self.audio.play_sfx(self.settings)
        self._set_busy(False)
        self.pending = pending
        self._update_option_state(allow_display_change=False)
        self._update_status()

    def _set_busy(self, busy: bool) -> None:
        for w in (
            self.roster_combo, self.mode_combo, self.rule_combo,
            self.count_spin, self.group_combo, self.group_size_spin, self.display_combo,
        ):
            w.setEnabled(not busy)
        self.start_btn.setEnabled(not busy)
        self.redraw_btn.setEnabled(not busy)
        if busy:
            self.reveal_btn.setEnabled(False)
        else:
            self._update_option_state(allow_display_change=False)
            self._update_status()
        if not busy:
            # 确保被选项在模式下仍然可用
            self._enable_option_widgets()
            self.stop_btn.setEnabled(False)

    def _enable_option_widgets(self) -> None:
        mode = self.mode_combo.currentData()
        self.rule_combo.setEnabled(mode != "random_groups")
        self.count_spin.setEnabled(mode != "single")
        self.group_combo.setEnabled(mode == "group")
        self.group_size_spin.setEnabled(mode == "random_groups")

    def reveal_all_cards(self) -> None:
        if self._cards_widget is not None and self._cards_done:
            self._cards_widget.show_all_cards()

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
    import sys

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    window = MainWindow()
    window.show()
    return app.exec()
