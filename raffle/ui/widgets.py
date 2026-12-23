from __future__ import annotations

import math
import random
from collections.abc import Sequence
from html import escape
from pathlib import Path
from typing import ClassVar

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QTimer, Qt, QVariantAnimation, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME
from ..models import DEFAULT_BACKGROUND, AppSettings
from ..scale import px
from .theme import GOLD, STAGE_MUTED, STAGE_TEXT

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
    """将名单、动画和揭晓结果放在同一舞台。"""

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._bg_pixmap: QPixmap | None = None
        self._bg_path: str | None = None
        self._projection = False
        self._current: QWidget | None = None
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(px(24), px(16), px(24), px(16))
        self._layout.setSpacing(px(8))

        self.header = QHBoxLayout()
        self.title_label = QLabel(settings.title, self)
        self.title_label.setTextFormat(Qt.PlainText)
        self.title_label.setWordWrap(True)
        self.title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.title_label.setStyleSheet(f"color: {STAGE_TEXT}; background: transparent;")
        self.header.addWidget(self.title_label, 1)
        self._layout.addLayout(self.header)

        body = QVBoxLayout()
        body.setSpacing(px(10))
        body.addStretch(1)

        self._presentation = QWidget()
        self._presentation_layout = QVBoxLayout(self._presentation)
        self._presentation_layout.setContentsMargins(0, 0, 0, 0)
        self._presentation_layout.setSpacing(px(10))
        self.caption = QLabel()
        self.caption.setAlignment(Qt.AlignCenter)
        self.caption.setStyleSheet(
            f"color: {STAGE_MUTED}; font-size: {px(14)}px; background: transparent;"
        )
        self.caption.hide()
        self._presentation_layout.addWidget(self.caption)
        self.mark = QFrame()
        self.mark.setStyleSheet(f"background: {GOLD}; border: 0;")
        self.mark.setFixedHeight(px(2))
        self.mark.hide()
        self._presentation_layout.addWidget(self.mark, alignment=Qt.AlignHCenter)
        self._mark_animation = QVariantAnimation(self)
        self._mark_animation.setEasingCurve(QEasingCurve.OutCubic)
        self._mark_animation.setStartValue(0)
        self._mark_animation.setEndValue(px(42))
        self._mark_animation.valueChanged.connect(self.mark.setFixedWidth)

        self._content = QVBoxLayout()
        self._presentation_layout.addLayout(self._content, 1)
        body.addWidget(self._presentation)
        self.actions = QVBoxLayout()
        self.actions.setSpacing(px(6))
        body.addLayout(self.actions)
        body.addStretch(1)
        self._body = body
        self._layout.addLayout(body, 1)

    def update_settings(self, settings: AppSettings) -> None:
        self.settings = settings
        self.title_label.setText(settings.title)
        self.title_label.setVisible(self._projection or settings.title != APP_NAME)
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

    def set_projection(self, enabled: bool) -> None:
        self._projection = enabled
        self.title_label.setVisible(enabled or self.settings.title != APP_NAME)
        inset = px(32 if enabled else 24)
        self._layout.setContentsMargins(inset, px(16), inset, px(16))
        self.update()

    def set_content(
        self, widget: QWidget, caption: str = "", *, expanded: bool = False, revealed: bool = False
    ) -> None:
        if self._current is not None:
            self._content.removeWidget(self._current)
            self._current.setParent(None)
            self._current.deleteLater()
        self._current = widget
        self._content.addWidget(widget)
        self.set_expanded(expanded)
        self.set_caption(caption, revealed=revealed)

    def set_expanded(self, expanded: bool) -> None:
        self._presentation.setMinimumHeight(0 if expanded else px(176))
        self._presentation_layout.setAlignment(Qt.Alignment() if expanded else Qt.AlignVCenter)
        self._body.setStretch(0, 0 if expanded else 1)
        self._body.setStretch(1, 1 if expanded else 0)
        self._body.setStretch(3, 0 if expanded else 1)

    def set_caption(self, caption: str, *, revealed: bool = False) -> None:
        self.caption.setText(caption)
        self.caption.setVisible(bool(caption))
        self.mark.setVisible(revealed)
        self._mark_animation.stop()
        duration = self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration)
        if revealed and duration > 0 and self.settings.auto_duration > 0:
            self._mark_animation.setDuration(min(duration, 180))
            self._mark_animation.start()
        elif revealed:
            self.mark.setFixedWidth(px(42))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        bounds = QRectF(self.rect())
        radius = 0 if self._projection else px(12)
        path = QPainterPath()
        path.addRoundedRect(bounds, radius, radius)
        painter.setClipPath(path)
        paint_stage_background(painter, bounds, self.settings, self._bg_pixmap)
        painter.end()


