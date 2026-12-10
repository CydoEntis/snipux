"""The bar while steps are recorded: how many, take one, undo, finish."""

from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QFontMetricsF, QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from snipux import glass
from snipux.design import tokens
from snipux.i18n import ntr, tr

from .actionbutton import _ActionButton
from .buttons import _Divider
from .labelled import _TextButton
from .painting import paint_bar_glass
from .readout import _Readout


class StepsBar(QWidget):
    """It takes no focus: the keyboard is the program's that is shown."""

    finishClicked = Signal()
    takeClicked = Signal()
    undoClicked = Signal()
    discardClicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(tr("Snipux steps"))
        self.glass = glass.Glass(self)
        self._build()
        self.show_count(0)

    def show_count(self, count: int) -> None:
        self._message.setText(ntr("{n} step", "{n} steps", count))
        self.undo_button.set_enabled(count > 0)

    def _build(self) -> None:
        metric = tokens.FlowMetric
        border = (metric.ROW_H - metric.BTN - 2 * metric.PAD) // 2
        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            metric.PAD, metric.PAD + border, metric.PAD, metric.PAD + border
        )
        layout.setSpacing(metric.GROUP_GAP)
        self.finish_button = _ActionButton(tr("Finish"), parent=self)
        self.finish_button.clicked.connect(self.finishClicked)
        self._message = _Readout(self)
        widest = ntr("{n} step", "{n} steps", 888)
        longest = QFontMetricsF(self._message.font()).horizontalAdvance(widest)
        self._message.setFixedWidth(math.ceil(longest) + metric.PAD)
        self.take_button = self._text_button(tr("Take step"), self.takeClicked)
        self.undo_button = self._text_button(tr("Undo"), self.undoClicked)
        self.discard_button = self._text_button(tr("Discard"), self.discardClicked)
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
