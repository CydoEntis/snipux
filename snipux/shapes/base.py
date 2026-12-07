"""What every mark is: its colour, its lengths, and how a click finds it."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import ClassVar

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker, QPen


@dataclass
class Shape(ABC):
    """Base of the annotation data model. Coordinates are in whichever space
    the caller committed to — see the module docstring.

    Plain dataclasses, not QWidget/QPainter subclasses, so instances stay
    trivially testable and (de)serializable for the later undo/redo ticket.
    """

    colour: QColor
    stroke_width: float
    # Pixels of the space this mark's points are in, per pixel of the space
    # its lengths are in -- see `_scaled`. Set by `render_selection`, never
    # by a caller. Keyword-only so it cannot shift any subclass's own fields
    # out of position.
    length_scale: float = field(default=1.0, kw_only=True)
    # On a recording, which of it this mark is on: from the first time up to
    # the second, in seconds of the file it is drawn on. None is all of it,
    # and the only thing it is anywhere else.
    span: tuple[float, float] | None = field(default=None, kw_only=True)

    def shows_at(self, seconds: float) -> bool:
        return self.span is None or self.span[0] <= seconds < self.span[1]

    # Fixed slack (in whichever coordinate space a shape's own points are
    # in -- see the module docstring) added on top of a stroke-only
    # shape's painted stroke width, or Text's font-derived box, when
    # hit-testing for the eraser. Without it a thin 1px line, or a
    # precisely-placed anchor point (Text/StepMarker), would demand
    # pixel-perfect aim to click. Same value editor's own (separate,
    # image-pixel-space) eraser hit-testing already settled on, kept here
    # too since overlay-window-space marks want the same feel.
    HIT_TOLERANCE: ClassVar[float] = 6.0

    @abstractmethod
    def draw(self, painter: QPainter) -> None:
        """Paint this shape onto `painter`'s active device."""

    def hit_test(self, point: QPointF) -> bool:
        """Whether `point` -- in this shape's own coordinate space, per the
        module docstring -- lands on this mark, for the eraser tool.

        Only ever called while the eraser is the active tool
        (docs/design/overlay-redesign.md's "Drawing": "Marks become
        hit-testable only while the eraser is active"), never during
        ordinary drawing, so paying for this is opt-in, not a cost every
        paintEvent carries.

        Base implementation: never a hit -- the safe default for a shape
        type that hasn't opted in below, mirroring
        `ObscuringShape.draw()`'s "fail loudly if reached unexpectedly"
        spirit but returning False instead of raising: a shape the eraser
        can't reason about should never be silently removed, but a stray
        click landing on one shouldn't crash the eraser either. Every
        concrete shape a committed mark can actually be overrides this.
        """
        return False

    def _scaled(self, length: float) -> float:
        """`length`, one this mark paints with, in the pixels its points are in.

        A mark's points and its lengths -- stroke width, font size, corner
        and badge radii, arrowhead, a label's padding -- start out in one
        space, the one it was drawn in: logical pixels on the overlay, which
        the window's device turns physical, or image pixels in the review
        window. `render_selection` then moves the points into the crop's
        physical pixels, and every length has to follow them there, or a 6px
        stroke drawn on a 1.5x monitor exports 6 pixels wide instead of the 9
        it covered on screen. `length_scale` is that move's ratio, image
        pixels per logical pixel.

        Everywhere else it is 1.0, and this returns `length` exactly -- a
        float times 1.0 is that float -- which is what keeps every mark
        painting byte for byte as it did before lengths scaled. Every length
        a shape paints with goes through here, so the constants stay in the
        logical pixels the design gives them in.
        """
        return length * self.length_scale

    def _pen(self) -> QPen:
        pen = QPen(self.colour)
        pen.setWidthF(self._scaled(self.stroke_width))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return pen

    def interior_hit_test(self, point: QPointF) -> bool:
        """Whether `point` falls inside this shape's *enclosed area*, for
        the shapes that have one.

        False for everything by default, and deliberately not folded into
        `hit_test`: the stroked outline is the shape, and clicking the empty
        middle of a box is clicking whatever is behind it. The eraser uses
        this only as a second pass, once nothing at all was hit -- which is
        what stops "click the box, box goes" from also meaning "click near
        the mark inside the box, box goes".
        """
        return False

    def _stroke_hit_test(self, path: QPainterPath, point: QPointF) -> bool:
        """Shared by every stroke-only shape's hit_test: widen `path` --
        the same outline draw() strokes -- by this shape's actual painted
        stroke width plus HIT_TOLERANCE, then test `point` against the
        widened region. Reads the width from `self._pen()` rather than
        `self.stroke_width` directly, so a subclass that widens its own
        pen for painting (Highlighter, via its `_pen()` override) gets a
        hit region that matches what it actually draws, without that
        formula being duplicated here -- this is what satisfies "a hit
        test on a stroked shape allows for the stroke width."
        """
        stroker = QPainterPathStroker()
        stroker.setWidth(self._pen().widthF() + self.HIT_TOLERANCE)
        return stroker.createStroke(path).contains(point)


def rect_from_corners(start: QPointF, end: QPointF) -> QRectF:
    return QRectF(start, end).normalized()
