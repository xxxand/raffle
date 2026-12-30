import json
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from raffle import app, cli
from raffle.history import History, results
from raffle.lists import ImportDialog


@pytest.fixture(scope="module")
def qt():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qt, tmp_path):
    w = app.MainWindow(tmp_path)
    w.show()
    w.settings["duration"] = 0
    w.settings["wheel"] = 0
    w.store.add_people(w.selected_list(), ["张三", "李四", "王五"], group_name="甲")
    w.store.add_people(w.selected_list(), ["赵六", "张三", "孙七"], group_name="乙")
    w.refresh_lists()
    yield w
    w.close()


def test_mode_popup_contrast(window):
    menu = window.mode
    menu.showPopup()
    view = menu.view()
    for row in (0, 1):
        rect = view.visualRect(menu.model().index(row, 0))
        image = view.viewport().grab(rect.adjusted(2, 2, -2, -2)).toImage()
        # 检查选中行和普通行实际绘制的文字与底色。
        levels = [
            image.pixelColor(x, y).lightness()
            for y in range(image.height())
            for x in range(image.width())
        ]
        assert min(levels) < 100 and max(levels) > 200
    menu.hidePopup()


@pytest.mark.skipif(sys.platform != "linux", reason="WSLg 使用 Linux 版 Qt")
def test_wslg_dropdown(qt, tmp_path, monkeypatch):
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    w = app.MainWindow(tmp_path)
    w.show()
    try:
        assert QTest.qWaitForWindowExposed(w)
        menu = w.mode
        QTest.mouseClick(menu, Qt.LeftButton)
        view = menu.view()
        assert view.isVisible() and view.window() is w
        assert w.rect().contains(view.geometry())
        assert QApplication.activePopupWidget() is None
        # 让点击先经过平台窗口，检查列表内部点击不会被当作外部点击。
        point = view.visualRect(menu.model().index(1, 0)).center()
        QTest.mouseClick(
            w.windowHandle(), Qt.LeftButton, pos=view.viewport().mapTo(w, point)
        )
        assert menu.currentText() == "多人抽签"
        assert not view.isVisible()

        qt.processEvents()
        QTest.mouseClick(menu, Qt.LeftButton)
        area = view.geometry()
        QTest.mouseClick(menu, Qt.LeftButton)
        assert not view.isVisible()
        before = w.grab(area).toImage()
        menu.showPopup()
        assert w.grab(area).toImage() != before
        QTest.keyClick(view, Qt.Key_Escape)
        assert not view.isVisible()
        assert w.grab(area).toImage() == before
        menu.showPopup()
        QTest.keyClick(view, Qt.Key_Tab)
        assert not view.isVisible()
        menu.showPopup()
        QTest.mouseClick(w.stage, Qt.LeftButton)
        assert not view.isVisible()

        w.method.showPopup()
        methods = w.method.view()
        assert methods.isRowHidden(w.method.findText("转盘"))
        QTest.keyClick(methods, Qt.Key_Down)
        QTest.keyClick(methods, Qt.Key_Return)
        assert w.method.currentText() == "手动停止"
        assert not methods.isVisible()

        dialog = ImportDialog(w)
        dialog.show()
        assert QTest.qWaitForWindowExposed(dialog)
        dialog.source.showPopup()
        assert dialog.source.view().window() is dialog
        QTest.keyClick(dialog.source.view(), Qt.Key_Escape)
        assert dialog.isVisible() and not dialog.source.view().isVisible()
        dialog.close()
    finally:
        w.close()


