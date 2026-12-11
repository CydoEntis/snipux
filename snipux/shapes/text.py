"""The text label."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen

from snipux import design

from .base import Shape
from .fonts import text_font

# Perceived lightness, 0 to 1, below which ink needs a light ground.
_DARK_INK = 0.25
_LIGHT_BOX = ("#f5f6f7", 0.92)
_LIGHT_BOX_RING = ("#000000", 0.12)


def is_dark_ink(colour: QColor) -> bool:
    return (
        0.299 * colour.redF() + 0.587 * colour.greenF() + 0.114 * colour.blueF()
    ) < _DARK_INK


def box_colours(ink: QColor) -> tuple[QColor, QColor]:
    """The ground and ring of a label's box: dark behind light ink, light
    behind dark."""
    tokens = design.tokens.Color
    ground, ring = (
        (_LIGHT_BOX, _LIGHT_BOX_RING)
        if is_dark_ink(ink)
        else (
            (tokens.TEXT_LABEL_BG, tokens.TEXT_LABEL_BG_ALPHA),
            (tokens.TEXT_LABEL_RING, tokens.TEXT_LABEL_RING_ALPHA),
        )
    )
    return _with_alpha(*ground), _with_alpha(*ring)


def _with_alpha(value: str, alpha: float) -> QColor:
    colour = QColor(value)
    colour.setAlphaF(alpha)
    return colour


@dataclass
class Text(Shape):
    """An editable label — a click, not a drag — in the shape's own ink
    colour, on a box that contrasts with it, or with a soft shadow and no box.

    `point` is the label's top-left corner (image-pixel space) — the same
    corner the live `QLineEdit` (`labeleditor`) is moved to — not a text
    baseline.

    `text_size` is in logical pixels. None sizes the type from stroke_width
    (`max(TEXT_FONT_SIZE_MIN, stroke_width * TEXT_FONT_SIZE_FACTOR)`), which
    is what the editor window's one size control sets. The box's corner
    radius, padding and ring come from tokens.py and are fixed. Type and
    chrome alike are logical-pixel lengths, and every one of them goes
    through `_scaled`, so a label exports at the size the screen showed it.
    """

    TEXT_FONT_SIZE_MIN = 12
    TEXT_FONT_SIZE_FACTOR = 3.0
    SHADOW_OFFSETS = ((0.0, 1.0), (1.0, 1.0), (-1.0, 1.0), (0.0, 2.0))
    SHADOW_ALPHA = 0.22

    text: str = ""
    point: QPointF = field(default_factory=QPointF)
    # A `marks.TEXT_FONTS` name.
    font: str = "sans"
    text_size: int | None = None
    bold: bool = True
    box: bool = False

    def font_size(self) -> int:
        """In logical pixels."""
        if self.text_size is not None:
            return self.text_size
        return max(
            self.TEXT_FONT_SIZE_MIN,
            round(self.stroke_width * self.TEXT_FONT_SIZE_FACTOR),
        )

    def _font(self) -> QFont:
        # Scaled only after the floor. `setPixelSize` takes whole pixels, so
        # at 1.5x a 15px label exports at 22 where the screen drew 22.5.
        return text_font(self.font, round(self._scaled(self.font_size())), bold=self.bold)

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
        chip = self.chip_rect()
        baseline = QPointF(
            chip.left() + self._scaled(design.tokens.Metric.TEXT_LABEL_PAD_H),
            chip.top() + self._scaled(design.tokens.Metric.TEXT_LABEL_PAD_V) + metrics.ascent(),
        )
        painter.setFont(font)
        if self.box:
            self._draw_box(painter, chip)
        else:
            self._draw_shadow(painter, baseline)
        painter.setPen(QPen(self.colour))
        painter.drawText(baseline, self.text)

    def _draw_box(self, painter: QPainter, chip: QRectF) -> None:
        radius = self._scaled(design.tokens.Metric.TEXT_LABEL_RADIUS)
        background, ring = box_colours(self.colour)
        # Background then ring, each its own drawRoundedRect call at the
        # same geometry -- a stroked pen straddles the fill's edge rather
        # than sitting flush outside it, which is what gives the ring its
        # visible width instead of being swallowed by the fill.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(chip, radius, radius)
        pen = QPen(ring)
        pen.setWidthF(self._scaled(design.tokens.Metric.TEXT_LABEL_RING_W))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(chip, radius, radius)

    def _draw_shadow(self, painter: QPainter, baseline: QPointF) -> None:
        """A few faint copies of the words round them, which keeps them
        readable over a picture of any colour."""
        shade = _with_alpha(
            "#ffffff" if is_dark_ink(self.colour) else "#000000", self.SHADOW_ALPHA
        )
        painter.setPen(QPen(shade))
        for across, down in self.SHADOW_OFFSETS:
            offset = QPointF(self._scaled(across), self._scaled(down))
            painter.drawText(baseline + offset, self.text)

    def hit_test(self, point: QPointF) -> bool:
        # The chip draw() actually paints, widened by the usual tolerance.
        # Anything else and the label you can see is not the label you can
        # click -- see `chip_rect`.
        return self.chip_rect().adjusted(
            -self.HIT_TOLERANCE, -self.HIT_TOLERANCE,
            self.HIT_TOLERANCE, self.HIT_TOLERANCE,
        ).contains(point)
