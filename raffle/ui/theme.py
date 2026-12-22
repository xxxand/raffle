from __future__ import annotations

from PySide6.QtWidgets import QApplication

from ..scale import px

PAPER = "#f2f5f6"
INK = "#203442"
MUTED = "#536774"
LINE = "#c8d3da"
WHITE = "#ffffff"
GOLD = "#f4c477"
STAGE_TEXT = "#f5f8f9"
STAGE_MUTED = "#c2d4dd"


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet(f"""
        QMainWindow, QDialog {{
            background: {PAPER};
        }}
        QLabel, QCheckBox, QGroupBox {{
            color: {INK};
        }}
        QLabel[role="muted"] {{
            color: {MUTED};
        }}
        QLabel[role="heading"] {{
            font-size: {px(19)}px;
            font-weight: 700;
        }}
        QPushButton, QComboBox, QAbstractSpinBox, QLineEdit {{
            background: {WHITE};
            color: {INK};
            border: 1px solid {LINE};
            border-radius: {px(6)}px;
            min-height: {px(34)}px;
            padding: 0 {px(10)}px;
        }}
        QPushButton {{
            padding: 0 {px(13)}px;
        }}
        QPushButton:hover, QComboBox:hover, QAbstractSpinBox:hover {{
            border-color: #8da4b2;
            background: #eaf0f3;
        }}
        QPushButton:pressed, QPushButton:checked {{
            background: #dde8ed;
        }}
        QPushButton:focus, QComboBox:focus, QAbstractSpinBox:focus, QLineEdit:focus,
        QPlainTextEdit:focus, QTableView:focus {{
            border-color: #477f9d;
        }}
        QPushButton:disabled, QComboBox:disabled, QAbstractSpinBox:disabled, QLineEdit:disabled {{
            color: #697981;
            background: #e9eef0;
            border-color: #d6dfe3;
        }}
        QPushButton[role="quiet"] {{
            background: transparent;
            border-color: transparent;
        }}
        QPushButton[role="quiet"]:hover, QPushButton[role="quiet"]:checked {{
            background: #e3ebef;
        }}
        QPushButton[role="quiet"]:focus {{
            border-color: #477f9d;
        }}
        QDialogButtonBox QPushButton:default, QPushButton[role="confirm"] {{
            background: #254a5e;
            color: {WHITE};
            border-color: #254a5e;
        }}
        QDialogButtonBox QPushButton:default:hover, QPushButton[role="confirm"]:hover {{
            background: #376276;
        }}
        QDialogButtonBox QPushButton:default:disabled, QPushButton[role="confirm"]:disabled {{
            background: #e9eef0;
            color: #697981;
            border-color: #d6dfe3;
        }}
        QPushButton[role="primaryDraw"] {{
            background: {GOLD};
            color: #241b0e;
            border: 2px solid {GOLD};
            border-radius: {px(8)}px;
            font-weight: 700;
            font-size: {px(17)}px;
            min-height: {px(44)}px;
            padding: 0 {px(24)}px;
        }}
        QPushButton[role="primaryDraw"]:hover {{
            background: #ffdb9b;
        }}
        QPushButton[role="primaryDraw"]:pressed {{
            background: #e9ae59;
        }}
        QPushButton[role="primaryDraw"]:focus {{
            border-color: {WHITE};
        }}
        QPushButton[role="primaryDraw"]:disabled {{
            color: {STAGE_MUTED};
            background: #304656;
            border-color: #547082;
        }}
        QPushButton[role="onStage"] {{
            background: #243b4c;
            color: {STAGE_TEXT};
            border-color: #647e8e;
        }}
        QPushButton[role="onStage"]:hover {{
            background: #365266;
        }}
        QPushButton[role="onStage"]:focus {{
            border-color: {GOLD};
        }}
        QComboBox, QDateTimeEdit::drop-down {{
            padding-right: {px(22)}px;
        }}
        QComboBox::drop-down, QDateTimeEdit::drop-down {{
            subcontrol-origin: border;
            subcontrol-position: center right;
            width: {px(22)}px;
            border: 0;
        }}
        QComboBox QLineEdit, QAbstractSpinBox QLineEdit {{
            background: transparent;
            border: 0;
            padding: 0;
            min-height: 0;
        }}
        QPlainTextEdit, QTableView {{
            background: {WHITE};
            color: {INK};
            border: 1px solid {LINE};
            border-radius: {px(6)}px;
            selection-background-color: #d7e8f2;
            selection-color: {INK};
        }}
        QTableView {{
            alternate-background-color: #f6f9fa;
            gridline-color: #e9eef0;
        }}
        QTableView::item {{
            padding: 0 {px(7)}px;
        }}
        QHeaderView::section {{
            background: #e6edf0;
            color: {INK};
            padding: {px(7)}px {px(9)}px;
            border: 0;
            border-bottom: 1px solid {LINE};
            font-weight: 600;
        }}
        QTabWidget::pane, QGroupBox {{
            background: {WHITE};
            border: 1px solid {LINE};
            border-radius: {px(6)}px;
        }}
        QWidget#settingsPage {{
            background: {WHITE};
        }}
        QWidget#importPage {{
            background: {PAPER};
        }}
        QGroupBox {{
            margin-top: {px(10)}px;
            padding-top: {px(10)}px;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: {px(10)}px;
            padding: 0 {px(4)}px;
            font-weight: 600;
        }}
        QTabBar::tab {{
            background: #e6edf0;
            color: {MUTED};
            border-bottom: 2px solid transparent;
            padding: {px(8)}px {px(14)}px;
        }}
        QTabBar::tab:selected, QTabBar::tab:focus {{
            background: {WHITE};
            color: {INK};
            border-bottom-color: #477f9d;
        }}
        QMenu {{
            background: {WHITE};
            color: {INK};
            border: 1px solid {LINE};
            padding: {px(4)}px;
        }}
        QMenu::item {{
            padding: {px(7)}px {px(24)}px;
        }}
        QMenu::item:selected {{
            background: #e3ebef;
        }}
        QMenu::item:disabled {{
            color: #697981;
        }}
        QMenu::separator {{
            height: 1px;
            background: {LINE};
            margin: {px(4)}px {px(8)}px;
        }}
        QScrollBar:vertical, QScrollBar:horizontal {{
            background: transparent;
            width: {px(10)}px;
            height: {px(10)}px;
        }}
        QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
            background: #8299a6;
            border-radius: {px(3)}px;
            min-height: {px(24)}px;
            min-width: {px(24)}px;
        }}
        QScrollBar::handle:hover {{
            background: #507083;
        }}
        QScrollBar::add-line, QScrollBar::sub-line {{
            width: 0;
            height: 0;
        }}
        QScrollBar::add-page, QScrollBar::sub-page {{
            background: transparent;
        }}
    """)
