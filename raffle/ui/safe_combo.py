from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyleOptionComboBox,
    QVBoxLayout,
    QWidget,
)

from ..scale import px
from .theme import INK, LINE, MUTED, WHITE


class _ComboListWidget(QListWidget):
    chosen = Signal(int)
    cancelled = Signal()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            row = self.currentRow()
            if row >= 0:
                self.chosen.emit(row)
            return
        if event.key() == Qt.Key_Escape:
            self.cancelled.emit()
            return
        super().keyPressEvent(event)


class _ComboOverlay(QFrame):
    """在主窗口内部绘制的下拉列表，避免 WSLg/Wayland 原生弹窗位置错乱和残留。"""

    def __init__(self, combo: SafeComboBox):
        super().__init__(combo.window())
        self.combo = combo
        self.setObjectName("comboOverlay")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.list = _ComboListWidget(self)
        self.list.setFocusPolicy(Qt.StrongFocus)
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
        self.list.setStyleSheet(
            f"QListWidget {{ background: {WHITE}; color: {INK}; border: 1px solid {LINE};"
            " outline: 0; }"
            f"QListWidget::item {{ padding: {px(5)}px {px(9)}px; }}"
            f"QListWidget::item:selected {{ background: #d7e8f2; color: {INK}; }}"
            "QListWidget::item:disabled { color: #697981; }"
        )
        layout.addWidget(self.list)
        self.list.itemPressed.connect(self._choose_row)
        self.list.itemActivated.connect(self._choose_row)
        self.list.itemEntered.connect(self._hover_row)
        self.list.chosen.connect(self._choose_row)
        self.list.cancelled.connect(self.hide_popup)
        self.hide()

    def populate(self) -> None:
        self.list.clear()
        self.list.setFont(self.combo.font())
        fm = QFontMetrics(self.combo.font())
        row_h = fm.height() + px(12)
        current = self.combo.currentIndex()
        for i in range(self.combo.count()):
            item = QListWidgetItem(self.combo.itemText(i))
            item.setSizeHint(QSize(0, row_h))
            flags = self.combo.model().flags(self.combo.model().index(i, 0))
            if not (flags & Qt.ItemIsEnabled):
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            self.list.addItem(item)
        if 0 <= current < self.list.count():
            self.list.setCurrentRow(current)

    def _hover_row(self, item: QListWidgetItem) -> None:
        if item.flags() & Qt.ItemIsEnabled:
            self.list.setCurrentItem(item)

    def _choose_row(self, row_or_item) -> None:
        row = (
            self.list.row(row_or_item)
            if isinstance(row_or_item, QListWidgetItem)
            else int(row_or_item)
        )
        if row < 0 or row >= self.combo.count():
            self.hide_popup()
            return
        item = self.list.item(row)
        if item is not None and not (item.flags() & Qt.ItemIsEnabled):
            return
        self.hide_popup()
        self.combo.setCurrentIndex(row)
        self.combo.activated.emit(row)
        self.combo.textActivated.emit(self.combo.itemText(row))

    def open_popup(self) -> None:
        if self.combo.count() == 0:
            return
        window = self.combo.window()
        if self.parentWidget() is not window:
            self.setParent(window)
        self.populate()
        fm = QFontMetrics(self.combo.font())
        row_h = fm.height() + px(12)
        width = self.combo.width()
        for i in range(self.combo.count()):
            width = max(width, fm.horizontalAdvance(self.combo.itemText(i)) + px(32))
        width = min(width, window.width() - px(8))
        full_h = row_h * self.list.count() + px(4)
        height = min(full_h, px(340), max(px(80), window.height() - px(8)))
        below = self.combo.mapTo(window, QPoint(0, self.combo.height()))
        x = max(px(4), min(below.x(), window.width() - width - px(4)))
        y = below.y()
        if y + height > window.height() - px(4):
            above = self.combo.mapTo(window, QPoint(0, 0)).y() - height
            y = above if above >= px(4) else max(px(4), window.height() - height - px(4))
        self.setGeometry(x, y, width, height)
        self.raise_()
        self.show()
        self.list.setFocus()
        if self.list.currentItem() is not None:
            self.list.scrollToItem(self.list.currentItem())
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def hide_popup(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self.hide()
        if self.combo.isVisible():
            self.combo.setFocus()

    def reposition(self) -> None:
        if self.isVisible():
            self.open_popup()

    def _widget_for_pointer_event(self, obj, event) -> QWidget | None:
        """平台鼠标事件可能先发给 QWindow，用全局坐标命中真实控件再判断内外。"""
        try:
            if hasattr(event, "globalPosition"):
                pos = event.globalPosition().toPoint()
                widget = QApplication.widgetAt(pos)
                if widget is not None:
                    return widget
            if hasattr(event, "position") and isinstance(obj, QWidget):
                pos = event.position().toPoint()
                widget = QApplication.widgetAt(obj.mapToGlobal(pos))
                if widget is not None:
                    return widget
        except (AttributeError, RuntimeError):
            pass
        return obj if isinstance(obj, QWidget) else None

    def _contains_widget(self, widget: QWidget | None) -> bool:
        if widget is None:
            return False
        return (
            widget is self
            or self.isAncestorOf(widget)
            or widget is self.combo
            or self.combo.isAncestorOf(widget)
        )

    def eventFilter(self, obj, event) -> bool:
        if not self.isVisible():
            return False
        etype = event.type()
        if etype in (QEvent.Type.MouseButtonPress, QEvent.Type.TouchBegin, QEvent.Type.Wheel):
            widget = self._widget_for_pointer_event(obj, event)
            if self._contains_widget(widget):
                return False
            self.hide_popup()
        elif etype in (QEvent.Type.WindowDeactivate, QEvent.Type.Hide) and obj is self.combo.window():
            self.hide_popup()
        return False


class SafeComboBox(QComboBox):
    """QComboBox 的安全替代：使用窗口内下拉列表，不创建原生 popup 窗口。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._overlay = None

    def _get_overlay(self) -> _ComboOverlay:
        if self._overlay is None or not hasattr(self._overlay, "isVisible"):
            self._overlay = _ComboOverlay(self)
        return self._overlay

    def showPopup(self) -> None:
        overlay = self._get_overlay()
        overlay.open_popup()

    def hidePopup(self) -> None:
        if self._overlay is not None:
            self._overlay.hide_popup()

    def _edge_arrow_rect(self):
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        return self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt, QStyle.SubControl.SC_ComboBoxArrow, self
        )

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not QApplication.instance().styleSheet():
            return
        center = QPointF(self._edge_arrow_rect().center())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(MUTED), px(1.5), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPolyline(QPolygonF([
            center + QPointF(-px(4), -px(2)),
            center + QPointF(0, px(2)),
            center + QPointF(px(4), -px(2)),
        ]))
        painter.end()

    def mousePressEvent(self, event) -> None:
        if self._overlay is not None and self._overlay.isVisible():
            self._overlay.hide_popup()
            event.accept()
            return
        if self.isEditable():
            arrow = self._edge_arrow_rect()
            if arrow.contains(event.position().toPoint()):
                self.showPopup()
                event.accept()
                return
            super().mousePressEvent(event)
            return
        self.showPopup()
        event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_F4 or (
            event.key() == Qt.Key_Down and event.modifiers() & Qt.AltModifier
        ):
            self.showPopup()
            event.accept()
            return
        if event.key() == Qt.Key_Down and not self.isEditable():
            self.showPopup()
            event.accept()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event) -> None:
        if self._overlay is not None:
            self._overlay.hide_popup()
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:
        if self._overlay is not None and self._overlay.isVisible():
            self._overlay.reposition()
        super().resizeEvent(event)
