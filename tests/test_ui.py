from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from raffle.models import AppSettings
from raffle.storage import Storage
from raffle.ui.import_dialog import ImportDialog
from raffle.ui.main_window import MainWindow
from raffle.ui.theme import apply_theme
from raffle.ui.widgets import CardsWidget, WheelWidget


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    yield app


@pytest.fixture()
def setup(qapp, tmp_path: Path):
    s = Storage(tmp_path / "data")
    s.save_settings(AppSettings(auto_duration=0.0, wheel_duration=0.2))
    rid = s.create_roster("测试名单")
    s.replace_members(
        rid,
        [(f"人{i}", f"人{i}", f"组{i % 2}") for i in range(6)],
    )
    return s, rid


def _select(combo, data):
    idx = combo.findData(data)
    assert idx >= 0
    combo.setCurrentIndex(idx)


def _grid_buttons(widget):
    return [
        widget._grid.itemAt(i).widget()
        for i in range(widget._grid.count())
        if widget._grid.itemAt(i).widget() is not None
    ]


def test_auto_single_draw_and_norepeat(setup):
    s, _ = setup
    w = MainWindow(s)
    w.show()
    _select(w.mode_combo, "single")
    _select(w.display_combo, "auto")
    w.start_draw()
    QTest.qWait(100)
    assert len(w.current_results) == 1
    assert len(s.list_draws()) == 1
    first = w.current_results[0]["name"]
    w.start_draw()
    QTest.qWait(100)
    assert w.current_results[0]["name"] != first
    assert len(s.list_draws()) == 2
    w._reset_stage_widget()


def test_manual_stop_records_result(setup):
    s, _ = setup
    w = MainWindow(s)
    w.show()
    _select(w.mode_combo, "single")
    _select(w.display_combo, "manual")
    w.start_draw()
    assert w.stop_btn.isEnabled()
    assert w.is_animating
    QTest.qWait(60)
    w.stop_manual()
    QTest.qWait(30)
    assert len(w.current_results) == 1
    assert len(s.list_draws()) == 1
    assert w.stop_btn.isEnabled() is False


def test_projection_keeps_manual_action_and_result(setup):
    s, _ = setup
    w = MainWindow(s)
    w.show()
    w.options_btn.click()
    _select(w.display_combo, "manual")
    w.fullscreen_btn.click()
    QTest.qWait(20)
    assert w.isFullScreen()
    assert not w.toolbar.isVisible()
    assert not w.controls.isVisible()
    start_position = w.start_btn.mapToGlobal(w.start_btn.rect().center())

    QTest.keyClick(w, Qt.Key_Return, Qt.ControlModifier)
    QTest.qWait(20)
    assert w.stop_btn.isVisible()
    assert w.stop_btn.mapToGlobal(w.stop_btn.rect().center()) == start_position
    QTest.keyClick(w, Qt.Key_Return, Qt.ControlModifier)
    assert len(s.list_draws()) == 1

    QTest.keyClick(w, Qt.Key_Escape)
    QTest.qWait(20)
    assert not w.isFullScreen()
    assert w.options.isVisible()
    assert w.stage._current.text() == w.current_results[0]["name"]
    w.close()


def test_cards_flow_and_reveal_all(setup):
    s, _ = setup
    w = MainWindow(s)
    w.show()
    _select(w.mode_combo, "single")
    _select(w.display_combo, "cards")
    w.start_draw()
    QTest.qWait(30)
    cards = w.stage._current
    assert isinstance(cards, CardsWidget)
    assert w.reveal_btn.isEnabled() is False
    buttons = _grid_buttons(cards)
    assert len(buttons) == 6
    buttons[0].click()
    QTest.qWait(50)
    assert len(w.current_results) == 1
    assert w.reveal_btn.isEnabled()
    w.reveal_all_cards()
    QTest.qWait(30)
    assert "全部牌面" in cards.prompt.text()
    w.reveal_btn.click()
    assert cards.board.isHidden()
    assert w.reveal_btn.text() == "展示所有牌"
    assert len(s.list_draws()) == 1


