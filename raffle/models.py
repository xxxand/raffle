from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


DEFAULT_BACKGROUND = (23, 42, 58)


@dataclass
class Group:
    id: int | None
    list_id: int
    name: str
    position: int = 0


@dataclass
class Member:
    id: int | None
    list_id: int
    name: str
    raw: str = ""
    group_id: int | None = None
    group_name: str | None = None
    position: int = 0


@dataclass
class Roster:
    id: int
    name: str
    locked: bool = False
    lock_hash: str | None = None
    created_at: str = ""
    updated_at: str = ""
    deleted_at: str | None = None
    members: list[Member] = field(default_factory=list)
    groups: list[Group] = field(default_factory=list)

    @property
    def member_count(self) -> int:
        return len(self.members)

    def group_names(self) -> list[str]:
        return [g.name for g in sorted(self.groups, key=lambda g: g.position)]


@dataclass
class DrawRecord:
    id: int | None
    created_at: str
    list_id: int | None
    list_name: str
    mode: str
    rule: str
    display: str
    results: list[dict[str, Any]] = field(default_factory=list)
    detail_json: str = "{}"
    deleted_at: str | None = None


@dataclass
class AppSettings:
    title: str = "抽签助手"
    background_color: list[int] = field(default_factory=lambda: list(DEFAULT_BACKGROUND))
    background_image: str | None = None
    music: str | None = None
    music_volume: int = 60
    sfx: str | None = None
    sfx_volume: int = 80
    auto_duration: float = 2.0
    wheel_duration: float = 2.5
    chinese_font: str = "Noto Serif CJK SC"
    english_font: str = "Lora"
    chinese_font_file: str | None = None
    english_font_file: str | None = None
    title_font_size: int = 24
    title_bold: bool = True
    name_font_size: int = 84
    name_bold: bool = False
    default_mode: str = "single"
    default_rule: str = "norepeat"
    default_display: str = "auto"
    window_width: int = 1280
    window_height: int = 800
    ui_scale: float = 0.0  # 0 表示自动（WSLg 下读取 Windows 缩放，其余由 Qt 处理）

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        allowed = {f for f in cls.__dataclass_fields__}
        clean = {k: v for k, v in data.items() if k in allowed}
        settings = cls(**clean)
        settings.background_color = _rgb(settings.background_color)
        settings.auto_duration = max(0.0, float(settings.auto_duration))
        settings.wheel_duration = max(0.1, float(settings.wheel_duration))
        settings.music_volume = clamp_int(settings.music_volume, 0, 100)
        settings.sfx_volume = clamp_int(settings.sfx_volume, 0, 100)
        try:
            settings.ui_scale = max(0.0, min(3.0, float(settings.ui_scale)))
        except (TypeError, ValueError):
            settings.ui_scale = 0.0
        return settings


def _rgb(value: Any) -> list[int]:
    try:
        vals = [clamp_int(int(v), 0, 255) for v in list(value)[:3]]
        if len(vals) == 3:
            return vals
    except (TypeError, ValueError):
        pass
    return list(DEFAULT_BACKGROUND)


def clamp_int(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))
