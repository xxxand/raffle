"""在 Windows 上构建独立运行目录。"""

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
        "--name",
        "抽签助手",
        "--paths",
        str(ROOT / "src"),
        str(ROOT / "src" / "raffle_assistant" / "__main__.py"),
    ],
    cwd=ROOT,
    check=True,
)
