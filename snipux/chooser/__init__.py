"""The top bar a snip opens with, and the choices behind it.

HANDOFF.md of the 2026 redesign, "Top bar", is the design:

    [Screenshot | Record]  |  [glyph Region v]  |  [x]

16px under the top edge of the monitor being worked on. The dropdown holds
what to capture and, for a screenshot, the delay, what happens after
selecting and Hide sensitive.

Picking a mode does not arm it. The bar stays up until the user drags or
clicks a window; the modes with nothing left to aim at capture on the pick.
It leaves once a selection exists, and Space brings it back.

UI and state only. `OverlayWindow` decides what a mode does, which monitor
the bar is on, and when a selection exists. What has been chosen, and what
can be, is `choices.Choices`, which draws nothing.
"""

from .chooser import Chooser
from .topbar import ChooserRow

__all__ = ["Chooser", "ChooserRow"]
