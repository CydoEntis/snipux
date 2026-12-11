"""Dragging a new selection out of the frozen frame, which is Region: what a
press means when no other mode is armed and it is on nothing else.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt

from PySide6.QtGui import QPainterPath

from snipux import design
from snipux.overlay.part import OverlayPart


class RegionDrag(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        # Where the drag in progress began, window-local. None outside one.
        self.anchor: QPointF | None = None
        # Where a freeform drag has been, window-local. None for a rectangle.
        self.points: list[QPointF] | None = None

    @property
    def is_active(self) -> bool:
        return self.anchor is not None

    def start(self, pos: QPointF) -> None:
        """Also what a press outside an existing selection does. Getting one
        slightly wrong is the common case, and Esc was the only way out of
        it, which costs the whole capture.

        Marks are left alone. They are in window coordinates, so they stay
        exactly where they were drawn and re-selecting the old region brings
        them back; cleared here, a stray click would destroy annotation that
        Ctrl+Z could not bring back.
        """
        selection = self.window.selection
        selection.opened_on_region = False
        self.anchor = pos
        selection.anchor = pos
        self.points = [pos] if self._freeform_armed() else None
        self.window.set_selection(QRect(pos.toPoint(), QSize(0, 0)))

    def _freeform_armed(self) -> bool:
        return self.window.chooser.mode == design.tokens.FREEFORM_MODE

    def extend(self, pos: QPointF) -> None:
        if self.points is not None:
            self.points.append(pos)
            path = _outline(self.points)
            self.window.set_selection(_bounds(path), path)
        else:
            self.window.set_selection(self._rect_to(pos))
        self.window.setCursor(Qt.CursorShape.CrossCursor)

    def _rect_to(self, pos: QPointF) -> QRect:
        # QRectF's two-point constructor, not QRect's, which treats both
        # points as inclusive corners and reports a pixel more of width and
        # height than the cursor has travelled.
        return QRectF(self.anchor, pos).normalized().toRect()

    def confirm(self, pos: QPointF | None) -> None:
        """End the drag at `pos`, or as its last move left it when the release
        was lost, and commit what it drew -- unless that is below the
        smallest selection there is, which a plain click always is.
        """
        window = self.window
        selected = window.selection.rect
        outline = None
        if pos is not None and self.points is not None:
            self.points.append(pos)
            outline = _outline(self.points)
            rect = _bounds(outline)
        elif pos is not None:
            rect = self._rect_to(pos)
        else:
            rect = None if selected is None else QRect(selected)
        self.anchor = None
        self.points = None
        if rect is None:
            return
        metric = design.tokens.Metric
        if rect.width() < metric.SEL_MIN_W or rect.height() < metric.SEL_MIN_H:
            # A click off an armed region: nothing left to record.
            window.recording.stand_down()
            window.set_selection(None)
        elif self._waits_for_delay():
            window.delayed.start(
                design.tokens.CAPTURE_MODES[0][0],
                window.desk.to_absolute_rect(QRectF(rect)),
            )
        else:
            window.commit_selection(rect, outline)

    def _waits_for_delay(self) -> bool:
        """Dragging without picking a mode first is picking Region, and the
        delay is for that as much as for any other. A recording counts its
        own down, from Record."""
        window = self.window
        return (
            window.delayed.delay != design.tokens.DELAYS[0]
            and not window.delayed.waited
            and window.chooser.kind != "record"
        )

    def cancel(self) -> None:
        """Call it off: no selection, and back to the chooser, as if the press had
        never happened. The anchor goes with the box -- clearing the box alone
        left the drag armed, and the next move drew it again.
        """
        self.anchor = None
        self.points = None
        self.window.set_selection(None)
        self.window.apply_idle_cursor()


def _outline(points: list[QPointF]) -> QPainterPath:
    """The closed shape a freeform drag went round."""
    path = QPainterPath(points[0])
    for point in points[1:]:
        path.lineTo(point)
    path.closeSubpath()
    return path


def _bounds(path: QPainterPath) -> QRect:
    return QRectF(path.boundingRect()).toRect()