def test_cards_allow_selecting_duplicate_names(qapp):
    cards = CardsWidget(AppSettings())
    results = []
    cards.finished.connect(results.append)
    cards.start(["同名", "同名", "其他人"], 2)
    buttons = _grid_buttons(cards)
    duplicate_indexes = [
        index for index, (_, name) in enumerate(cards._active) if name == "同名"
    ]

    for index in duplicate_indexes:
        buttons[index].click()

    assert results == [["同名", "同名"]]
    cards.show_all_cards()
    highlighted = sum(
        button.styleSheet() == cards._card_style(True)
        for button in _grid_buttons(cards)
    )
    assert highlighted == 2
    cards.deleteLater()
    qapp.processEvents()


def test_cards_record_the_groups_of_selected_members(setup):
    s, rid = setup
    s.replace_members(rid, [("同名", "原始一", "甲组"), ("同名", "原始二", "乙组")])
    w = MainWindow(s)
    _select(w.mode_combo, "multi")
    w.count_spin.setValue(2)
    _select(w.display_combo, "cards")
    w.start_draw()
    cards = w.stage._current
    indexes = [index for index, _ in cards._active]
    for button in _grid_buttons(cards):
        button.click()

    expected_groups = ["甲组", "乙组"]
    assert s.list_draws()[0].results == [
        {"name": "同名", "group": expected_groups[index]} for index in indexes
    ]


def test_import_preview_follows_source_and_worksheet(setup, tmp_path):
    from openpyxl import Workbook

    workbook = Workbook()
    workbook.active.append(["第一表"])
    second = workbook.create_sheet("第二页")
    second.append(["第二表"])
    workbook.active = second
    path = tmp_path / "roster.xlsx"
    workbook.save(path)

    s, _ = setup
    dialog = ImportDialog(s)
    dialog.text_edit.setPlainText("[一组]\n来自文本")
    _select(dialog.group_mode, "heading")
    assert dialog.preview.toPlainText() == "来自文本  [一组]"
    dialog.table_path.setText(str(path))
    dialog.tabs.setCurrentIndex(1)
    dialog.table_path.editingFinished.emit()
    assert dialog.preview.toPlainText() == "第二表"
    assert dialog.group_mode.currentData() == "none"
    dialog.sheet_combo.setCurrentText("Sheet")
    assert dialog.preview.toPlainText() == "第一表"
    dialog.sheet_combo.setCurrentText("不存在")
    assert "找不到工作表" in dialog.preview_label.text()
    assert not dialog.preview.toPlainText()
    dialog.tabs.setCurrentIndex(0)
    assert "来自文本" in dialog.preview.toPlainText()
    dialog.deleteLater()
    QCoreApplication.sendPostedEvents(dialog, QEvent.DeferredDelete)


def test_random_groups_and_group_mode(setup):
    s, _ = setup
    w = MainWindow(s)
    w.show()
    _select(w.mode_combo, "random_groups")
    w.count_spin.setValue(3)
    _select(w.display_combo, "auto")
    w.start_draw()
    QTest.qWait(100)
    assert len(w.current_results) == 6
    assert {r["group"] for r in w.current_results} == {"第1组", "第2组", "第3组"}
    # 随机分组不计入“被抽中次数”
    assert s.stats() == []

    _select(w.mode_combo, "group")
    w.count_spin.setValue(1)
    _select(w.display_combo, "auto")
    w.start_draw()
    QTest.qWait(100)
    assert len(w.current_results) == 1
    assert w.current_results[0]["group"] in ("组0", "组1")


def test_continuous_norepeat_exhaustion(setup, monkeypatch):
    monkeypatch.setattr("raffle.ui.main_window.QMessageBox.warning", lambda *a, **k: None)
    s, _ = setup
    w = MainWindow(s)
    w.show()
    _select(w.mode_combo, "continuous")
    _select(w.display_combo, "manual")
    w.count_spin.setValue(2)
    for _ in range(3):
        w.start_draw()
        w.stop_manual()
        QTest.qWait(20)
    assert len(w.session_used) == 6
    assert len(s.list_draws()) == 3
    w.start_draw()
    QTest.qWait(20)
    assert len(s.list_draws()) == 3  # 候选人不足，不产生新记录


