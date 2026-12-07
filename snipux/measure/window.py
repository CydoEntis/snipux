"""The frozen screen, for measuring."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from snipux.capture import Frame
from snipux.frozen import FrozenWindow
from snipux.i18n import tr

from .extent import extent
from .painting import paint_box, paint_cross

_TOLERANCES = (0, 4, 12, 24, 48, 96)
_FIRST_TOLERANCE = 2


class MeasureWindow(FrozenWindow):
    # A size that was clicked on, or dragged out, as it is said.
    chosen = Signal(str)
    toleranceChanged = Signal(int)

    def __init__(self, frame: Frame, monitors: list[QRectF]):
        super().__init__(frame, monitors)
        # Window-local; the box is in the image's pixels, where it is measured.
        self._pointer: QPointF | None = None
        self._anchor: QPointF | None = None
        self._box = QRect()
        self._tolerance = _FIRST_TOLERANCE

    # -- measuring -----------------------------------------------------------

    def measured(self) -> QRect:
        """In the image's pixels: what has been dragged out, or else what is
        under the pointer."""
        if not self._box.isEmpty():
            return self._box
        if self._pointer is None:
            return QRect()
        return extent(
            self.desk.frame.image, self._to_image(self._pointer).toPoint(),
            _TOLERANCES[self._tolerance],
        )

    def _to_image(self, point: QPointF) -> QPointF:
        across, down = self.scale()
        # The pixel it is in, and not the nearest corner of one.
        return QPointF(int(point.x() * across), int(point.y() * down))

    def _between(self, one: QPointF, two: QPointF) -> QRect:
        return QRectF(self._to_image(one), self._to_image(two)).normalized().toRect()

    def to_window(self, box: QRect) -> QRectF:
        across, down = self.scale()
        return QRectF(
            box.x() / across, box.y() / down, box.width() / across, box.height() / down
        )

    def said(self, box: QRect) -> str:
        """In the screen's own pixels, and in scaled ones where they differ."""
        size = f"{box.width()} × {box.height()}"
        across, down = self.scale()
        if abs(across - 1) < 0.01 and abs(down - 1) < 0.01:
            return size
        scaled = f"{box.width() / across:.0f} × {box.height() / down:.0f}"
        return tr("{size}  ({scaled} scaled)", size=size, scaled=scaled)

    # -- Qt --------------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._box = QRect()
            self._anchor = event.position()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._pointer = event.position()
        if not event.buttons() & Qt.MouseButton.LeftButton:
            self._anchor = None
        elif self._is_a_drag():
            self._box = self._between(self._anchor, self._pointer)
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._anchor is None:
            return
        self._pointer = event.position()
        self._anchor = None
        box = self.measured()
        if not box.isEmpty():
            self.chosen.emit(self.said(box))
        self.update()

    def _is_a_drag(self) -> bool:
        if self._anchor is None:
            return False
        moved = (self._pointer - self._anchor).manhattanLength()
        return not self._box.isEmpty() or moved >= QApplication.startDragDistance()

    def wheelEvent(self, event: QWheelEvent) -> None:
        step = 1 if event.angleDelta().y() > 0 else -1
        self._tolerance = max(0, min(len(_TOLERANCES) - 1, self._tolerance + step))
        self.toleranceChanged.emit(_TOLERANCES[self._tolerance])
        self.update()

    def leaveEvent(self, event) -> None:
        self._pointer = None
        self.update()

    def paint_tool(self, painter) -> None:
        box = self.measured()
        if box.isEmpty():
            return
        shown, whole = self.to_window(box), QRectF(self.rect())
        if self._box.isEmpty():
            paint_cross(painter, shown, self._pointer, self.said(box), whole)
        else:
            paint_box(painter, shown, self.said(box), whole)
