"""One window of the frozen screen."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent, QMouseEvent, QPainter
from PyQt6.QtWidgets import QWidget

from snipux import design, platform
from snipux.capture import Frame
from snipux.overlay.desk import Desk
from snipux.overlay.showing import Showing

from .chip import paint_chip

# From the top of the monitor to what is said there.
_SAID_TOP = 48


class FrozenWindow(QWidget):
    """Everything is in the window's own logical pixels; `desk` converts."""

    # Esc, a right click, or nothing left to do here.
    finished = pyqtSignal()

    def __init__(self, frame: Frame, monitors: list[QRectF]):
        super().__init__()
        self.desk = Desk(frame, monitors)
        self._said = ""
        self.showing = Showing(self)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def say(self, text: str) -> None:
        """Over the top of each monitor, until something else is."""
        self._said = text
        self.update()

    def scale(self) -> tuple[float, float]:
        """Image pixels to one of this window's, along each axis."""
        return self.desk.frame_scale(self.rect())

    # -- Qt ----------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        platform.current.keep_others_maximised(self)

    def closeEvent(self, event) -> None:
        self.showing.before_close()
        super().closeEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.finished.emit()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.finished.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.drawImage(QRectF(self.rect()), self.desk.frame.image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_tool(painter)
        if self._said:
            self._paint_said(painter)
        painter.end()

    def paint_tool(self, painter: QPainter) -> None:
        """Over the frozen screen."""

    def _paint_said(self, painter: QPainter) -> None:
        for monitor in self.desk.covered_monitors():
            usable = self.desk.to_local_rect(self.desk.usable_area(monitor))
            paint_chip(
                painter,
                QPointF(usable.center().x(), usable.top() + _SAID_TOP),
                self._said,
                design.tokens.Win.TEXT_PRIMARY,
            )
