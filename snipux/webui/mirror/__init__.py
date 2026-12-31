"""A window's widgets, described so that React can draw them.

`Mirror` walks the tree and asks the registry (`drawing.py`) what each widget
is. What is described where:

- `qt.py`: Qt's own labels, buttons, fields and scroll areas
- `layouts.py`: rows, columns and grids
- `floating.py`, `controls.py`: bars, menus and cards over the desktop
- `settings.py`, `chrome.py`, `editor.py`, ...: one file per family of Snipux's widgets

They name the classes they describe rather than import them, so opening one
window never loads the others.
"""

from . import (  # noqa: F401  (each fills the registry)
    chrome, controls, drawingbar, editor, floating, guide, notes, player, qt, recents,
    recentscards, recentslooking, review, settings, settingspages, timeline, tools, walks,
)
from .walking import Mirror

__all__ = ["Mirror"]
