"""The overlay's annotate rail, its menus, and what its options panel shows.

Views only: `overlay.barhost`, `overlay.barmenus` and `overlay.tools` wire
them to the snip.
"""

from .menus import FamilyStrip, FinishMenu, MarkerStrip, MoreMenu
from .rail import AnnotateRail
from .options import PALETTE, options_for
from .rows import rows_for
from .tools import MENU_SLOTS

__all__ = [
    "AnnotateRail",
    "FamilyStrip",
    "FinishMenu",
    "MENU_SLOTS",
    "MarkerStrip",
    "MoreMenu",
    "PALETTE",
    "options_for",
    "rows_for",
]
