"""投影区、单指针转盘与互动翻牌。"""

import math
import secrets

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QScrollArea,
    QWidget,
)

from .widgets import Panel, button, line


def serif(size, bold=False):
    font = QFont()
    font.setFamilies(
        ["Lora", "Noto Serif SC", "Noto Serif CJK SC", "Songti SC", "SimSun"]
    )
    font.setPixelSize(max(1, int(size)))
    font.setBold(bold)
    return font


class Background(QWidget):
    pixmap = None
    color = "#04055f"

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(self.color))
        if self.pixmap and not self.pixmap.isNull():
            pic = self.pixmap
            factor = max(self.width() / pic.width(), self.height() / pic.height())
            w, h = self.width() / factor, self.height() / factor
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawPixmap(
                QRectF(self.rect()),
                pic,
                QRectF((pic.width() - w) / 2, (pic.height() - h) / 2, w, h),
            )
            painter.fillRect(self.rect(), QColor(0, 0, 35, 75))
        painter.end()


class Stage(QWidget):
    title = "抽签助手"
    text = ""
    size_limit = 0
    wheel = None
    angle = 0

    def show_text(self, text):
        self.text = text
        self.wheel = None
        self.update()

    def make_wheel(self, people):
        self.wheel = QPixmap(1200, 1200)
        self.wheel.fill(Qt.transparent)
        painter = QPainter(self.wheel)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(600, 600)
        colors = ["#ffdf98", "#fff4da", "#90cfc9", "#b6b5ee"]
        step = 360 / len(people)
        painter.setFont(serif(min(54, 2600 / len(people))))
        painter.setPen(Qt.NoPen)
        for i, person in enumerate(people):
            painter.save()
            painter.rotate(i * step)
            color = colors[i % 4]
            if i and i == len(people) - 1 and i % 4 == 0:
                color = "#f5b7af"
            painter.setBrush(QColor(color))
            painter.drawPie(
                -579,
                -579,
                1158,
                1158,
                round((90 - step / 2) * 16),
                max(1, math.ceil(step * 16)),
            )
            if len(people) <= 80:
                painter.rotate(-90)
                painter.setPen(QColor("#15164e"))
                painter.drawText(
                    110,
                    -55,
                    370,
                    110,
                    Qt.AlignRight | Qt.AlignVCenter,
                    painter.fontMetrics().elidedText(
                        person["name"], Qt.ElideRight, 365
                    ),
                )
            painter.restore()
        painter.setPen(QPen(QColor("#fcdb92"), 12))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(-587, -587, 1174, 1174)
        painter.setBrush(QColor("#10125c"))
        painter.drawEllipse(-62, -62, 124, 124)
        painter.end()

    def fitted(self, painter, text, rect, size, color):
        flags = Qt.AlignCenter | Qt.TextWrapAnywhere
        size = int(size)
        while size > 10:
            font = serif(size, text == self.title)
            if (
                QFontMetrics(font).boundingRect(rect.toRect(), flags, text).height()
                <= rect.height()
            ):
                break
            size = int(size * 0.9)
        painter.setFont(serif(max(10, size), text == self.title))
        painter.setPen(QColor(color))
        painter.drawText(rect, flags, text)

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if self.wheel:
            size = min(h * 0.77, w * 0.88)
            p.translate(w / 2, h * 0.41)
            p.save()
            p.rotate(self.angle)
            p.drawPixmap(
                QRectF(-size / 2, -size / 2, size, size),
                self.wheel,
                QRectF(self.wheel.rect()),
            )
            p.restore()
            p.setBrush(QColor("#e84e43"))
            p.setPen(QPen(QColor("#fff2ca"), 2))
            y = -size / 2
            p.drawPolygon(
                QPolygonF(
                    [
                        QPointF(-size * 0.035, y),
                        QPointF(size * 0.035, y),
                        QPointF(0, y + size * 0.073),
                    ]
                )
            )
            p.resetTransform()
            self.fitted(
                p, self.text, QRectF(0, h * 0.81, w, h * 0.19), h * 0.12, "white"
            )
        else:
            self.fitted(
                p,
                self.title,
                QRectF(w * 0.04, h * 0.08, w * 0.92, h * 0.32),
                min(h * 0.14, w * 0.09),
                "#ffe3aa",
            )
            p.translate(w / 2, h * 0.46)
            p.setPen(QPen(QColor(255, 224, 164, 145), 1))
            p.drawLine(-int(w * 0.115), 0, -17, 0)
            p.drawLine(17, 0, int(w * 0.115), 0)
            p.save()
            p.rotate(45)
            p.drawRect(-5, -5, 10, 10)
            p.restore()
            p.resetTransform()
            self.fitted(
                p,
                self.text,
                QRectF(w * 0.03, h * 0.49, w * 0.94, h * 0.49),
                self.size_limit or min(h * 0.215, w * 0.115),
                "white",
            )
        p.end()


