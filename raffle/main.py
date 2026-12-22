from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path


def _is_wslg() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    has_wsl = bool(os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"))
    has_display = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return has_wsl and has_display


def _detect_wslg_scale() -> float:
    """WSLg 不会自动跟随 Windows 的显示缩放，读取注册表中的 DPI 作为自动缩放值。"""
    if not _is_wslg():
        return 1.0
    try:
        result = subprocess.run(
            [
                "/mnt/c/Windows/System32/reg.exe",
                "query",
                r"HKCU\Control Panel\Desktop\WindowMetrics",
                "/v",
                "AppliedDPI",
            ],
            capture_output=True,
            check=False,
            text=True,
            timeout=3,
        )
        match = re.search(r"AppliedDPI\s+REG_DWORD\s+0x([0-9a-fA-F]+)", result.stdout)
        if not match:
            return 1.0
        dpi = int(match.group(1), 16)
        if dpi <= 96:
            return 1.0
        return max(1.0, min(3.0, round(dpi / 96.0, 2)))
    except (OSError, subprocess.SubprocessError, ValueError):
        return 1.0


def _bootstrap_ui_scale() -> float:
    """计算界面缩放并交给手动缩放模块，不设置 QT_SCALE_FACTOR。

    WSLg 在 QT_SCALE_FACTOR 下会出现下拉框错位，因此改为等比放大字体、控件和窗口。
    """
    from .scale import set_ui_scale
    from .storage import default_data_dir

    if "QT_SCALE_FACTOR" in os.environ:
        set_ui_scale(1.0)
        return 1.0
    cfg_path = default_data_dir() / "config.json"
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        scale = float(data.get("ui_scale", 0.0) or 0.0)
    except (OSError, ValueError, TypeError):
        scale = 0.0
    if scale <= 0:
        scale = _detect_wslg_scale()
    set_ui_scale(scale)
    return scale


def _resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def _load_bundled_fonts() -> None:
    from PySide6.QtGui import QFontDatabase

    fonts_dir = _resource_dir() / "assets" / "fonts"
    if not fonts_dir.is_dir():
        return
    for path in list(fonts_dir.glob("*.ttf")) + list(fonts_dir.glob("*.otf")) + list(fonts_dir.glob("*.ttc")):
        QFontDatabase.addApplicationFont(str(path))


def main() -> int:
    _bootstrap_ui_scale()

    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from . import APP_NAME
    from .scale import get_ui_scale
    from .ui.main_window import MainWindow
    from .ui.popup_fix import install_combo_popup_fix
    from .ui.theme import apply_theme

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("RaffleHelper")
    default_font = QFont()
    default_font.setFamilies(
        [
            "Noto Sans CJK SC",
            "Noto Sans SC",
            "Source Han Sans SC",
            "Microsoft YaHei UI",
            "Microsoft YaHei",
            "PingFang SC",
            "Segoe UI",
            "sans-serif",
        ]
    )
    default_font.setPointSizeF(10.0 * get_ui_scale())
    app.setFont(default_font)
    apply_theme(app)
    install_combo_popup_fix(app)
    _load_bundled_fonts()
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
