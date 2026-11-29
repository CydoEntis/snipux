"""The player's colours, as Qt has them."""

from __future__ import annotations

from PyQt6.QtGui import QColor


def rgba(hex_colour: str, alpha: float) -> QColor:
    """`hex_colour` at `alpha` (0..1).

    The handoff writes these as `rgba(255,255,255,.12)`; the tokens keep the
    hex and the alpha separately so a colour is named once, and this is
    where the two are put back together.
    """
    colour = QColor(hex_colour)
    colour.setAlphaF(alpha)
    return colour