def paint_stage_background(
    painter: QPainter, bounds: QRectF, settings: AppSettings, image: QPixmap | None = None
) -> None:
    color = QColor(*settings.background_color)
    painter.fillRect(bounds, color)
    if image is not None and not image.isNull():
        size = image.size().scaled(bounds.size().toSize(), Qt.KeepAspectRatioByExpanding)
        target = QRectF(QPointF(), size)
        target.moveCenter(bounds.center())
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(target, image, QRectF(image.rect()))
        painter.fillRect(bounds, QColor(0, 0, 0, 153))
    elif max(color.red(), color.green(), color.blue()) > 105:
        opacity = 1 - 105 / max(color.red(), color.green(), color.blue())
        painter.fillRect(bounds, QColor(0, 0, 0, round(255 * opacity)))
    elif tuple(settings.background_color) == DEFAULT_BACKGROUND:
        # 同心弧取自转盘，浅到只在舞台留白处可见。
        center = QPointF(bounds.center().x(), bounds.top() + bounds.height() * 0.59)
        radius = min(bounds.width() * 0.29, bounds.height() * 0.72)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(179, 210, 229, 18), 1))
        painter.drawEllipse(center, radius, radius)
        painter.setPen(QPen(QColor(179, 210, 229, 11), 1))
        painter.drawEllipse(center, radius * 1.11, radius * 1.11)


