"""The overlay's annotate rail, its menus and its style popup.

Views only: `overlay.barhost`, `overlay.barmenus` and `overlay.tools` wire
them to the snip.
"""

from .menus import FamilyStrip, FinishMenu, MarkerStrip, MoreMenu
from .rail import AnnotateRail
from .rows import rows_for
from .stylepopup import StylePopup
from .tools import MENU_SLOTS

__all__ = [
    "AnnotateRail",
    "FamilyStrip",
    "FinishMenu",
    "MENU_SLOTS",
    "MarkerStrip",
    "MoreMenu",
    "StylePopup",
    "rows_for",
]
