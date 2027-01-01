"""What the capture overlay's redesigned chrome is built from: the surface a
rail or a menu sits on, its buttons and their tooltips, the one open menu and
the way things come and go.

Views only. The top bar, the annotate rail, the record rail, the text bar and
the result card build on this; none of it knows what any of them does.
"""

from . import motion, style
from .button import RailButton
from .grip import Grip
from .menu import Menu, MenuRow
from .placement import menu_side, rail_position, tip_side
from .popups import MenuHost
from .surface import Separator, Surface

__all__ = [
    "Grip",
    "Menu",
    "MenuHost",
    "MenuRow",
    "RailButton",
    "Separator",
    "Surface",
    "menu_side",
    "motion",
    "rail_position",
    "style",
    "tip_side",
]
