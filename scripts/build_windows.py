"""在目标系统构建独立程序。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

subprocess.run(
    [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        *(["--onefile"] if sys.platform != "darwin" else []),
        "--add-data",
        f"{ROOT / 'src' / 'raffle_assistant' / 'fonts'}:raffle_assistant/fonts",
        "--add-data",
        f"{ROOT / 'LICENSE'}:.",
        "--exclude-module",
        "numpy",
        "--exclude-module",
        "pandas",
        "--exclude-module",
        "matplotlib",
        "--name",
        "抽签助手",
        "--paths",
        str(ROOT / "src"),
        str(ROOT / "src" / "raffle_assistant" / "__main__.py"),
    ],
    cwd=ROOT,
    check=True,
)
