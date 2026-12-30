"""对话框的中文控件与文件操作。"""

import csv
import os
import re
import sqlite3
import sys
from functools import wraps
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListView,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .files import export


def guarded(func):
    @wraps(func)
    def call(self, *args):
        try:
            return func(self, *args)
        except (
            ValueError,
            OSError,
            KeyError,
            TypeError,
            sqlite3.Error,
            re.error,
            BadZipFile,
            csv.Error,
            ParseError,
            RuntimeError,
        ) as exc:
            QMessageBox.warning(self, "操作未完成", str(exc))

    return call


def ask(parent, title, body):
    box = QMessageBox(QMessageBox.Icon.Question, title, "", parent=parent)
    box.setTextFormat(Qt.PlainText)
    box.setText(body)
    yes = box.addButton("确认", QMessageBox.AcceptRole)
    box.setDefaultButton(box.addButton("取消", QMessageBox.RejectRole))
    box.exec()
    return box.clickedButton() == yes


def button(text, callback):
    b = QPushButton(text)
    b.setAutoDefault(False)
    b.clicked.connect(lambda: callback())
    return b


class WslComboBox(QComboBox):
    """在所属窗口内展开列表，避免 WSLg 在菜单关闭后保留原生弹窗。"""

    def __init__(self):
        super().__init__()
        self._view = view = QListView(self)
        view.hide()
        view.setModel(self.model())
        view.setUniformItemSizes(True)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        view.setMouseTracking(True)
        view.entered.connect(view.setCurrentIndex)
        view.pressed.connect(self.choose)
        view.setStyleSheet("""
            QListView {background:white; color:#16194d; border:1px solid #cfd3e3;
                selection-background-color:#e2e6ff; selection-color:#16194d; outline:0}
            QListView::item {min-height:32px; padding:0 6px}
        """)

    def view(self):
        return self._view

    def choose(self, index):
        if index.isValid() and index.flags() & Qt.ItemIsEnabled:
            self.hidePopup()
            self.setCurrentIndex(index.row())
            self.activated.emit(index.row())
            self.textActivated.emit(self.currentText())

    def showPopup(self):
        view = self._view
        rows = sum(not view.isRowHidden(i) for i in range(self.count()))
        if not rows:
            return
        window = self.window()
        view.setParent(window)
        view.setFont(self.font())
        pos = self.mapTo(window, QPoint())
        below = window.height() - pos.y() - self.height()
        height = min(view.sizeHintForRow(0) * min(rows, 10) + 2, max(pos.y(), below))
        width = min(window.width(), max(self.width(), view.sizeHintForColumn(0) + 24))
        x = max(0, min(pos.x(), window.width() - width))
        y = pos.y() + self.height() if height <= below else pos.y() - height
        view.setGeometry(x, y, width, height)
        view.show()
        view.raise_()
        view.setFocus()
        view.setCurrentIndex(self.model().index(self.currentIndex(), 0))
        view.scrollTo(view.currentIndex())
        QApplication.instance().installEventFilter(self)

    def hidePopup(self):
        QApplication.instance().removeEventFilter(self)
        if self._view.hasFocus():
            self.setFocus()
        self._view.hide()
        super().hidePopup()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self._view.isVisible():
                self.hidePopup()
            else:
                self.showPopup()
        else:
            super().mousePressEvent(event)

    def eventFilter(self, obj, event):
        kind = event.type()
        view = self._view
        if (
            obj is view
            and kind in (QEvent.ShortcutOverride, QEvent.KeyPress)
            and event.key() in (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter)
        ):
            event.accept()
            if kind == QEvent.KeyPress:
                if event.key() == Qt.Key_Escape:
                    self.hidePopup()
                else:
                    self.choose(view.currentIndex())
            return True
        # 平台先把点击发给 QWindow，等事件到达实际控件再判断是否点在列表外。
        if isinstance(obj, QWidget) and kind in (
            QEvent.MouseButtonPress,
            QEvent.TouchBegin,
            QEvent.Wheel,
        ):
            if obj not in (self, view) and not view.isAncestorOf(obj):
                self.hidePopup()
        elif (
            (kind in (QEvent.WindowDeactivate, QEvent.Resize) and obj is self.window())
            or (kind in (QEvent.Hide, QEvent.Move) and obj is self)
            or (
                kind == QEvent.FocusOut
                and obj is view
                and event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason)
            )
        ):
            self.hidePopup()
        return False


def combo(items):
    wsl = sys.platform == "linux" and (
        os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP")
    )
    c = WslComboBox() if wsl else QComboBox()
    c.addItems(items)
    c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(5)
    return c


def number(value=1, minimum=1, maximum=9999):
    field = QSpinBox()
    field.setRange(minimum, maximum)
    field.setValue(value)
    return field


def line(*widgets):
    layout = QHBoxLayout()
    for widget in widgets:
        if widget is None:
            layout.addStretch()
        else:
            layout.addWidget(QLabel(widget) if isinstance(widget, str) else widget)
    return layout


class Panel(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setStyleSheet("""
            QDialog {background:#f5f6fb;color:#202443}
            QLabel {color:#252a49;font-size:14px}
            QLineEdit,QComboBox,QSpinBox,QDateEdit,QPlainTextEdit {
                background:white;color:#1f2342;border:1px solid #cfd3e3;
                border-radius:6px;padding:7px 9px;font-size:14px
            }
            QPushButton {
                background:#e8eafa;color:#20244d;border:0;border-radius:7px;
                padding:9px 14px;font-size:14px
            }
            QPushButton:hover {background:#d9def7}
            QTableWidget {background:white;color:#202443;gridline-color:#e1e4ef;
                alternate-background-color:#f5f6fb;font-size:14px}
            QHeaderView::section {background:#e8eafa;color:#24294e;padding:8px;
                border:0;font-size:14px;font-weight:600}
            QScrollBar:vertical {background:#eceef6;width:12px;border-radius:6px}
            QScrollBar::handle:vertical {background:#b7bdd8;border-radius:6px;min-height:28px}
        """)
        self.root = QVBoxLayout(self)
        self.root.setSpacing(12)
        self.root.setContentsMargins(20, 18, 20, 18)
        screen = parent.screen().availableGeometry()
        self.resize(min(820, screen.width() - 40), min(580, screen.height() - 80))

    def footer(self, label="确定", callback=None):
        self.root.addLayout(
            line(
                None,
                button("取消", self.reject),
                button(label, callback or self.accept),
            )
        )


class Table(QTableWidget):
    def __init__(self, headers):
        super().__init__(0, len(headers))
        self.headers = headers
        self.setHorizontalHeaderLabels(headers)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setAlternatingRowColors(True)

    def fill(self, rows):
        self.clearSelection()
        self.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                item = QTableWidgetItem(str(value))
                item.setToolTip(str(value))
                self.setItem(i, j, item)

    def indices(self):
        return sorted(index.row() for index in self.selectionModel().selectedRows())


def export_dialog(parent, title, headers, rows):
    if not rows:
        raise ValueError("没有可导出的数据。")
    filters = "Excel (*.xlsx);;CSV (*.csv);;文本 (*.txt);;Word (*.docx);;JSON (*.json)"
    path, selected = QFileDialog.getSaveFileName(parent, title, title, filters)
    if path:
        if not path.lower().endswith((".csv", ".txt", ".xlsx", ".json", ".docx")):
            path += selected.split("*")[1][:-1]
        export(path, headers, rows)
        QMessageBox.information(parent, "导出完成", f"共导出 {len(rows)} 行。")
