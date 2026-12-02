"""The frozen screen, for dragging a box round some words."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPainterPath, QPen

from snipux.capture import Frame
from snipux.design import tokens
from snipux.frozen import FrozenWindow

# A box smaller than this, in logical pixels, is a click that slipped.
_LEAST = 4
_SCRIM = QColor(0, 0, 0, 110)


class TextWindow(FrozenWindow):
    # The pixels in the box.
    picked = pyqtSignal(QImage)

    def __init__(self, frame: Frame, monitors: list[QRectF]):
        super().__init__(frame, monitors)
        self._anchor: QPointF | None = None
        self._box = QRectF()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._anchor = event.position()
            self._set_box(QRectF())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._anchor is None:
            return
        if not event.buttons() & Qt.MouseButton.LeftButton:
            # Its release was lost.
            self._pick()
        else:
            self._set_box(QRectF(self._anchor, event.position()).normalized())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._anchor is not None:
            self._pick()

    def _set_box(self, box: QRectF) -> None:
        self._box = box.intersected(QRectF(self.rect()))
        self.update()

    def _pick(self) -> None:
        self._anchor = None
        if min(self._box.width(), self._box.height()) < _LEAST:
            self._set_box(QRectF())
            return
        cut = self.desk.frame.crop(self.desk.to_absolute_rect(self._box)).image
        if not cut.isNull():
            self.picked.emit(cut)

    def paint_tool(self, painter: QPainter) -> None:
        outside = QPainterPath()
        outside.addRect(QRectF(self.rect()))
        hole = QPainterPath()
        hole.addRect(self._box)
        painter.fillPath(outside.subtracted(hole), _SCRIM)
        if not self._box.isEmpty():
            painter.setPen(QPen(QColor(tokens.Color.ACCENT), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self._box)
