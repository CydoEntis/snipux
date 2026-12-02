"""The bar while steps are recorded: how many, take one, undo, finish."""

from __future__ import annotations

import math

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QFontMetricsF, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QWidget

from snipux import glass
from snipux.design import tokens

from .actionbutton import _ActionButton
from .buttons import _Divider
from .labelled import _TextButton
from .painting import paint_bar_glass
from .readout import _Readout


class StepsBar(QWidget):
    """It takes no focus: the keyboard is the program's that is shown."""

    finishClicked = pyqtSignal()
    takeClicked = pyqtSignal()
    undoClicked = pyqtSignal()
    discardClicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("Snipux steps")
        self.glass = glass.Glass(self)
        self._build()
        self.show_count(0)

    def show_count(self, count: int) -> None:
        self._message.setText("1 step" if count == 1 else f"{count} steps")
        self.undo_button.set_enabled(count > 0)

    def _build(self) -> None:
        metric = tokens.FlowMetric
        border = (metric.ROW_H - metric.BTN - 2 * metric.PAD) // 2
        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            metric.PAD, metric.PAD + border, metric.PAD, metric.PAD + border
        )
        layout.setSpacing(metric.GROUP_GAP)
        self.finish_button = _ActionButton("Finish", parent=self)
        self.finish_button.clicked.connect(self.finishClicked)
        self._message = _Readout(self)
        longest = QFontMetricsF(self._message.font()).horizontalAdvance("888 steps")
        self._message.setFixedWidth(math.ceil(longest) + metric.PAD)
        self.take_button = self._text_button("Take step", self.takeClicked)
        self.undo_button = self._text_button("Undo", self.undoClicked)
        self.discard_button = self._text_button("Discard", self.discardClicked)
        for widget in (
            self.finish_button, _Divider(self), self._message, _Divider(self),
            self.take_button, self.undo_button, self.discard_button,
        ):
            layout.addWidget(widget)
        self.setFixedHeight(metric.ROW_H)
        self.adjustSize()

    def _text_button(self, text: str, clicked) -> _TextButton:
        button = _TextButton(text, self)
        button.clicked.connect(clicked)
        return button

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        paint_bar_glass(
            painter, self.glass, rect, tokens.FlowMetric.RADIUS, live=False
        )
        painter.end()
