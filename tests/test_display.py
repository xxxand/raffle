"""真实桌面回归：QT_QPA_PLATFORM=wayland python -m pytest tests/test_display.py。"""

import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from raffle.app import MainWindow
from raffle.settings import Settings
from raffle.stage import serif


@pytest.mark.skipif(
    os.environ.get("QT_QPA_PLATFORM") not in ("wayland", "xcb"),
    reason="需显式选择本机图形后端",
)
def test_desktop_fullscreen_and_resume(tmp_path):
    qt = QApplication.instance() or QApplication([])
    assert qt.platformName() == os.environ["QT_QPA_PLATFORM"]
    window = MainWindow(tmp_path)
    window.store.add_people(window.selected_list(), ["张三", "李四"])
    window.refresh_lists()
    window.show()
    assert QTest.qWaitForWindowExposed(window, 4000)
    assert window.width() <= min(1920, window.screen().availableGeometry().width())
    assert window.height() <= min(1080, window.screen().availableGeometry().height())
    assert serif(40, True).bold()
    settings = Settings(window)
    settings.show()
    QTest.qWait(80)
    assert settings.height() >= 600
    settings.close()
    QTest.mouseClick(window.full, Qt.LeftButton)
    QTest.qWait(300)
    assert window.isFullScreen()
    QTest.mouseClick(window.start_button, Qt.LeftButton)
    QTest.qWait(2250)
    assert window.stage.text in ("张三", "李四")
    QTest.keyClick(window, Qt.Key_Escape)
    QTest.qWait(300)
    assert not window.isFullScreen()
    assert window.close()
    restored = MainWindow(tmp_path)
    assert len(restored.store.history()) == 1
    assert sum(p["used"] for p in restored.people) == 1
    restored.close()
