from __future__ import annotations

# 手动界面缩放因子。默认 1.0；main.py 启动时根据设置或 WSLg 的 Windows DPI 计算。
# 注意：WSLg 的 Wayland 平台在 QT_SCALE_FACTOR 下会出现下拉框错位，因此采用手动缩放字体/控件/窗口。
_UI_SCALE = 1.0


def set_ui_scale(scale: float) -> None:
    global _UI_SCALE
    try:
        value = float(scale)
    except (TypeError, ValueError):
        value = 1.0
    _UI_SCALE = max(0.5, min(3.0, value))


def get_ui_scale() -> float:
    return _UI_SCALE


def px(value: float) -> int:
    return max(1, round(value * _UI_SCALE))


def scaled(value: float) -> float:
    return value * _UI_SCALE
