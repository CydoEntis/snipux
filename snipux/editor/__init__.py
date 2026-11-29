"""The editor window: every screenshot and recording opened for editing, in
one place.

A title bar, a strip of what is open and what was saved lately, and beside
it the image editor or the player for whichever of them is picked. Each
file keeps its own `ReviewWindow` or `PlayerWindow`, embedded as a page, so
going from one to another never costs the ink or the trim left on the
first. Those two own everything about editing a file; this owns only which
one is showing.

A view. Nothing here knows about the tray or the capture that a file came
from -- `app.py` hands pages over through `add` and hears back about
exports and closing.
"""

from .window import EditorWindow

__all__ = ["EditorWindow"]