def test_cli_and_desktop_share_rounds(qt, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RAFFLE_DATA_DIR", str(tmp_path))
    assert cli.main(["list", "create", "二班"]) == 0
    assert cli.main(["list", "add", "同名", "同名"]) == 0
    assert cli.main(["config", "set", "duration", "0"]) == 0
    capsys.readouterr()
    assert cli.main(["draw", "-l", "二班", "--json"]) == 0
    first = json.loads(capsys.readouterr().out)["winners"][0]
    w = app.MainWindow()
    try:
        assert w.selected_list() == "二班" and w.settings["duration"] == 0
        assert [p["id"] for p in w.people if p["used"]] == [first["id"]]
        w.start_draw()
        assert w.winners[0]["id"] != first["id"]
        history = History(w)
        assert history.table.rowCount() == 2
        history.close()
    finally:
        w.close()
    capsys.readouterr()
    assert cli.main(["history", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [r["winners"][0]["id"] for r in rows] == [w.winners[0]["id"], first["id"]]


def test_grouped_records_and_search(window):
    w = window
    w.mode.setCurrentText("按组抽签")
    w.count.setValue(2)
    w.start_button.click()
    row = w.store.history()[0]
    entries = results(row, json.loads(row["settings_json"]))
    assert [item[2] for item in entries] == ["甲", "甲", "乙", "乙"]
    assert len({item[0] for item in entries}) == 4
    w.group_box.setCurrentIndex(1)
    w.count.setValue(1)
    w.start_draw()
    assert sum(p["used"] for p in w.people) == 5
    h = History(w)
    assert h.table.rowCount() == 2
    h.search.setText("乙")
    assert h.table.rowCount() == 1
    h.table.selectRow(0)
    assert "候选名单" in h.detail.toPlainText()
    h.close()


def test_auto_cannot_be_skipped_and_manual_requires_stop(window):
    w = window
    w.settings["duration"] = 0.1
    w.start_draw()
    w.start_draw()
    assert w.active and not w.rules.isEnabled() and not w.store.history()
    assert not w.close()
    w.started -= w.duration
    w.tick()
    assert not w.active and len(w.store.history()) == 1
    w.method.setCurrentText("手动停止")
    w.start_button.click()
    w.started -= w.duration
    w.tick()
    assert w.active and len(w.store.history()) == 1
    w.start_button.click()
    assert not w.active and len(w.store.history()) == 2


def test_wheel_and_continuous(window):
    w = window
    w.method.setCurrentText("转盘")
    w.start_draw()
    index = round(-w.stage.angle * len(w.candidates) / 360) % len(w.candidates)
    assert w.candidates[index]["id"] == w.winners[0]["id"]
    w.mode.setCurrentText("连续抽签")
    w.count.setValue(2)
    assert w.method.currentText() == "自动滚动"
    w.rounds.setValue(2)
    w.start_draw()
    assert w.active and w.pause.isActive()
    w.pause.start(1)
    QTest.qWait(80)
    assert not w.active
    history = w.store.history()
    assert len(history) == 3
    assert [json.loads(r["settings_json"])["round"] for r in history] == [2, 1, 1]
    assert sum(p["used"] for p in w.people) == 5


def test_interactive_piles(window):
    w = window
    w.store.add_people(w.selected_list(), [str(i) for i in range(25)])
    w.refresh_people()
    w.method.setCurrentText("翻牌")

    def select():
        w.cards.layout_cards.itemAt(1).widget().click()
        w.cards.layout_cards.itemAt(0).widget().click()
        QTimer.singleShot(30, w.cards.accept)

    QTimer.singleShot(0, select)
    w.start_draw()
    assert w.winners == [w.cards.deck[18]]
    assert w.cards.layout_cards.count() == 31
    assert len(w.store.history()) == 1


def test_series_stop_finishes_current_round(window):
    w = window
    w.mode.setCurrentText("连续抽签")
    w.settings["duration"] = 0.08
    w.start_draw()
    w.stop_series.click()
    assert not w.store.history() and w.active
    QTest.qWait(450)
    assert not w.active and len(w.store.history()) == 1


def test_large_result_and_random_groups(window, monkeypatch):
    w = window
    w.store.add_people(w.selected_list(), [f"成员{n}" for n in range(100)])
    w.refresh_people()
    w.mode.setCurrentText("多人抽签")
    w.count.setValue(80)
    QTimer.singleShot(20, lambda: QApplication.activeModalWidget().accept())
    w.start_draw()
    assert len(json.loads(w.store.history()[0]["winners_json"])) == 80
    w.mode.setCurrentText("随机分组")
    w.count.setValue(3)
    monkeypatch.setattr(app, "ask", lambda *_: True)
    QTimer.singleShot(20, lambda: QApplication.activeModalWidget().accept())
    w.start_draw()
    assert w.group_box.count() == 4
    assert sum(p["draw_count"] for p in w.people) == 80


def test_import_then_lock_draw_and_confirmations(window, monkeypatch):
    w = window
    dialog = ImportDialog(w)
    dialog.text.setPlainText("西,2510张三\n东,2511李四")
    dialog.layout_mode.setCurrentText("组名在前")
    dialog.preset.setCurrentText("2510张三 → 张三")
    dialog.preview()
    assert dialog.commit.isEnabled()
    dialog.submit()
    assert (
        w.people[-1]["name"] == "李四" and w.people[-1]["imported_value"] == "2511李四"
    )
    w.store.set_locked(w.selected_list(), True, "hash")
    w.start_draw()
    monkeypatch.setattr(app, "ask", lambda *_: False)
    w.start_draw(True)
    w.reset_pool()
    assert len(w.store.history()) == 1
    monkeypatch.setattr(app, "ask", lambda *_: True)
    w.start_draw(True)
    assert json.loads(w.store.history()[0]["settings_json"])["redraw"]
    w.reset_pool()
    assert len(w.store.history()) == 3
    assert sum(p["used"] for p in w.people) == 0
    assert sum(p["draw_count"] for p in w.people) == 2
