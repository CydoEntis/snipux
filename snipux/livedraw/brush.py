"""What the next mark on the live screen is drawn with."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor

from snipux.design import tokens
from snipux.marks import begin_stroke
from snipux.shapes import Shape

# In bar order.
LIVE_TOOLS = ("pen", "highlighter", "arrow", "rect", "ellipse")
# Red rather than a snip's acid green: it reads on a white page and on a
# dark one, which is what a call is usually showing. By its place, not its
# name: the names are shown, so they are in the language in use.
FIRST_COLOUR = tokens.INK_SWATCHES[1][1]
# One width for every tool, in logical pixels: a call shrinks and compresses
# the screen, and a snip's 3px boxes all but vanish in it.
STROKE_WIDTH = 5


@dataclass
class Brush:
    tool: str = LIVE_TOOLS[0]
    colour: str = FIRST_COLOUR

    def begin(self, point: QPointF) -> Shape | None:
        """The mark a press at `point` starts, in whatever space `point` is."""
        return begin_stroke(
            self.tool, point, colour=QColor(self.colour), stroke_width=STROKE_WIDTH
        )
