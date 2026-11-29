"""The marks drawn corner to corner: rectangle, ellipse and the dashed marquee."""

from __future__ import annotations

from dataclasses import dataclass, field

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QPainter, QPainterPath

from .base import Shape, rect_from_corners
from .style import check_style, set_fill_and_outline


@dataclass
class Rectangle(Shape):
    """A rounded rectangle spanning two image-pixel corners, per
    docs/design/overlay-redesign.md's "Drawing" (3px corner radius).
    `finalize_mark()` below is what normalises a negative width/height on
    release; draw() itself already tolerates either corner order via
    `rect_from_corners`, for the live in-progress preview.

    `fill` is a `FILL_CYCLE` name: `outline`, the default and the only look
    there was before fills; `filled`, a tint with no outline; or `both`, a
    fainter tint under the outline. `dash` is the outline's `DASH_CYCLE`
    style. See `set_fill_and_outline` and `line_pen`.
    """

    CORNER_RADIUS = 3.0

    start: QPointF = field(default_factory=QPointF)
    end: QPointF = field(default_factory=QPointF)
    fill: str = "outline"
    dash: str = "solid"

    def __post_init__(self) -> None:
        check_style(self)

    def draw(self, painter: QPainter) -> None:
        set_fill_and_outline(painter, self)
        radius = self._scaled(self.CORNER_RADIUS)
        painter.drawRoundedRect(rect_from_corners(self.start, self.end), radius, radius)

    def hit_test(self, point: QPointF) -> bool:
        # The stroked outline, plus the interior only when `filled`.
        # Clicking an outline's empty interior is clicking whatever is
        # behind the rectangle, not the rectangle itself, same reasoning
        # editor.py's own hit-testing gives for the analogous case -- and
        # `both`'s faint tint still shows what is behind it. `filled` hides
        # it, and a click must not reach a mark nobody can see ahead of the
        # box covering it: the eraser's first pass runs top to bottom.
        if self.fill == "filled" and self.interior_hit_test(point):
            return True
        path = QPainterPath()
        path.addRect(rect_from_corners(self.start, self.end))
        return self._stroke_hit_test(path, point)

    def interior_hit_test(self, point: QPointF) -> bool:
        return rect_from_corners(self.start, self.end).contains(point)


@dataclass
class Ellipse(Shape):
    """An ellipse bounded by two image-pixel corners, taking `fill` and
    `dash` exactly as `Rectangle` does."""

    start: QPointF = field(default_factory=QPointF)
    end: QPointF = field(default_factory=QPointF)
    fill: str = "outline"
    dash: str = "solid"

    def __post_init__(self) -> None:
        check_style(self)

    def draw(self, painter: QPainter) -> None:
        set_fill_and_outline(painter, self)
        painter.drawEllipse(rect_from_corners(self.start, self.end))

    def hit_test(self, point: QPointF) -> bool:
        # Stroked outline, plus the interior only when `filled` -- same
        # reasoning as Rectangle.hit_test above.
        if self.fill == "filled" and self.interior_hit_test(point):
            return True
        path = QPainterPath()
        path.addEllipse(rect_from_corners(self.start, self.end))
        return self._stroke_hit_test(path, point)

    def interior_hit_test(self, point: QPointF) -> bool:
        path = QPainterPath()
        path.addEllipse(rect_from_corners(self.start, self.end))
        return path.contains(point)


@dataclass
class Crop(Shape):
    """A dashed, unfilled rectangle: the live marquee blur and pixelate show
    while they are dragged.

    Historically this was only ever a transient in-progress shape: the old
    editor.py's Canvas built one live during a crop drag, purely so the
    drag got the same live-preview path as Rectangle/Ellipse/etc, and the
    actual crop was performed by `apply_crop()` once the drag ended, which
    flattens and replaces the base image rather than adding to the shape
    list — see its docstring. `OverlayWindow._paint_in_progress_shape`
    still borrows this same dashed style for blur/pixelate's own live
    preview, for the same "cheap marquee, not the real effect" reason.

    SNX-64 also made it a Crop tool on the bar, committed, erased and
    exported the way Rectangle is, and `hit_test` below is what made those
    marks erasable. #78 took the tool away again: it drew a box called Crop
    that cropped nothing, Rectangle draws the same box with a dashed line,
    and the selection's handles are what crop a snip.
    """

    start: QPointF = field(default_factory=QPointF)
    end: QPointF = field(default_factory=QPointF)

    def draw(self, painter: QPainter) -> None:
        pen = self._pen()
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect_from_corners(self.start, self.end))

    def hit_test(self, point: QPointF) -> bool:
        # The dashed stroked outline only -- same "interior isn't the
        # shape" reasoning as Rectangle.hit_test above.
        path = QPainterPath()
        path.addRect(rect_from_corners(self.start, self.end))
        return self._stroke_hit_test(path, point)
