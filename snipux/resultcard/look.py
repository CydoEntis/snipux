"""The card's sizes and colours.

Its own rather than `rail.style`'s: the card is a surface of its own, and
only the accent is shared with the bars.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontMetricsF

from snipux.rail import style

WIDTH = 384
PAD = 10
GAP = 12                # between the thumbnail and the words
RADIUS = 12
THUMB_W, THUMB_H = 116, 72
THUMB_RADIUS = 7
THUMB_ROOM = 2          # round the thumbnail, for it to grow into on hover
BUTTON_H = 28
BUTTON_GAP = 6
BODY_W = WIDTH - 2 * PAD - THUMB_W - GAP
DISMISS = 24
DISMISS_INSET = 6
TITLE_GAP = 3           # between the title and the detail
BUTTONS_GAP = 6         # at least, between the detail and the buttons

_COLOURS = {
    "ground": ("#17191c", 0.96),
    "ring": ("#ffffff", 0.07),
    "thumb_ring": ("#ffffff", 0.10),
    "title": ("#f2f4f6", 1.0),
    "detail": ("#8a9099", 1.0),
    "button": ("#24282d", 1.0),
    "button_hover": ("#2f3439", 1.0),
    "button_text": ("#d5d9de", 1.0),
    "button_text_hover": ("#ffffff", 1.0),
    "dismiss_hover": ("#2a2e33", 1.0),
    "badge": ("#000000", 0.72),
}


def colour(name: str) -> QColor:
    value, alpha = _COLOURS[name]
    result = QColor(value)
    result.setAlphaF(alpha)
    return result


def title_font() -> QFont:
    return style.font(13, 600)


def detail_font() -> QFont:
    return style.font(12, 400, mono=True)


def button_font() -> QFont:
    return style.font(12, 500)


def line_height(font: QFont) -> int:
    return round(QFontMetricsF(font).height() + 0.5)


def height() -> int:
    """Of every card, whatever it says: the words and the buttons, or the
    thumbnail where that is taller."""
    words = line_height(title_font()) + TITLE_GAP + line_height(detail_font())
    return 2 * PAD + max(THUMB_H, words + BUTTONS_GAP + BUTTON_H)