class ResultLabel(QLabel):
    def __init__(self, settings: AppSettings, parent=None, *, font_size: int | None = None):
        super().__init__(parent)
        self.settings = settings
        self.font_size = settings.name_font_size if font_size is None else font_size
        self.setAlignment(Qt.AlignCenter)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setStyleSheet(f"color: {STAGE_TEXT}; background: transparent;")
        self.setFont(make_font(settings, self.font_size, bold=settings.name_bold))

    def resizeEvent(self, event) -> None:
        font = make_font(self.settings, self.font_size, bold=self.settings.name_bold)
        metrics = QFontMetrics(font)
        width = max(map(metrics.horizontalAdvance, self.text().splitlines()), default=0)
        if width > self.width() > 0:
            font.setPixelSize(max(px(18), font.pixelSize() * self.width() // width))
        if self.font() != font:
            self.setFont(font)
        super().resizeEvent(event)


class ResultsView(QTextEdit):
    """可滚动的多人结果，分组标题与姓名使用不同层级。"""

    def __init__(self, settings: AppSettings, names: Sequence[str], groups=(), parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setAccessibleName("抽签结果")
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet(
            f"QTextEdit {{ color: {STAGE_TEXT}; background: transparent; border: 1px solid transparent; }}"
            f"QTextEdit:focus {{ border-color: {GOLD}; }}"
        )
        self.document().setDocumentMargin(px(8))
        sample_count = len(groups) if groups else len(names)
        ratio = min(0.42 if groups else 0.6, 1.8 / max(1, sample_count) ** 0.5)
        size = max(18, int(settings.name_font_size * ratio))
        self.document().setDefaultFont(make_font(settings, size, bold=settings.name_bold))
        if groups:
            content = "".join(
                f'<p align="center" style="margin-top: {px(6)}px; margin-bottom: 0; color: {STAGE_MUTED};'
                f' font-family: \'{escape(self.font().family())}\'; font-size: {px(14)}px;">{escape(group["name"])}</p>'
                f'<p align="center" style="margin-top: 0; margin-bottom: {px(6)}px;">'
                f'{escape("、".join(group["members"]))}</p>'
                for group in groups
            )
        else:
            content = f'<p align="center">{escape("　".join(names))}</p>'
        self.setHtml(content)
        self.moveCursor(QTextCursor.Start)


class RollWidget(QLabel):
    """快速轮播姓名。自动模式不可跳过；手动模式由主窗口调用 stop 后指定结果。"""

    finished = Signal()

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setAlignment(Qt.AlignCenter)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setStyleSheet(f"color: {STAGE_TEXT}; background: transparent;")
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
        "#2d4d60", "#38655e", "#4a576e", "#49646f",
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
        self.setMinimumSize(px(170), px(170))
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
        size = min(w - px(16), h - px(42))
        if size <= 20:
            return
        cx, cy = w / 2, h / 2 + px(12)
        rect = QRectF(cx - size / 2, cy - size / 2, size, size)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#7792a0"), px(1)))
        p.drawEllipse(rect.adjusted(-px(5), -px(5), px(5), px(5)))
        names = self._names or ["？"]
        n = len(names)
        sector = 360.0 / n
        font = make_font(self.settings, max(10, min(20, int(size / px(21)))), bold=True)
        p.setFont(font)
        metrics = p.fontMetrics()
        # 扇区太密时保留边界，完整姓名在揭晓后显示。
        text_width = size * 0.27
        show_names = 2 * math.pi * size * 0.33 / n >= metrics.height() * 1.25
        for i, name in enumerate(names):
            path = QPainterPath()
            path.moveTo(cx, cy)
            start = self._rotation + i * sector
            path.arcTo(rect, -start, -sector)
            path.closeSubpath()
            p.setPen(QPen(QColor("#acc2cc"), 1))
            p.setBrush(QColor(self.PALETTE[i % len(self.PALETTE)]))
            p.drawPath(path)
            if show_names:
                angle = math.radians(start + sector / 2)
                x = cx + math.cos(angle) * size * 0.33
                y = cy + math.sin(angle) * size * 0.33
                text = metrics.elidedText(name, Qt.ElideRight, int(text_width))
                p.setPen(QColor(STAGE_TEXT))
                p.drawText(
                    QRectF(x - text_width / 2, y - metrics.height() / 2, text_width, metrics.height()),
                    Qt.AlignCenter | Qt.TextSingleLine, text,
                )
        p.setBrush(QColor(GOLD))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx, cy), px(6), px(6))
        pointer = QPolygonF([
            QPointF(cx, rect.top() + px(10)),
            QPointF(cx - px(10), rect.top() - px(16)),
            QPointF(cx + px(10), rect.top() - px(16)),
        ])
        p.setPen(QPen(QColor("#172a3a"), 2))
        p.drawPolygon(pointer)
        p.end()


class CardsWidget(QWidget):
    """趣味翻牌。候选人随机映射到牌背；大名单先选摞再选牌，结束后可展示全部牌。"""

    finished = Signal(list)
    picked = Signal(list)

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._all_cards: list[tuple[int, str]] = []
        self._remaining: list[tuple[int, str]] = []
        self._selected: list[tuple[int, str]] = []
        self._selected_cards: set[int] = set()
        self._need = 1
        self._stacked = False
        self._stacks: list[list[tuple[int, str]]] = []
        self._active: list[tuple[int, str]] | None = None
        self._done = False
        self._result: QWidget | None = None
        self._stack_timer = QTimer(self)
        self._stack_timer.setSingleShot(True)
        self._stack_timer.timeout.connect(self._return_to_stacks)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(px(10))
        self.prompt = QLabel("", self)
        self.prompt.setAlignment(Qt.AlignCenter)
        self.prompt.setWordWrap(True)
        self.prompt.setTextFormat(Qt.PlainText)
        self.prompt.setStyleSheet(
            f"color: {STAGE_MUTED}; background: transparent; font-size: {px(15)}px;"
        )
        self._layout.addWidget(self.prompt)
        self.board = QScrollArea()
        self.board.setFrameShape(QFrame.NoFrame)
        self.board.setWidgetResizable(True)
        self.board.setStyleSheet("QScrollArea { background: transparent; border: 0; }")
        tiles = QWidget()
        self.board.setWidget(tiles)
        self.board.viewport().setAutoFillBackground(False)
        tiles.setAutoFillBackground(False)
        self._grid = QGridLayout(tiles)
        self._grid.setSpacing(px(10))
        self._grid.setAlignment(Qt.AlignCenter)
        self._layout.addWidget(self.board, 1)

    def start(self, names: Sequence[str], need: int) -> None:
        self._stack_timer.stop()
        self.board.setEnabled(True)
        self._all_cards = list(enumerate(names))
        self._remaining = list(self._all_cards)
        self._selected = []
        self._selected_cards = set()
        self._need = max(1, int(need))
        self._done = False
        self._stacked = len(self._all_cards) > 20
        self.board.show()
        self.prompt.show()
        if self._result is not None:
            self._layout.removeWidget(self._result)
            self._result.deleteLater()
            self._result = None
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
            f"选一摞牌 · {len(self._stacks)} 摞可选 · 还需抽 {self._need - len(self._selected)} 人"
        )
        cols = min(5, max(1, len(self._stacks)))
        for i, stack in enumerate(self._stacks):
            btn = QPushButton(f"第 {i + 1} 摞\n{len(stack)} 张")
            btn.setMinimumSize(px(96), px(76))
            btn.setStyleSheet(self._card_style(False))
            btn.clicked.connect(lambda _=False, idx=i: self._open_stack(idx))
            self._grid.addWidget(btn, i // cols, i % cols)

    def _open_stack(self, idx: int) -> None:
        self._active = self._stacks[idx]
        self._build_card_board(self._active, f"第 {idx + 1} 摞：请选择一张牌")

    def _build_card_board(self, cards: list[tuple[int, str]], prompt: str) -> None:
        self._clear_board()
        self.prompt.setText(prompt)
        n = len(cards)
        cols = min(6, max(1, math.ceil(math.sqrt(n * 1.6))))
        for i, (card_id, name) in enumerate(cards):
            btn = QPushButton("◆")
            btn.setAccessibleName(f"翻开第 {i + 1} 张牌")
            btn.setMinimumSize(px(76), px(58))
            btn.setStyleSheet(self._card_style(False))
            btn.clicked.connect(
                lambda _=False, b=btn, cid=card_id, nm=name: self._pick(b, cid, nm)
            )
            self._grid.addWidget(btn, i // cols, i % cols)

    def _card_style(self, revealed: bool) -> str:
        if revealed:
            return (
                f"QPushButton, QPushButton:disabled {{ background: {GOLD}; color: #241b0e;"
                f" border: 1px solid {GOLD}; border-radius: {px(8)}px; padding: {px(6)}px; }}"
            )
        return (
            f"QPushButton {{ background: #294456; color: {STAGE_TEXT}; border: 1px solid #7894a3;"
            f" border-radius: {px(8)}px; padding: {px(6)}px; }}"
            "QPushButton:hover { background: #3b5c70; }"
            f"QPushButton:focus {{ border-color: {GOLD}; }}"
            f"QPushButton:disabled {{ background: #294456; color: {STAGE_MUTED}; }}"
        )

    def _pick(self, btn: QPushButton, card_id: int, name: str) -> None:
        if self._done or card_id in self._selected_cards:
            return
        btn.setText(name)
        btn.setFont(make_font(self.settings, 20, bold=self.settings.name_bold))
        btn.setEnabled(False)
        btn.setStyleSheet(self._card_style(True))
        self._selected.append((card_id, name))
        self._selected_cards.add(card_id)
        self._remaining = [card for card in self._remaining if card[0] != card_id]
        if len(self._selected) >= self._need:
            self._finish()
            return
        # 还需要继续抽
        if self._stacked:
            self._shuffle_remaining()
            self.board.setEnabled(False)
            self._stack_timer.start(250)
        else:
            self.prompt.setText(
                f"已抽中：{name}。请继续选牌（还需 {self._need - len(self._selected)} 人）"
            )

    def _finish(self) -> None:
        self._done = True
        self.show_results()
        self.finished.emit([name for _, name in self._selected])
        self.picked.emit([card_id for card_id, _ in self._selected])

    def _return_to_stacks(self) -> None:
        self.board.setEnabled(True)
        self._build_stacks()

    def show_results(self) -> None:
        if self._result is None:
            names = [name for _, name in self._selected]
            if len(names) == 1:
                winner = ResultLabel(self.settings)
                winner.setText(names[0])
                self._result = winner
            else:
                self._result = ResultsView(self.settings, names)
            self._layout.addWidget(self._result, 1)
        self.board.hide()
        self.prompt.hide()
        self._result.show()

    def show_all_cards(self) -> None:
        """展示全部候选人的牌面，并高亮抽中者。"""
        if self._result is not None:
            self._result.hide()
        self.board.show()
        self.prompt.show()
        self._clear_board()
        cols = min(6, max(1, math.ceil(math.sqrt(len(self._all_cards) * 1.8))))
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
                btn.setStyleSheet(self._card_style(False))
            self._grid.addWidget(btn, i // cols, i % cols)
        self.prompt.setText("全部牌面（金色为抽中者）")

    def stop_animation(self) -> None:
        pass