def test_display_options_filtered_by_mode(setup):
    s, _ = setup
    w = MainWindow(s)
    w.show()
    _select(w.mode_combo, "single")
    keys = [w.display_combo.itemData(i) for i in range(w.display_combo.count())]
    assert set(keys) == {"auto", "manual", "wheel", "cards"}
    _select(w.mode_combo, "multi")
    w.count_spin.setValue(2)
    keys = [w.display_combo.itemData(i) for i in range(w.display_combo.count())]
    assert "wheel" not in keys
    _select(w.mode_combo, "random_groups")
    keys = [w.display_combo.itemData(i) for i in range(w.display_combo.count())]
    assert keys == ["auto", "manual"]


def test_settings_dialog_preview_and_font_choices(setup):
    s, _ = setup
    from raffle.ui.settings_dialog import SettingsDialog

    dlg = SettingsDialog(s)
    assert dlg.chinese_font.isEditable() and dlg.english_font.isEditable()
    assert dlg.chinese_font.currentText() == "Noto Serif CJK SC"
    assert dlg.english_font.currentText() == "Lora"
    dlg.title_edit.setText("年会抽奖")
    dlg.title_bold.setChecked(False)
    dlg.name_bold.setChecked(True)
    dlg.name_size.setValue(96)
    QTest.qWait(20)
    assert dlg.preview.settings.title == "年会抽奖"
    assert dlg.preview.settings.title_bold is False
    assert dlg.preview.settings.name_bold is True
    assert dlg.preview.settings.name_font_size == 96
    # 渲染预览不报错
    dlg.preview.grab()
    dlg.close()
    dlg.deleteLater()
    QCoreApplication.sendPostedEvents(dlg, QEvent.DeferredDelete)


def test_in_window_combo_dropdown(setup):
    s, _ = setup
    w = MainWindow(s)
    w.show()
    QTest.qWait(30)
    combo = w.mode_combo
    combo.showPopup()
    QTest.qWait(30)
    overlay = combo._overlay
    assert overlay is not None and overlay.isVisible()
    geo = overlay.geometry()
    assert w.rect().contains(geo.topLeft())
    assert geo.right() <= w.width() and geo.bottom() <= w.height()
    item = overlay.list.item(1)
    rect = overlay.list.visualItemRect(item)
    click_global = overlay.list.viewport().mapToGlobal(rect.center())

    class _FakeMouse:
        def type(self):
            return QEvent.Type.MouseButtonPress

        def globalPosition(self):
            return QPointF(click_global)

    # 平台事件先到 QWindow 时，不应把列表内部点击误判为“点击外部”而收起
    overlay.eventFilter(w.windowHandle(), _FakeMouse())
    assert overlay.isVisible()
    QTest.mouseClick(overlay.list.viewport(), Qt.LeftButton, pos=rect.center())
    QTest.qWait(30)
    assert combo.currentData() == "multi"
    assert not overlay.isVisible()


def test_editable_safe_combo_updates_text(qapp):
    from raffle.ui.safe_combo import SafeComboBox

    combo = SafeComboBox()
    combo.setEditable(True)
    combo.addItems(["字体甲", "字体乙", "字体丙"])
    combo.resize(200, 32)
    combo.show()
    QTest.qWait(30)
    combo.showPopup()
    QTest.qWait(30)
    overlay = combo._overlay
    rect = overlay.list.visualItemRect(overlay.list.item(2))
    QTest.mouseClick(overlay.list.viewport(), Qt.LeftButton, pos=rect.center())
    QTest.qWait(30)
    assert combo.currentText() == "字体丙"
    assert not overlay.isVisible()
    combo.close()


def test_wheel_widget_finishes(qapp):
    settings = AppSettings()
    wheel = WheelWidget(settings)
    finished = []
    wheel.finished.connect(lambda: finished.append(True))
    wheel.start_spin(["甲", "乙", "丙", "丁"], 2, 120)
    QTest.qWait(350)
    assert finished == [True]
