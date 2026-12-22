from __future__ import annotations

import math
import random
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..models import AppSettings
from ..scale import px

_FONT_CACHE: dict[str, list[str]] = {}


def load_font_file(path: str | Path) -> list[str]:
    """加载字体文件并返回字体族名称列表；失败返回空列表。"""
    resolved = Path(path).expanduser().resolve()
    p = str(resolved)
    try:
        mtime = resolved.stat().st_mtime_ns
    except OSError:
        mtime = 0
    key = f"{p}:{mtime}"
    if key in _FONT_CACHE:
        return list(_FONT_CACHE[key])
    families: list[str] = []
    if resolved.is_file():
        try:
            font_id = QFontDatabase.addApplicationFont(p)
            if font_id != -1:
                families = list(QFontDatabase.applicationFontFamilies(font_id))
        except Exception:  # noqa: BLE001
            families = []
    _FONT_CACHE[key] = families
    return families


def load_settings_fonts(settings: AppSettings) -> None:
    for path in (settings.chinese_font_file, settings.english_font_file):
        if path:
            load_font_file(path)


def available_font_families() -> list[str]:
    try:
        return sorted(set(QFontDatabase.families()))
    except Exception:  # noqa: BLE001
        return []


def make_font(settings: AppSettings, size: int, bold: bool = False) -> QFont:
    font = QFont(settings.chinese_font)
    font.setFamilies([settings.english_font, settings.chinese_font, "Noto Serif CJK SC", "SimSun", "Songti SC", "serif"])
    font.setPixelSize(max(8, px(size)))
    font.setBold(bold)
    return font


