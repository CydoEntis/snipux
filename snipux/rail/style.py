"""The redesigned overlay's colours, sizes and type.

Its own module rather than more of `design.tokens`, which the editor windows'
bar reads too. The accent is asked for each time: Settings can change it.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont

from snipux import design
from snipux.i18n import tr

# name -> (colour, alpha)
_COLOURS = {
    "bar": ("#1c1e22", 1.0),
    "menu": ("#212328", 1.0),
    "card": ("#181b1f", 1.0),
    "track": ("#111316", 1.0),      # under a segmented switch
    "ring": ("#ffffff", 0.07),      # the 1px edge of every surface
    "separator": ("#2e3238", 1.0),
    "icon": ("#b9bec6", 1.0),
    "icon_hover": ("#f2f4f6", 1.0),
    "text": ("#e8eaed", 1.0),
    "muted": ("#9ca2ab", 1.0),
    "key": ("#7f858e", 1.0),        # a key beside a menu row
    "button_hover": ("#24282e", 1.0),
    "button_on": ("#34373d", 1.0),
    "row_hover": ("#2c2f35", 1.0),
    "row_checked": ("#2a2d33", 1.0),
    "option_on": ("#3a3e45", 1.0),
    "triangle": ("#a9afb7", 1.0),
    "triangle_lit": ("#e8eaed", 1.0),
    "chevron": ("#8a9099", 1.0),
    "stop": ("#ef4444", 1.0),
    "stop_hover": ("#f25f5f", 1.0),
    "record_icon": ("#f87171", 1.0),    # the top bar's Record, when chosen
    "paused": ("#f5a65b", 1.0),
    "tip": ("#0f1114", 1.0),
    "tip_key": ("#8a9099", 1.0),
}

# The ink the style popup and the text bar offer, in order. The first is the
# default.
INK_COLOURS = [
    ("#facc15", tr("Yellow")),
    ("#ef4444", tr("Red")),
    ("#38bdf8", tr("Blue")),
    ("#a8e063", tr("Green")),
    ("#ffffff", tr("White")),
    ("#111316", tr("Black")),
]


class Metric:
    BAR_RADIUS = 10
    BAR_PAD = 5
    MENU_RADIUS = 9
    MENU_PAD = 5
    MENU_MIN_W = 210
    MENU_GAP = 10           # between a menu and what it opened from
    GAP = 2                 # between buttons
    BUTTON = 32
    BUTTON_SMALL = 30       # in the text bar and the style popup
    BUTTON_RADIUS = 5
    ICON = 18
    ROW_H = 32
    ROW_ICON = 16
    TRIANGLE = 7            # the corner mark on a button with more options
    TRIANGLE_INSET = 2
    SEPARATOR_H = 20
    SEPARATOR_MARGIN = 4
    COPY_ARROW_W = 22       # the chevron beside the green button
    SPLIT_ARROW_W = 16      # the chevron beside Mic and Webcam
    RAIL_GAP = 12           # between the selection and its rail
    EDGE_MARGIN = 8         # between any chrome and the monitor's edge
    TIP_DELAY_MS = 250
    TIP_GAP = 8
    HOVER_MS = 120
    CHEVRON_MS = 200


def colour(name: str) -> QColor:
    """One of the colours above. `accent` and `accent_ink` (text on it) are
    the user's own, and `accent_hover` a lighter shade of it."""
    if name == "accent":
        return QColor(design.tokens.Color.ACCENT)
    if name == "accent_hover":
        return QColor(design.tokens.Color.ACCENT).lighter(108)
    if name == "accent_ink":
        return QColor(design.tokens.Color.ACCENT_FG)
    value, alpha = _COLOURS[name]
    result = QColor(value)
    result.setAlphaF(alpha)
    return result


def font(size: int, weight: int = 500, *, mono: bool = False) -> QFont:
    """`size` in logical pixels."""
    families = design.font_families()
    result = QFont(families.mono if mono else families.ui)
    result.setPixelSize(size)
    result.setWeight(QFont.Weight(weight))
    return result
