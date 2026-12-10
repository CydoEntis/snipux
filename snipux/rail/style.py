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
    "bar": ("#17191c", 0.96),
    "menu": ("#1e2125", 1.0),
    "card": ("#181b1f", 1.0),
    "track": ("#0f1113", 1.0),      # under a segmented switch
    "ring": ("#ffffff", 0.07),      # the 1px edge of a bar
    "menu_ring": ("#ffffff", 0.08),
    "separator": ("#2e3238", 1.0),
    "icon": ("#a3a9b1", 1.0),
    "icon_hover": ("#f2f4f6", 1.0),
    "off": ("#6b7178", 1.0),        # a device that is off
    "text": ("#e8eaed", 1.0),
    "row_text": ("#e0e3e7", 1.0),
    "label": ("#d5d9de", 1.0),      # the top bar's choice
    "muted": ("#9ca2ab", 1.0),
    "key": ("#8a9099", 1.0),        # a key beside a menu row
    "danger": ("#f38b8b", 1.0),
    "button_hover": ("#25282d", 1.0),
    "button_on": ("#2f3338", 1.0),
    "row_hover": ("#2a2e33", 1.0),
    "option_on": ("#3a3e45", 1.0),
    "chevron": ("#8a9099", 1.0),
    "stop": ("#ef4444", 1.0),
    "stop_hover": ("#f25f5f", 1.0),
    "on_stop": ("#ffffff", 1.0),
    "record_icon": ("#f87171", 1.0),    # the top bar's Record, when chosen
    "paused": ("#f5c518", 1.0),
    "meter_off": ("#4b5058", 1.0),
    "tip": ("#0f1113", 1.0),
    "tip_key": ("#9ca2ab", 1.0),
    "toast": ("#1c1e22", 1.0),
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
    BAR_RADIUS = 12
    BAR_PAD = 4
    MENU_RADIUS = 10
    MENU_PAD = 4
    MENU_MIN_W = 200
    MENU_GAP = 10           # between a menu and what it opened from
    GAP = 1                 # between buttons of a group
    GROUP_GAP = 10          # between groups; there are no divider lines
    BUTTON = 34
    BUTTON_SMALL = 30       # in the text bar and the style popup
    BUTTON_RADIUS = 8
    PILL_RADIUS = 9         # the Copy and Record buttons
    ICON = 18
    ICON_STROKE = 1.75
    ROW_H = 32
    ROW_ICON = 15
    TRIANGLE = 4            # the corner mark on a button with more options
    TRIANGLE_INSET = 4
    DISABLED_OPACITY = 0.28
    SEPARATOR_H = 20
    SEPARATOR_MARGIN = 4
    COPY_ARROW_W = 24       # the chevron beside the Copy and Record buttons
    RAIL_GAP = 16           # between the selection and its rail
    EDGE_MARGIN = 8         # between any chrome and the monitor's edge
    TIP_DELAY_MS = 350
    TIP_GAP = 8
    HOVER_MS = 120
    CHEVRON_MS = 200
    TOAST_BELOW = 80        # from the selection's bottom edge to a toast
    TOAST_MS = 1700


def colour(name: str) -> QColor:
    """One of the colours above. `accent` and `accent_ink` (text on it) are
    the user's own, and `accent_hover` a lighter shade of it."""
    if name == "accent":
        return QColor(design.tokens.Color.ACCENT)
    if name == "accent_hover":
        # White at 18% over it.
        accent = QColor(design.tokens.Color.ACCENT)
        return QColor.fromRgbF(*(part + (1 - part) * 0.18 for part in accent.getRgbF()[:3]))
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