class StageWidget(QWidget):
    """主舞台：绘制背景图/背景色与标题，中央承载展示组件。"""

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._bg_pixmap: QPixmap | None = None
        self._bg_path: str | None = None
        self.title_label = QLabel(settings.title, self)
        self.title_label.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
        self.title_label.setStyleSheet("color: white; background: transparent;")
        self.title_label.setMinimumHeight(px(84))
        self.content = QWidget(self)
        self.content.setStyleSheet("background: transparent;")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(px(24), 0, px(24), px(24))
        self.content_layout.setSpacing(px(12))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(px(24), px(18), px(24), px(12))
        layout.setSpacing(px(4))
        layout.addWidget(self.title_label)
        layout.addWidget(self.content, 1)
        self._current: QWidget | None = None

    def update_settings(self, settings: AppSettings) -> None:
        self.settings = settings
        self.title_label.setText(settings.title)
        self.title_label.setFont(
            make_font(settings, settings.title_font_size, bold=settings.title_bold)
        )
        if self._bg_path != settings.background_image:
            self._bg_path = settings.background_image
            self._bg_pixmap = None
            if settings.background_image:
                pix = QPixmap(settings.background_image)
                if not pix.isNull():
                    self._bg_pixmap = pix
        self.update()

    def set_content(self, widget: QWidget) -> None:
        if self._current is not None:
            self.content_layout.removeWidget(self._current)
            self._current.setParent(None)
            self._current.deleteLater()
        self._current = widget
        self.content_layout.addWidget(widget, 1)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        r, g, b = self.settings.background_color
        painter.fillRect(self.rect(), QColor(r, g, b))
        if self._bg_pixmap and not self._bg_pixmap.isNull():
            pix = self._bg_pixmap.scaled(
                self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            x = (self.width() - pix.width()) // 2
            y = (self.height() - pix.height()) // 2
            painter.setOpacity(0.75)
            painter.drawPixmap(x, y, pix)
            painter.setOpacity(0.35)
            painter.fillRect(self.rect(), QColor(0, 0, 0))
            painter.setOpacity(1.0)
        painter.end()


class ResultLabel(QLabel):
    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setStyleSheet("color: white; background: transparent;")
        self.apply_font(settings.name_font_size)

    def apply_font(self, size: int) -> None:
        self.setFont(make_font(self.settings, size, bold=self.settings.name_bold))

    def show_names(self, names: Sequence[str], prefix: str = "") -> None:
        count = len(names)
        size = self.settings.name_font_size
        if count > 1:
            size = int(max(26, size * min(0.8, 1.6 / (count ** 0.5))))
        self.apply_font(size)
        text = "\n".join(names)
        if prefix:
            text = f"{prefix}\n{text}"
        self.setText(text)


class RollWidget(QLabel):
    """快速轮播姓名。自动模式不可跳过；手动模式由主窗口调用 stop 后指定结果。"""

    finished = Signal()

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setStyleSheet("color: white; background: transparent;")
        self.apply_font(settings.name_font_size)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._names: list[str] = []
        self._manual = False
        self._remaining_ms = 0
        self._tick_ms = 60

    def apply_font(self, size: int) -> None:
        self.setFont(make_font(self.settings, size, bold=self.settings.name_bold))

    def start_rolling(self, names: Sequence[str], duration_ms: int, manual: bool = False) -> None:
        self._names = list(names) or ["？"]
        self._manual = manual
        self._remaining_ms = max(0, int(duration_ms))
        self._timer.stop()
        if not manual and self._remaining_ms == 0:
            self.finished.emit()
            return
        self._timer.start(self._tick_ms)
        self._tick()

    def _tick(self) -> None:
        if self._names:
            self.setText(random.choice(self._names))
        if self._manual:
            return
        self._remaining_ms -= self._tick_ms
        if self._remaining_ms <= 0:
            self._timer.stop()
            self.finished.emit()

    def stop_rolling(self) -> None:
        self._timer.stop()

    def is_rolling(self) -> bool:
        return self._timer.isActive()


class WheelWidget(QWidget):
    """单指针转盘：每个扇形等概率，指针固定朝上，旋转至选中项。"""

    finished = Signal()

    PALETTE: ClassVar[list[str]] = [
        "#e63946", "#f4a261", "#2a9d8f", "#457b9d", "#8338ec",
        "#ffbe0b", "#fb5607", "#3a86ff", "#06d6a0", "#ef476f",
    ]

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._names: list[str] = []
        self._rotation = 0.0
        self._start_rotation = 0.0
        self._target_rotation = 0.0
        self._selected_index = 0
        self._animating = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._elapsed = 0.0
        self._duration = 2500.0
        self.setMinimumSize(px(420), px(380))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def start_spin(self, names: Sequence[str], selected_index: int, duration_ms: int) -> None:
        self._names = list(names)
        self._selected_index = selected_index % max(1, len(self._names))
        n = max(1, len(self._names))
        sector = 360.0 / n
        selected_center = self._selected_index * sector + sector / 2
        # 指针在正上方（-90°）。逆时针/顺时针均可，只要最终对齐。
        target_mod = (-90.0 - selected_center) % 360.0
        current = self._rotation % 360.0
        # 顺时针增加角度，至少转 5 圈且末态为目标余角
        delta = (target_mod - current) % 360.0
        self._start_rotation = self._rotation
        self._target_rotation = self._rotation + 360.0 * 5 + delta
        self._duration = max(100.0, duration_ms)
        self._elapsed = 0.0
        self._animating = True
        self._timer.start(16)

    def _tick(self) -> None:
        self._elapsed += 16.0
        t = min(1.0, self._elapsed / self._duration)
        eased = 1.0 - (1.0 - t) ** 3
        self._rotation = self._start_rotation + (self._target_rotation - self._start_rotation) * eased
        self.update()
        if t >= 1.0:
            self._timer.stop()
            self._animating = False
            self._rotation = self._target_rotation % 360.0
            self.update()
            self.finished.emit()

    def stop_animation(self) -> None:
        self._timer.stop()
        self._animating = False

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        size = min(w, h) - px(28)
        if size <= 20:
            return
        cx, cy = w / 2, h / 2 + px(8)
        rect = QRectF(cx - size / 2, cy - size / 2, size, size)
        names = self._names or ["？"]
        n = len(names)
        sector = 360.0 / n
        for i, name in enumerate(names):
            color = QColor(self.PALETTE[i % len(self.PALETTE)])
            path = QPainterPath()
            path.moveTo(cx, cy)
            start = self._rotation + i * sector
            path.arcTo(rect, -start, -sector)
            path.closeSubpath()
            p.setPen(QPen(QColor(255, 255, 255, 130), 1.5))
            p.setBrush(color)
            p.drawPath(path)
            # 文字
            angle = math.radians(start + sector / 2)
            tx = cx + math.cos(angle) * size * 0.33
            ty = cy - math.sin(angle) * size * 0.33
            p.save()
            p.translate(tx, ty)
            p.rotate(-math.degrees(angle) + 180 if False else 0)
            font = make_font(
                self.settings,
                max(11, min(24, int(size / 26))),
                bold=self.settings.name_bold,
            )
            p.setFont(font)
            p.setPen(QColor("white"))
            text = name if len(name) <= 12 else name[:11] + "…"
            p.drawText(QRectF(-px(70), -px(18), px(140), px(36)), Qt.AlignCenter, text)
            p.restore()
        # 外圈
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("white"), px(5)))
        p.drawEllipse(rect)
        # 中心
        p.setBrush(QColor(255, 255, 255))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx, cy), px(13), px(13))
        # 顶部指针
        pointer = QPolygonF([
            QPointF(cx, cy - size / 2 - px(2)),
            QPointF(cx - px(16), cy - size / 2 - px(32)),
            QPointF(cx + px(16), cy - size / 2 - px(32)),
        ])
        p.setBrush(QColor("#ffd166"))
        p.setPen(QPen(QColor("#222222"), 2))
        p.drawPolygon(pointer)
        p.end()


