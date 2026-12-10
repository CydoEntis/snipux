"""The callout: words in a label, with a tail pointing at something."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from PySide6.QtCore import QLineF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPolygonF,
)

from snipux import design

from .base import Shape
from .wrap import wrap_spans


@dataclass
class Callout(Shape):
    """A body of wrapped words with a tail, one mark: an arrow and a label
    that undo and erase together, rather than two lined up by hand.

    Point, then place. `start` is where the drag was pressed -- the thing
    pointed at, and the tail's tip. `end` is where it was released, and the
    body opens there: the edge of it that faces the tip is centred on `end`.
    Which edge is decided by the drag's larger distance, across or down, so
    a tip up and mostly to the left puts the body's left edge on `end` and
    the body out to the right of it. A drag shorter than `CLICK_REACH` is a
    click: a body with its top-left corner at `start` and no tail.

    The body fits its words. They wrap at `WRAP_EMS` times the font size,
    and every line added makes the body taller. It grows downward, the first
    line staying where it opened, except when the tip is below it: then its
    bottom edge stays on `end` and it grows up, so the words never run over
    what they point at. Lines are worked out at the size the mark was drawn
    at, not at the size it is painted at, so an export at another scale
    breaks them where the screen did.

    It looks like the Text tool's label: the same background, ring, corner
    radius and padding, with the words in the mark's colour. The tail is
    part of the same outline, so it is filled and ringed as one shape with
    the body. Nothing else is styled: the size sets the font, as for Text.
    """

    # Logical pixels: a press and release closer than this placed a body.
    CLICK_REACH = 8.0
    # Lines wrap at this many times the font size.
    WRAP_EMS = 20
    # An empty body is this many times the font size across.
    EMPTY_EMS = 2
    # The tail's width where it meets the body, in font sizes.
    TAIL_BASE_EMS = 0.8
    # The same formula `Text._font` uses, kept here rather than shared:
    # a callout has no other reason to depend on Text.
    TEXT_FONT_SIZE_MIN = 12
    TEXT_FONT_SIZE_FACTOR = 3.0

    start: QPointF = field(default_factory=QPointF)
    end: QPointF = field(default_factory=QPointF)
    text: str = ""

    # -- the words -----------------------------------------------------

    def _logical_font_size(self) -> int:
        return max(self.TEXT_FONT_SIZE_MIN, round(self.stroke_width * self.TEXT_FONT_SIZE_FACTOR))

    def _font(self) -> QFont:
        # Scaled only after the floor, as Text's is. `setPixelSize` takes
        # whole pixels, so at 1.5x a 15px font exports at 22.
        font = QFont()
        font.setPixelSize(max(1, round(self._scaled(self._logical_font_size()))))
        return font

    def line_spans(self) -> list[tuple[int, int]]:
        """Each line of `text` as a `(start, end)` slice of it, wrapped at
        the size the mark was drawn at -- see the class docstring."""
        font = QFont()
        font.setPixelSize(self._logical_font_size())
        wrap_width = self.WRAP_EMS * self._logical_font_size()
        return wrap_spans(self.text, QFontMetricsF(font), wrap_width)

    def wrapped_lines(self) -> list[str]:
        """The lines `draw()` paints."""
        return [self.text[start:end] for start, end in self.line_spans()]

    # -- where it is -----------------------------------------------------

    def _padding(self) -> tuple[float, float]:
        metric = design.tokens.Metric
        return self._scaled(metric.TEXT_LABEL_PAD_H), self._scaled(metric.TEXT_LABEL_PAD_V)

    def facing(self) -> str | None:
        """Which edge of the body faces the tip -- "left", "right", "top" or
        "bottom" -- or None for a click, which has no tail."""
        across, down = self.end.x() - self.start.x(), self.end.y() - self.start.y()
        if math.hypot(across, down) < self._scaled(self.CLICK_REACH):
            return None
        if abs(across) >= abs(down):
            return "left" if across > 0 else "right"
        return "top" if down > 0 else "bottom"

    def body_rect(self) -> QRectF:
        """The body alone, sized to its wrapped words plus padding."""
        metrics = QFontMetricsF(self._font())
        pad_h, pad_v = self._padding()
        lines = self.wrapped_lines()
        widest = max(metrics.horizontalAdvance(line) for line in lines)
        width = max(widest, self.EMPTY_EMS * self._font().pixelSize()) + pad_h * 2
        height = len(lines) * metrics.height() + pad_v * 2
        first_line = metrics.height() + pad_v * 2
        return QRectF(self._corner(width, height, first_line), QSizeF(width, height))

    def _corner(self, width: float, height: float, first_line: float) -> QPointF:
        """The body's top-left, for a body `width` by `height` whose first
        line is `first_line` tall."""
        end = self.end
        facing = self.facing()
        if facing is None:
            return QPointF(self.start)
        if facing == "left":
            return QPointF(end.x(), end.y() - first_line / 2)
        if facing == "right":
            return QPointF(end.x() - width, end.y() - first_line / 2)
        if facing == "top":
            return QPointF(end.x() - width / 2, end.y())
        return QPointF(end.x() - width / 2, end.y() - height)

    def text_rect(self) -> QRectF:
        pad_h, pad_v = self._padding()
        return self.body_rect().adjusted(pad_h, pad_v, -pad_h, -pad_v)

    def tail(self) -> QPolygonF | None:
        """The tail's triangle, tip first, or None for a click. Its base is
        on the facing edge, centred on `end` as far as the round corners
        allow, and sunk into the body so the two join without a seam."""
        facing = self.facing()
        if facing is None:
            return None
        body = self.body_rect()
        radius = self._scaled(design.tokens.Metric.TEXT_LABEL_RADIUS)
        half = self.TAIL_BASE_EMS * self._font().pixelSize() / 2
        if facing in ("left", "right"):
            low, high = _base(self.end.y(), half, body.top() + radius, body.bottom() - radius)
            x = body.left() + radius if facing == "left" else body.right() - radius
            base = (QPointF(x, low), QPointF(x, high))
        else:
            low, high = _base(self.end.x(), half, body.left() + radius, body.right() - radius)
            y = body.top() + radius if facing == "top" else body.bottom() - radius
            base = (QPointF(low, y), QPointF(high, y))
        return QPolygonF([QPointF(self.start), *base])

    def outline(self) -> QPainterPath:
        """Body and tail as the one shape they are painted, rung and hit as."""
        radius = self._scaled(design.tokens.Metric.TEXT_LABEL_RADIUS)
        path = QPainterPath()
        path.addRoundedRect(self.body_rect(), radius, radius)
        tail = self.tail()
        if tail is None:
            return path
        tail_path = QPainterPath()
        tail_path.addPolygon(tail)
        tail_path.closeSubpath()
        return path.united(tail_path)

    # -- where a caret goes ------------------------------------------------

    def caret_line(self, index: int) -> QLineF:
        """The caret before character `index` of `text`, top to bottom."""
        rect, metrics = self.text_rect(), QFontMetricsF(self._font())
        for row, (start, end) in enumerate(self.line_spans()):
            if index <= end:
                x = rect.left() + metrics.horizontalAdvance(self.text[start:max(start, index)])
                top = rect.top() + row * metrics.height()
                return QLineF(x, top, x, top + metrics.height())
        bottom = rect.top() + len(self.line_spans()) * metrics.height()
        return QLineF(rect.left(), bottom - metrics.height(), rect.left(), bottom)

    def selection_rects(self, first: int, last: int) -> list[QRectF]:
        """What characters `first` up to `last` cover, a rect per line."""
        rect, metrics = self.text_rect(), QFontMetricsF(self._font())
        rects = []
        for row, (start, end) in enumerate(self.line_spans()):
            left, right = max(start, first), min(end, last)
            if left >= right:
                continue
            x = rect.left() + metrics.horizontalAdvance(self.text[start:left])
            width = metrics.horizontalAdvance(self.text[left:right])
            top = rect.top() + row * metrics.height()
            rects.append(QRectF(x, top, width, metrics.height()))
        return rects

    # -- painting and hitting ---------------------------------------------

    def draw(self, painter: QPainter) -> None:
        colours = design.tokens.Color
        outline = self.outline()
        background = QColor(colours.TEXT_LABEL_BG)
        background.setAlphaF(colours.TEXT_LABEL_BG_ALPHA)
        ring = QColor(colours.TEXT_LABEL_RING)
        ring.setAlphaF(colours.TEXT_LABEL_RING_ALPHA)
        ring_pen = QPen(ring)
        ring_pen.setWidthF(self._scaled(design.tokens.Metric.TEXT_LABEL_RING_W))
        # One path filled once: a tail filled over the body would darken
        # where the two overlap.
        painter.setPen(ring_pen)
        painter.setBrush(background)
        painter.drawPath(outline)
        self._draw_words(painter)

    def _draw_words(self, painter: QPainter) -> None:
        if not self.text:
            return
        rect, font = self.text_rect(), self._font()
        metrics = QFontMetricsF(font)
        painter.setFont(font)
        painter.setPen(QPen(self.colour))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for row, line in enumerate(self.wrapped_lines()):
            baseline = rect.top() + row * metrics.height() + metrics.ascent()
            painter.drawText(QPointF(rect.left(), baseline), line)

    def hit_test(self, point: QPointF) -> bool:
        # The whole body is a hit, as Text's whole chip is: it is filled.
        outline = self.outline()
        if outline.contains(point):
            return True
        stroker = QPainterPathStroker()
        stroker.setWidth(self.HIT_TOLERANCE * 2)
        return stroker.createStroke(outline).contains(point)

    def interior_hit_test(self, point: QPointF) -> bool:
        return self.outline().contains(point)


def _base(centre: float, half: float, low: float, high: float) -> tuple[float, float]:
    """A span `half` either side of `centre`, kept between `low` and `high`."""
    if high <= low:
        middle = (low + high) / 2
        return middle, middle
    centre = min(max(centre, low), high)
    return max(low, centre - half), min(high, centre + half)
