"""The bar of a scrolling screenshot: done, how far it has got, cancel."""

from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QFontMetricsF, QKeyEvent, QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from snipux import glass
from snipux.design import tokens
from snipux.i18n import tr

from .actionbutton import _ActionButton
from .buttons import _Divider
from .labelled import _TextButton
from .painting import paint_bar_glass
from .readout import _Readout


class ScrollingBar(QWidget):
    """As wide as the longest of `messages` from the start: a centred bar
    that grew with what it says would move both its buttons.

    It takes no focus when shown -- the keyboard and the wheel belong to the
    program being scrolled -- and Enter and Esc work once it is clicked.
    """

    doneClicked = Signal()
    cancelClicked = Signal()

    def __init__(self, messages: list[str], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.glass = glass.Glass(self)
        self._build(messages)

    def say(self, message: str, *, warning: bool = False) -> None:
        self._message.set_token("DANGER_FG" if warning else "ROW_SELECTED_FG")
        self._message.setText(message)

    def message(self) -> str:
        return self._message.text()

    def _build(self, messages: list[str]) -> None:
        metric = tokens.FlowMetric
        border = (metric.ROW_H - metric.BTN - 2 * metric.PAD) // 2
        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            metric.PAD, metric.PAD + border, metric.PAD, metric.PAD + border
        )
        layout.setSpacing(metric.GROUP_GAP)
        done = _ActionButton(tr("Done"), parent=self)
        done.clicked.connect(self.doneClicked)
        self._message = _Readout(self)
        metrics = QFontMetricsF(self._message.font())
        longest = max(metrics.horizontalAdvance(each) for each in messages)
        self._message.setFixedWidth(math.ceil(longest) + metric.PAD)
        cancel = _TextButton(tr("Cancel"), self)
        cancel.clicked.connect(self.cancelClicked)
        for widget in (done, _Divider(self), self._message, _Divider(self), cancel):
            layout.addWidget(widget)
        self.setFixedHeight(metric.ROW_H)
        self.adjustSize()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            self.doneClicked.emit()
        elif event.key() == Qt.Key.Key_Escape:
            self.cancelClicked.emit()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        paint_bar_glass(
            painter, self.glass, rect, tokens.FlowMetric.RADIUS, live=False
        )
        painter.end()
