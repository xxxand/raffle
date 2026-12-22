from __future__ import annotations

import sys
from pathlib import Path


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
    from PySide6.QtWidgets import QApplication

    from . import APP_NAME
    from .ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("RaffleHelper")
    _load_bundled_fonts()
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
