"""The chooser's type and glyphs."""

from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter

from snipux import design


def chooser_font(spec, mono: bool = False) -> QFont:
    """A QFont for a `tokens.BarFont` (px, weight) pair, in the face that
    resolves on this machine -- IBM Plex where installed, a platform face
    otherwise (docs/design/bars/divergences.md, "Fonts")."""
    size, weight = spec
    families = design.font_families()
    font = QFont(families.mono if mono else families.ui)
    font.setPixelSize(round(size))
    font.setWeight(QFont.Weight(weight))
    return font


def text_advance(text: str, spec, mono: bool = False) -> int:
    """Logical width of `text`, rounded up so a label is never clipped.

    Measured, never trusted to a token: every width here that holds text is
    tuned to Plex, and a fallback face has different advances.
    """
    return math.ceil(QFontMetricsF(chooser_font(spec, mono)).horizontalAdvance(text))


def draw_icon(painter: QPainter, name: str, colour: QColor, x: float, y: float, size: int) -> None:
    pixmap = design.icon(name, colour).pixmap(size, size)
    painter.drawPixmap(round(x), round(y), pixmap)


TEXT_LEFT = int(
    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
) | int(Qt.TextFlag.TextDontClip)
