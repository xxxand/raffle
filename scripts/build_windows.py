"""在目标系统分别构建桌面和终端独立程序。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build(name, entry, options):
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            *options,
            "--add-data",
            f"{ROOT / 'LICENSE'}:.",
            "--exclude-module",
            "numpy",
            "--exclude-module",
            "pandas",
            "--exclude-module",
            "matplotlib",
            "--name",
            name,
            "--paths",
            str(ROOT / "src"),
            str(ROOT / entry),
        ],
        cwd=ROOT,
        check=True,
    )


build(
    "抽签助手",
    "scripts/gui.py",
    [
        "--windowed",
        *(["--onefile"] if sys.platform != "darwin" else []),
        "--add-data",
        f"{ROOT / 'src' / 'raffle' / 'fonts'}:raffle/fonts",
    ],
)
build(
    "raffle",
    "src/raffle/__main__.py",
    [
        "--console",
        "--onefile",
        "--exclude-module",
        "raffle.app",
        "--exclude-module",
        "PySide6",
        "--exclude-module",
        "IPython",
        "--exclude-module",
        "uvloop",
    ],
)
