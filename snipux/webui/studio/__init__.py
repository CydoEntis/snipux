"""One page, never on a screen, that draws the small things Snipux floats over
the desktop. Each paints its picture of it (`painted.Painted`).

A web view in a window has Qt send the whole window through the graphics card
at every change of it. For the capture overlay, which is as large as the
desktop, that made each move of the mouse three times as slow
(docs/design/entis/architecture.md). This way its window is what it was.

The page is in a process of its own, `helper`. Starting Chromium holds up the
process it starts in for about a second, which would be the second after the
shortcut; and what it takes is only given back when that process ends.
"""

from .studio import is_ready, stop, the_studio, wake

__all__ = ["is_ready", "stop", "the_studio", "wake"]
