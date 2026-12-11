"""The part of the picture that is kept, and setting it."""

from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal

from ... import markedit
from ...design import tokens
from .aspect import held_to, largest_within

_M = tokens.PlayerMetric


class Crop(QObject):
    """Every position and rectangle here is in the document's own pixels."""

    # Begun, dragged or ended.
    changed = Signal()
    # The crop being set has been dragged.
    dragged = Signal()

    def __init__(self, *, step: int = 1):
        """Its edges are kept to every `step`th pixel: a video's colour is
        kept for every other one, and H.264 takes no odd width or height."""
        super().__init__()
        self._step = step
        self.clear()

    def clear(self) -> None:
        """Back to no picture."""
        # How big all of it is.
        self.size = QSize(0, 0)
        # The part that is kept, or None for the whole; and the one being
        # set, while one is.
        self.kept: QRect | None = None
        self.box: QRectF | None = None
        # Width over height that a drag is held to, or None for any.
        self.aspect: float | None = None
        # A drag of that: by which handle ("" for all of it, "new" for
        # another), from where, and what it was.
        self._grip: tuple[str, QPointF, QRectF] | None = None

    @property
    def whole(self) -> QRect:
        return QRect(QPoint(0, 0), self.size)

    @property
    def view(self) -> QRect:
        """The part of the picture that is on screen."""
        if self.box is not None or self.kept is None:
            return self.whole
        return self.kept

    @property
    def clips(self) -> bool:
        """Whether there is some of the picture that is not on screen."""
        return self.kept is not None and self.box is None

    @property
    def pending(self) -> QRect | None:
        """The crop being set, in whole pixels, or None while none is. The
        far edge may be off the step where it is the picture's own."""
        if self.box is None:
            return None
        box, size, step = self.box, self.size, self._step
        left, right = _edges(box.left(), box.right(), size.width(), step)
        top, bottom = _edges(box.top(), box.bottom(), size.height(), step)
        return QRect(left, top, right - left, bottom - top)

    # -- setting it ------------------------------------------------------

    def is_active(self) -> bool:
        return self.box is not None

    def begin(self) -> None:
        """Show all of the picture, with the part that is kept to drag."""
        self.box = QRectF(self.kept or self.whole)
        self.changed.emit()

    def end(self, apply: bool) -> None:
        if self.box is None:
            return
        if apply:
            crop = self.pending
            self.kept = None if crop == self.whole else crop
        self.box = self._grip = None
        self.changed.emit()

    def reset(self) -> None:
        self.aspect = None
        self._set_box(QRectF(self.whole))

    def set_aspect(self, aspect: float | None) -> None:
        """Hold the crop to `aspect` (width over height) from here on,
        starting with the largest such box in the middle of the one there is."""
        self.aspect = aspect
        if aspect is not None and self.box is not None:
            self._set_box(largest_within(self.box, aspect))

    def _set_box(self, box: QRectF) -> None:
        self.box = box
        self.changed.emit()
        self.dragged.emit()

    # -- dragging it -----------------------------------------------------

    def grip_at(self, position: QPointF, reach: float) -> str | None:
        """What a press at `position` takes hold of."""
        near = {
            name: (point - position).manhattanLength()
            for name, point in markedit.box_handles(self.box).items()
        }
        name = min(near, key=near.get)
        if near[name] <= reach:
            return name
        # With all of it kept there is nowhere to move it: a drag is then a
        # new one, which is the first thing anyone tries.
        if self.pending != self.whole and self.box.contains(position):
            return ""
        return "new" if QRectF(self.whole).contains(position) else None

    def cursor_at(self, position: QPointF, reach: float) -> Qt.CursorShape:
        grip = self.grip_at(position, reach)
        if grip is None:
            return Qt.CursorShape.ArrowCursor
        return Qt.CursorShape.SizeAllCursor if grip == "" else markedit.cursor(grip)

    def grab(self, position: QPointF, reach: float) -> None:
        grip = self.grip_at(position, reach)
        if grip is not None:
            self._grip = (grip, position, QRectF(self.box))

    def let_go(self) -> None:
        self._grip = None

    def is_held(self) -> bool:
        return self._grip is not None

    def drag_to(self, position: QPointF) -> None:
        grip, pressed, before = self._grip
        whole = QRectF(self.whole)
        inside = QPointF(
            max(0.0, min(position.x(), whole.width())),
            max(0.0, min(position.y(), whole.height())),
        )
        if grip == "new":
            box = markedit.box_of(pressed, inside)
        elif grip:
            box = markedit.box_resized(before, grip, inside)
        else:
            box = _moved_within(before, position - pressed, whole)
        if grip and self.aspect is not None:
            box = held_to(box, self.aspect, grip, pressed if grip == "new" else None, before, whole)
        least = min(_M.MIN_CROP_PX, whole.width(), whole.height())
        if box.width() >= least and box.height() >= least:
            self._set_box(box)


def _edges(near: float, far: float, length: int, step: int) -> tuple[int, int]:
    first, last = (min(round(edge / step) * step, length) for edge in (near, far))
    # As it is where the far edge is dragged up to it.
    return first, length if far >= length - step / 2 else last


def _moved_within(box: QRectF, by: QPointF, whole: QRectF) -> QRectF:
    return box.translated(
        max(-box.left(), min(by.x(), whole.right() - box.right())),
        max(-box.top(), min(by.y(), whole.bottom() - box.bottom())),
    )
