"""The typefaces a label can be set in.

None is bundled, so each is a list: the design's face first, then what a
machine without it is likely to have. Pass it to `QFont.setFamilies`.
"""

from __future__ import annotations

from PySide6.QtGui import QFont

from snipux import design


def text_families(kind: str) -> list[str]:
    """For a `marks.TEXT_FONTS` name; the sans for one nobody knows."""
    system = design.font_families()
    return {
        "sans": ["Inter", system.ui],
        "serif": ["Georgia", "Times New Roman", "Liberation Serif", "DejaVu Serif"],
        "mono": ["JetBrains Mono", system.mono],
        "hand": ["Caveat", "Segoe Print", "Comic Neue", "Comic Sans MS", "cursive"],
    }.get(kind, ["Inter", system.ui])


def text_font(kind: str, pixels: int, *, bold: bool) -> QFont:
    font = QFont()
    font.setFamilies(text_families(kind))
    if kind == "hand":
        font.setStyleHint(QFont.StyleHint.Cursive)
    elif kind == "serif":
        font.setStyleHint(QFont.StyleHint.Serif)
    elif kind == "mono":
        font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPixelSize(pixels)
    font.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    return font
