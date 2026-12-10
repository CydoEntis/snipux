"""The fill and line styles a mark can be drawn in."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen

from snipux import design

from .base import Shape


# The tint under an outline, over the handoff's 22%.
_TINT_OPACITY = {"both": 0.28}

# Line style name -> (on, off) in pixels, () for solid -- see `line_pen`.
_DASH_PATTERNS = {name: pattern for name, pattern, _label in design.tokens.DASH_CYCLE}


def check_style(shape: Shape) -> None:
    """Refuse a fill or line style the handoff does not name.

    Checked when the mark is made rather than when it is painted: an unknown
    name found by `draw()` raises from inside a paintEvent, and goes on
    raising on every repaint after it.
    """
    fill = getattr(shape, "fill", "outline")
    if fill not in design.tokens.FILL_OPACITY:
        raise ValueError(f"unknown fill {fill!r}")
    if shape.dash not in _DASH_PATTERNS:
        raise ValueError(f"unknown line style {shape.dash!r}")


def fill_opacity(fill: str) -> float:
    """How much of the stroke colour fills a shape drawn with `fill`."""
    return _TINT_OPACITY.get(fill, design.tokens.FILL_OPACITY[fill])


def line_pen(shape: Shape) -> QPen:
    """`shape._pen()` in the shape's own line style, `dash`.

    The handoff's patterns are SVG dash arrays -- lengths in pixels -- and
    `QPen.setDashPattern` counts in multiples of the pen's width instead.
    Handed over as they stand, `9 7` at a 5px stroke is a 45px dash and a
    35px gap, growing with every step thicker. Dividing by the width keeps
    the handoff's lengths at every stroke width.

    The cap goes flat for the same reason. Qt caps both ends of every dash,
    so under `_pen()`'s round cap each gap loses a whole stroke width: `9 7`
    has a 5px gap at a 2px stroke and none at all from 8px up. A flat cap
    adds nothing, and is what the handoff's own SVG draws its rectangles and
    ellipses with. Solid returns `_pen()` untouched, round cap and all, which
    is what leaves every mark made before line styles existed exactly as it
    was.

    Coordinates: the handoff's lengths are logical pixels, like the stroke
    width, and go through `Shape._scaled` as it does. The pen's width has
    already been through it, so in an export from a 1.5x monitor a 9px dash
    and a 2px stroke both span 1.5 times the pixels, and the pattern handed
    to Qt -- one divided by the other -- is the one the screen used.
    """
    pen = shape._pen()
    pattern = _DASH_PATTERNS[shape.dash]
    if not pattern:
        return pen
    # Qt paints a zero-width pen one pixel wide and counts its pattern in
    # those pixels.
    width = pen.widthF() or 1.0
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    pen.setDashPattern([shape._scaled(length) / width for length in pattern])
    return pen


def set_fill_and_outline(painter: QPainter, shape: Shape) -> None:
    """Load `painter` with a closed shape's brush and pen, for the one draw
    call that paints both. QPainter fills before it strokes, which is what
    puts `both`'s tint under its outline rather than over it.

    The tint is the stroke colour at `fill_opacity`, never a colour of its
    own: the handoff's rule that a shape has no second colour to reconcile.
    `filled` has no outline at all, as in the handoff -- the tint is the
    whole mark.
    """
    opacity = fill_opacity(shape.fill)
    if opacity:
        tint = QColor(shape.colour)
        tint.setAlphaF(tint.alphaF() * opacity)
        painter.setBrush(tint)
    else:
        painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(Qt.PenStyle.NoPen if shape.fill == "filled" else line_pen(shape))
