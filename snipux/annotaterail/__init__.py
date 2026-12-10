"""The overlay's annotate rail, its menus and its style popup.

Views only: `overlay.barhost`, `overlay.barmenus` and `overlay.tools` wire
them to the snip.
"""

from .menus import EraserMenu, FamilyStrip, FinishMenu
from .rail import MENU_SLOTS, AnnotateRail
from .rows import rows_for
from .stylepopup import StylePopup

__all__ = [
    "AnnotateRail",
    "EraserMenu",
    "FamilyStrip",
    "FinishMenu",
    "MENU_SLOTS",
    "StylePopup",
    "rows_for",
]
