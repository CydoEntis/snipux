"""The overlay's annotate rail, its menus, and what the drawer under it
shows for each tool.

Views only: `overlay.barhost`, `overlay.barmenus`, `overlay.tooloptions` and
`overlay.tools` wire them to the snip.
"""

from .drawer import Context, groups_for
from .menus import FinishMenu, MoreMenu
from .rail import AnnotateRail
from .rows import rows_for

__all__ = [
    "AnnotateRail",
    "Context",
    "FinishMenu",
    "MoreMenu",
    "groups_for",
    "rows_for",
]
