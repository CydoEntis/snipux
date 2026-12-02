"""Measuring what is on the screen."""

from __future__ import annotations

from snipux import output
from snipux.app.tools.screen import ToolScreen

_ASK = (
    "Hover to see how big something is, drag to measure, click to copy  ·  "
    "scroll to be more or less exact  ·  Esc"
)


class Measuring:
    def __init__(self, screen: ToolScreen):
        self._screen = screen

    def start(self) -> None:
        from snipux.measure import MeasureWindow

        desk = self._screen.open(MeasureWindow)
        if desk is None:
            return
        desk.say(_ASK)
        for window in desk.windows:
            window.chosen.connect(self._copy)
            window.toleranceChanged.connect(self._say_tolerance)

    def _copy(self, size: str) -> None:
        output.copy_text_to_clipboard(size)
        self._screen.desk.say(f"Copied {size}  ·  Esc when done")

    def _say_tolerance(self, tolerance: int) -> None:
        self._screen.desk.say(
            "Stops at any change of colour" if tolerance == 0
            else f"Lets colours differ by {tolerance}"
        )