class CardsWidget(QWidget):
    """趣味翻牌。候选人随机映射到牌背；大名单先选摞再选牌，结束后可展示全部牌。"""

    finished = Signal(list)

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._all_cards: list[tuple[int, str]] = []
        self._remaining: list[tuple[int, str]] = []
        self._selected: list[str] = []
        self._selected_cards: set[int] = set()
        self._need = 1
        self._stacked = False
        self._stacks: list[list[tuple[int, str]]] = []
        self._active: list[tuple[int, str]] | None = None
        self._done = False
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(px(10))
        self.prompt = QLabel("", self)
        self.prompt.setAlignment(Qt.AlignCenter)
        self.prompt.setStyleSheet("color: white; background: transparent;")
        self.prompt.setFont(make_font(settings, 24, bold=True))
        self._layout.addWidget(self.prompt)
        self.board = QWidget(self)
        self.board.setStyleSheet("background: transparent;")
        self._grid = QGridLayout(self.board)
        self._grid.setSpacing(px(12))
        self._grid.setAlignment(Qt.AlignCenter)
        self._layout.addWidget(self.board, 1)
        self.actions = QHBoxLayout()
        self.show_all_btn = QPushButton("展示所有牌")
        self.show_all_btn.setVisible(False)
        self.show_all_btn.clicked.connect(self.show_all_cards)
        self.actions.addStretch(1)
        self.actions.addWidget(self.show_all_btn)
        self.actions.addStretch(1)
        self._layout.addLayout(self.actions)

    def start(self, names: Sequence[str], need: int) -> None:
        self._all_cards = list(enumerate(names))
        self._remaining = list(self._all_cards)
        self._selected = []
        self._selected_cards = set()
        self._need = max(1, int(need))
        self._done = False
        self._stacked = len(self._all_cards) > 20
        self.show_all_btn.setVisible(False)
        self._shuffle_remaining()
        if self._stacked:
            self._build_stacks()
        else:
            self._active = list(self._remaining)
            self._build_card_board(self._active, "点击牌面翻牌")

    def _shuffle_remaining(self) -> None:
        # SystemRandom 打乱，保证牌位与姓名映射不可预测
        import secrets
        for i in range(len(self._remaining) - 1, 0, -1):
            j = secrets.randbelow(i + 1)
            self._remaining[i], self._remaining[j] = self._remaining[j], self._remaining[i]

    def _clear_board(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()

    def _build_stacks(self) -> None:
        self._clear_board()
        size = 12
        self._active = None
        self._stacks = [
            self._remaining[i : i + size] for i in range(0, len(self._remaining), size)
        ]
        self.prompt.setText(
            f"名单较多，共 {len(self._stacks)} 摞牌，请先选择一摞（还需抽 {self._need - len(self._selected)} 人）"
        )
        cols = min(5, max(1, len(self._stacks)))
        for i, stack in enumerate(self._stacks):
            btn = QPushButton(f"第 {i + 1} 摞\n{len(stack)} 张")
            btn.setMinimumSize(px(130), px(100))
            btn.setFont(make_font(self.settings, 20, bold=True))
            btn.setStyleSheet(
                "QPushButton { background: #1d3557; color: white; border: 3px solid #ffd166;"
                f" border-radius: 12px; padding: {px(8)}px; }}"
                "QPushButton:hover { background: #2a4d7a; }"
            )
            btn.clicked.connect(lambda _=False, idx=i: self._open_stack(idx))
            self._grid.addWidget(btn, i // cols, i % cols)

    def _open_stack(self, idx: int) -> None:
        self._active = self._stacks[idx]
        self._build_card_board(self._active, f"第 {idx + 1} 摞：请选择一张牌")

    def _build_card_board(self, cards: list[tuple[int, str]], prompt: str) -> None:
        self._clear_board()
        self.prompt.setText(prompt)
        n = len(cards)
        cols = min(8, max(1, math.ceil(math.sqrt(n * 1.6))))
        for i, (card_id, name) in enumerate(cards):
            btn = QPushButton("?")
            btn.setMinimumSize(px(96), px(64))
            btn.setFont(make_font(self.settings, 24, bold=True))
            btn.setStyleSheet(self._card_style(False))
            btn.clicked.connect(
                lambda _=False, b=btn, cid=card_id, nm=name: self._pick(b, cid, nm)
            )
            self._grid.addWidget(btn, i // cols, i % cols)

    def _card_style(self, revealed: bool) -> str:
        if revealed:
            return (
                "QPushButton { background: #ffd166; color: #111111; border: 3px solid #fff3c4;"
                f" border-radius: 10px; padding: {px(6)}px; }}"
            )
        return (
            "QPushButton { background: #16204f; color: #f4f4f4; border: 3px solid #7aa2e3;"
            f" border-radius: 10px; padding: {px(6)}px; font-size: {px(26)}px; }}"
            "QPushButton:hover { background: #26377a; }"
        )

    def _pick(self, btn: QPushButton, card_id: int, name: str) -> None:
        if self._done or card_id in self._selected_cards:
            return
        btn.setText(name)
        btn.setFont(make_font(self.settings, 20, bold=self.settings.name_bold))
        btn.setEnabled(False)
        btn.setStyleSheet(self._card_style(True))
        self._selected.append(name)
        self._selected_cards.add(card_id)
        self._remaining = [card for card in self._remaining if card[0] != card_id]
        if len(self._selected) >= self._need:
            self._finish()
            return
        # 还需要继续抽
        if self._stacked:
            self._shuffle_remaining()
            QTimer.singleShot(250, self._build_stacks)
        else:
            self.prompt.setText(
                f"已抽中：{name}。请继续选牌（还需 {self._need - len(self._selected)} 人）"
            )

    def _finish(self) -> None:
        self._done = True
        self.show_all_btn.setVisible(True)
        self.prompt.setText("抽签结果：" + "、".join(self._selected))
        self.finished.emit(list(self._selected))

    def show_all_cards(self) -> None:
        """展示全部候选人的牌面，并高亮抽中者。"""
        self._clear_board()
        cols = min(10, max(1, math.ceil(math.sqrt(len(self._all_cards) * 1.8))))
        for i, (card_id, name) in enumerate(self._all_cards):
            btn = QPushButton(name)
            btn.setMinimumSize(px(86), px(52))
            btn.setEnabled(False)
            btn.setFont(
                make_font(
                    self.settings,
                    14,
                    bold=(card_id in self._selected_cards) or self.settings.name_bold,
                )
            )
            if card_id in self._selected_cards:
                btn.setStyleSheet(self._card_style(True))
            else:
                btn.setStyleSheet(
                    "QPushButton { background: #22305f; color: #dfe8ff; border: 2px solid #5470c6;"
                    f" border-radius: 8px; padding: {px(4)}px; }}"
                    "QPushButton:disabled { color: #dfe8ff; }"
                )
            self._grid.addWidget(btn, i // cols, i % cols)
        self.prompt.setText("全部牌面（金色为抽中者）")

    def stop_animation(self) -> None:
        pass
