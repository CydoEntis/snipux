"""The stamp: a symbol or a word badge, dropped with a click or sized with a
drag."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen

from snipux import design

from .base import Shape, rect_from_corners
from .stampglyphs import GRID, symbol_paths

_BADGE_WORDS = dict(design.tokens.STAMP_BADGES)

# A symbol's outline, in units of its 24-unit grid; a badge's ring and type,
# and the room either side of its word, as fractions of its height. Lengths
# taken from the box rather than through `_scaled`, so a stamp moved into
# another space by `transformed` keeps its proportions with no help.
_SYMBOL_OUTLINE = 1.3
_BADGE_OUTLINE = 0.08
_BADGE_TYPE = 0.52
_BADGE_ROOM = 0.5

# The outline goes dark on a light fill and white on a dark one, so the
# stamp reads on whatever it lands on.
_DARK = QColor("#141414")
_LIGHT = QColor("#ffffff")


def outline_colour(fill: QColor) -> QColor:
    """The colour that stands out against `fill`, by its perceived lightness."""
    lightness = 0.299 * fill.redF() + 0.587 * fill.greenF() + 0.114 * fill.blueF()
    return _DARK if lightness > 0.6 else _LIGHT


def badge_font(height: float) -> QFont:
    """The font a badge `height` pixels tall says its word in. The one place a
    stamp uses a font."""
    font = QFont()
    font.setPixelSize(max(1, round(height * _BADGE_TYPE)))
    font.setWeight(QFont.Weight.Bold)
    return font


def badge_size(kind: str, height: float) -> QSizeF:
    """How big `kind`'s badge is at `height`: as wide as its word measures in
    the font it is drawn in, plus room either side."""
    word = QFontMetricsF(badge_font(height)).horizontalAdvance(_BADGE_WORDS[kind])
    return QSizeF(word + 2 * _BADGE_ROOM * height, height)


@dataclass
class Stamp(Shape):
    """`kind` (a `tokens.STAMP_KINDS` name) fitted inside the box from
    `start` to `end`, centred and never stretched: a symbol as the biggest
    square that fits, a badge as the biggest pill of its word's proportions.

    The box is what moves, resizes and exports, as any box mark's does;
    `finalize_mark` gives a click its default box (`placed`) and fits a drag's
    to what it paints. `stroke_width` is carried but paints nothing: the
    outline is a fixed share of the stamp's size.

    Coordinates are the caller's, as for every mark: overlay-window logical
    pixels on the overlay, the picture's own pixels in the editors. The
    default sizes are in the first and go through `_scaled`.
    """

    start: QPointF = field(default_factory=QPointF)
    end: QPointF = field(default_factory=QPointF)
    kind: str = design.tokens.STAMP_DEFAULT

    def __post_init__(self) -> None:
        # When it is made rather than when it is painted, as `check_style` does.
        if self.kind not in design.tokens.STAMP_KINDS:
            raise ValueError(f"unknown stamp {self.kind!r}")

    @property
    def is_badge(self) -> bool:
        return self.kind in _BADGE_WORDS

    def _natural(self, height: float) -> QSizeF:
        return badge_size(self.kind, height) if self.is_badge else QSizeF(height, height)

    def painted_rect(self) -> QRectF:
        """What it paints inside its box: the box's height at the stamp's own
        proportions, shrunk to the width where that is narrower."""
        box = rect_from_corners(self.start, self.end)
        natural = self._natural(box.height())
        if natural.isEmpty():
            return QRectF()
        scale = min(1.0, box.width() / natural.width())
        size = natural * scale
        corner = box.center() - QPointF(size.width() / 2, size.height() / 2)
        return QRectF(corner, size)

    def placed(self) -> Stamp:
        """This stamp at its default size, centred where it was clicked."""
        metric = design.tokens.Metric
        height = metric.STAMP_BADGE_H if self.is_badge else metric.STAMP_SIDE
        size = self._natural(self._scaled(height))
        corner = self.start - QPointF(size.width() / 2, size.height() / 2)
        return self.fitted(QRectF(corner, size))

    def fitted(self, box: QRectF | None = None) -> Stamp:
        """This stamp with its box made `box`, or by default what it paints:
        the handles of a stamp dragged out of proportion then hug it."""
        box = self.painted_rect() if box is None else box
        return replace(self, start=box.topLeft(), end=box.bottomRight())

    def draw(self, painter: QPainter) -> None:
        rect = self.painted_rect()
        if rect.isEmpty():
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.is_badge:
            self._draw_badge(painter, rect)
        else:
            self._draw_symbol(painter, rect)
        painter.restore()

    def _draw_symbol(self, painter: QPainter, rect: QRectF) -> None:
        paths = symbol_paths(self.kind)
        outline = outline_colour(self.colour)
        painter.translate(rect.topLeft())
        painter.scale(rect.width() / GRID, rect.height() / GRID)
        pen = QPen(outline, _SYMBOL_OUTLINE)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(self.colour)
        painter.drawPath(paths.body)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(outline)
        painter.drawPath(paths.sign)

    def _draw_badge(self, painter: QPainter, rect: QRectF) -> None:
        # Laid out at the box's height and scaled down as a whole, so a badge
        # squeezed narrower keeps its word inside its pill.
        height = rect_from_corners(self.start, self.end).height()
        natural = self._natural(height)
        painter.translate(rect.topLeft())
        painter.scale(rect.width() / natural.width(), rect.height() / natural.height())
        outline = outline_colour(self.colour)
        ring = _BADGE_OUTLINE * height
        pill = QRectF(QPointF(0, 0), natural).adjusted(ring / 2, ring / 2, -ring / 2, -ring / 2)
        painter.setPen(QPen(outline, ring))
        painter.setBrush(self.colour)
        radius = pill.height() / 2
        painter.drawRoundedRect(pill, radius, radius)
        painter.setPen(outline)
        painter.setFont(badge_font(height))
        painter.drawText(
            QRectF(QPointF(0, 0), natural), Qt.AlignmentFlag.AlignCenter, _BADGE_WORDS[self.kind]
        )

    def hit_test(self, point: QPointF) -> bool:
        # Filled, so anywhere on it counts, plus the slack every mark has.
        slack = self.HIT_TOLERANCE
        return self.painted_rect().adjusted(-slack, -slack, slack, slack).contains(point)

