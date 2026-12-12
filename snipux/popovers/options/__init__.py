"""The options of the tool in hand: colour, size with a preview, and the
choices its kind of mark has, in a panel attached to a bar of tools.

One panel for both bars that draw on a snip -- the image editor's rail and the
overlay's annotate rail -- so the two cannot drift apart. Each window says
what it shows (`PopupState`) and does what is picked; the panel decides
nothing. `panel` is also what the image editor's rail and menus are drawn on.
"""

from . import panel
from .popup import ToolPopup
from .sizerow import accent_slider
from .state import Action, Palette, PopupState, Size

__all__ = ["Action", "Palette", "PopupState", "Size", "ToolPopup", "accent_slider", "panel"]