class Cards(Panel):
    """牌位在选择前洗好。全部选择完成后才展示牌面。"""

    per_pile = 18

    def __init__(self, parent, groups, count, repeat):
        super().__init__(parent, "趣味翻牌")
        self.setStyleSheet("""
            QDialog {background:#090b48}
            QLabel {color:#fff1cf;font-size:17px}
            QScrollArea, QWidget#board {background:transparent;border:0}
            QPushButton {background:#292d79;border:1px solid #ddc18b;color:#ffe8b4;
                         border-radius:8px;padding:8px;font-size:16px}
            QPushButton:hover {background:#464998}
            QPushButton:disabled {color:#9497c6;border-color:#575a92}
            QPushButton[chosen=true] {background:#ffdc90;color:#17194a}
        """)
        self.groups = list(groups.items())
        self.count = count
        self.repeat = repeat
        self.winners = []
        self.decks = []
        self.caption = QLabel()
        self.caption.setTextFormat(Qt.PlainText)
        self.back = button("返回选摞", self.piles)
        self.root.addLayout(line(self.caption, None, self.back))
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.root.addWidget(self.area)
        self.new_deck()

    def new_deck(self):
        self.group, people = self.groups[len(self.winners) // self.count]
        self.deck = people.copy()
        secrets.SystemRandom().shuffle(self.deck)
        self.chosen = set()
        self.decks.append((self.deck, self.chosen))
        self.piles()

    def grid(self):
        board = QWidget()
        board.setObjectName("board")
        self.area.setWidget(board)
        self.layout_cards = QGridLayout(board)
        self.layout_cards.setSpacing(12)

    def tile(self, index, text, callback):
        b = button(text, callback)
        b.setMinimumHeight(88)
        self.layout_cards.addWidget(b, index // 6, index % 6)
        return b

    def piles(self):
        if len(self.deck) <= self.per_pile:
            self.cards(0)
            return
        self.grid()
        self.back.hide()
        self.caption.setText(f"{self.group}　请选择一摞")
        for i, start in enumerate(range(0, len(self.deck), self.per_pile)):
            remaining = sum(
                j not in self.chosen
                for j in range(start, min(start + self.per_pile, len(self.deck)))
            )
            b = self.tile(
                i,
                f"第 {i + 1} 摞\n余 {remaining} 张",
                lambda start=start: self.cards(start),
            )
            b.setEnabled(remaining > 0)

    def cards(self, start):
        self.grid()
        self.back.setVisible(len(self.deck) > self.per_pile)
        self.caption.setText(
            f"{self.group}　请选第 {len(self.winners) + 1} / {self.count * len(self.groups)} 张牌"
        )
        for i in range(start, min(start + self.per_pile, len(self.deck))):
            b = self.tile(
                i - start,
                "已选" if i in self.chosen else f"◇\n{i + 1}",
                lambda i=i: self.choose(i),
            )
            b.setEnabled(i not in self.chosen)

    def choose(self, i):
        if i in self.chosen:
            return
        self.chosen.add(i)
        self.winners.append(self.deck[i])
        if len(self.winners) == self.count * len(self.groups):
            self.accept()
        elif self.repeat or len(self.winners) % self.count == 0:
            self.new_deck()
        else:
            self.piles()

    def reveal(self, all_cards):
        self.grid()
        self.caption.setText("全部牌面" if all_cards else "抽中结果")
        self.back.hide()
        n = 0
        for deck, chosen in self.decks:
            for i, p in enumerate(deck):
                if not all_cards and i not in chosen:
                    continue
                b = self.tile(n, "◇", lambda: None)
                b.setProperty("chosen", i in chosen)
                b.style().unpolish(b)
                b.style().polish(b)
                name = p["name"].replace("&", "&&")
                label = f"{p['group_name']}\n{name}" if p["group_name"] else name
                QTimer.singleShot(
                    min(600, n * 35), b, lambda b=b, label=label: b.setText(label)
                )
                n += 1
        self.root.addWidget(button("完成", self.accept))
        self.exec()
