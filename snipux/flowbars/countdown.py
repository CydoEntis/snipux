"""The count before a recording starts."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QWidget

from snipux import design
from snipux.design import tokens

from .painting import flow_font


class CountdownNumeral(QWidget):
    """The pre-recording count, centred IN the region.

    Inside rather than on the bar because that is where the user is already
    looking -- they are watching the thing about to be filmed, not the
    chrome. The old build put the count on the pill and the first seconds of
    every recording were still of somebody looking away from the frame.

    Parentless for the same reason `DelayCountdown` is: it has to outlive
    whatever chrome is being taken down around it.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        diameter = tokens.FlowMetric.COUNT_D
        # `Tool` for the same stacking reason as `RecordingBar` -- and this
        # one has to clear the overlay, since it is shown over the region
        # while the overlay is still up.
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedSize(diameter, diameter)
        self._seconds = 0

    def set_seconds(self, seconds: int) -> None:
        self._seconds = seconds
        self.update()

    def show_centered_on(self, rect) -> None:
        centre = QRectF(rect).center()
        half = tokens.FlowMetric.COUNT_D / 2
        self.move(round(centre.x() - half), round(centre.y() - half))
        self.show()
        self.raise_()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(design.flow_color("BAR_BG"))
        painter.drawEllipse(QRectF(self.rect()))

        pen = QPen(design.flow_color("REC"))
        pen.setWidth(2)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))

        painter.setPen(design.flow_color("ROW_SELECTED_FG"))
        painter.setFont(flow_font(tokens.FlowMetric.COUNT_FONT, 600, mono=True))
        painter.drawText(
            self.rect(), int(Qt.AlignmentFlag.AlignCenter), str(self._seconds)
        )
        painter.end()
