"""The text label."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen

from snipux import design

from .base import Shape


@dataclass
class Text(Shape):
    """An editable label — a click, not a drag — drawn as a background chip
    with the string in the shape's own ink colour on top, per
    docs/design/overlay-redesign.md's "Drawing".

    `point` is the chip's top-left corner (image-pixel space) — the same
    corner the live `QLineEdit` in `Canvas.mousePressEvent` (editor) is
    moved to on click — not a text baseline the way this class drew it
    before the redesign.

    Font size is derived from stroke_width (`max(TEXT_FONT_SIZE_MIN,
    stroke_width * TEXT_FONT_SIZE_FACTOR)`) rather than stored separately —
    there is no independent "text size" concept for this ticket, only the
    stroke-width control the toolbar already exposes for every other tool.
    Chrome (background, corner radius, padding, ring) comes from tokens.py
    and is fixed regardless of stroke_width — only the type inside it
    scales. Type and chrome alike are logical-pixel lengths, though, and
    every one of them goes through `_scaled`, so a label exports at the size
    the screen showed it.
    """

    # Design gives this formula directly ("Font size max(12, stroke x 3)"),
    # not a tokens.py entry — same precedent as Arrow's HEAD_LENGTH_MIN/
    # FACTOR above, which also come from prose in the design doc rather
    # than the token dump.
    TEXT_FONT_SIZE_MIN = 12
    TEXT_FONT_SIZE_FACTOR = 3.0

    text: str = ""
    point: QPointF = field(default_factory=QPointF)

    def _font(self) -> QFont:
        # The overlay's own logical size, floor and all, scaled only after.
        # `setPixelSize` takes whole pixels, so at 1.5x a 15px label exports
        # at 22 where the screen drew 22.5.
        logical_size = max(
            self.TEXT_FONT_SIZE_MIN,
            round(self.stroke_width * self.TEXT_FONT_SIZE_FACTOR),
        )
        font = QFont()
        font.setPixelSize(round(self._scaled(logical_size)))
        return font

    def chip_rect(self) -> QRectF:
        """The label chip's actual bounds -- anchor at its top-left, sized
        to the text it holds.

        Shared by `draw` and `hit_test` so the two cannot disagree. They
        did: `hit_test` used to centre a fixed box *on* the anchor while
        `draw` extends right and down from it, so the hit region covered
        one corner of the chip and clicking the label you could see missed
        it. That is what made the eraser look like it ignored labels.
        """
        metrics = QFontMetricsF(self._font())
        pad_h = self._scaled(design.tokens.Metric.TEXT_LABEL_PAD_H)
        pad_v = self._scaled(design.tokens.Metric.TEXT_LABEL_PAD_V)
        return QRectF(
            self.point.x(),
            self.point.y(),
            metrics.horizontalAdvance(self.text) + pad_h * 2,
            metrics.height() + pad_v * 2,
        )

    def draw(self, painter: QPainter) -> None:
        if not self.text:
            return  # an empty string is a no-op, not an error: see PLAN.md

        font = self._font()
        metrics = QFontMetricsF(font)
        pad_h = self._scaled(design.tokens.Metric.TEXT_LABEL_PAD_H)
        pad_v = self._scaled(design.tokens.Metric.TEXT_LABEL_PAD_V)
        chip = self.chip_rect()
        radius = self._scaled(design.tokens.Metric.TEXT_LABEL_RADIUS)

        # Background then ring, each its own drawRoundedRect call at the
        # same geometry -- a stroked pen straddles the fill's edge rather
        # than sitting flush outside it, which is what gives the ring its
        # visible width instead of being swallowed by the fill.
        background = QColor(design.tokens.Color.TEXT_LABEL_BG)
        background.setAlphaF(design.tokens.Color.TEXT_LABEL_BG_ALPHA)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(chip, radius, radius)

        ring_colour = QColor(design.tokens.Color.TEXT_LABEL_RING)
        ring_colour.setAlphaF(design.tokens.Color.TEXT_LABEL_RING_ALPHA)
        ring_pen = QPen(ring_colour)
        ring_pen.setWidthF(self._scaled(design.tokens.Metric.TEXT_LABEL_RING_W))
        painter.setPen(ring_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(chip, radius, radius)

        painter.setPen(QPen(self.colour))
        painter.setFont(font)
        painter.drawText(
            QPointF(chip.left() + pad_h, chip.top() + pad_v + metrics.ascent()),
            self.text,
        )

    def hit_test(self, point: QPointF) -> bool:
        # The chip draw() actually paints, widened by the usual tolerance.
        # Anything else and the label you can see is not the label you can
        # click -- see `chip_rect`.
        return self.chip_rect().adjusted(
            -self.HIT_TOLERANCE, -self.HIT_TOLERANCE,
            self.HIT_TOLERANCE, self.HIT_TOLERANCE,
        ).contains(point)
