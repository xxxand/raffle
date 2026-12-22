from __future__ import annotations

import logging
import os
import sys

from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtWidgets import QWidget

from shiboken6 import isValid


def is_wslg() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    has_wsl = bool(os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"))
    has_display = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return has_wsl and has_display


def _release_popup_surface(popup: QWidget) -> None:
    """WSLg 的合成器在弹出层隐藏后不会移除表面，这里显式销毁其原生窗口。

    Qt 下次展开下拉列表时会重新创建，因此可避免下拉框选完后“卡”在屏幕上。
    """
    try:
        if not isValid(popup) or popup.isVisible():
            return
        handle = popup.windowHandle()
        if handle is not None:
            handle.destroy()
    except RuntimeError:
        pass


class ComboPopupFixer(QObject):
    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.Hide and isinstance(obj, QWidget):
            try:
                from PySide6.QtWidgets import QComboBox

                is_popup = (
                    obj.isWindow()
                    and obj.windowType() == Qt.WindowType.Popup
                    and isinstance(obj.parentWidget(), QComboBox)
                )
            except RuntimeError:
                return False
            if is_popup:
                QTimer.singleShot(0, lambda p=obj: _release_popup_surface(p))
        return False


def install_combo_popup_fix(app) -> ComboPopupFixer | None:
    if not is_wslg():
        return None
    try:
        if str(app.platformName()).startswith("wayland"):
            return None
    except Exception:
        logging.getLogger(__name__).debug("读取平台名称失败", exc_info=True)
    fixer = ComboPopupFixer(app)
    app.installEventFilter(fixer)
    app._combo_popup_fixer = fixer  # 防止 Python 侧对象被回收
    return fixer
