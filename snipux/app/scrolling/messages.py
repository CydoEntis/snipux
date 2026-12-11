"""What a scrolling screenshot says."""

from __future__ import annotations

from snipux.i18n import ntr, tr
from snipux.scrolling import Progress

START = tr("Scroll down")
TOO_FAST = tr("Too fast. Scroll back a little")
UNSURE = tr("Cannot place this. Scroll on slowly")
FULL = tr("As long as it can get. Press Done")

PROBLEMS = {Progress.LOST: TOO_FAST, Progress.UNSURE: UNSURE}

ALREADY = tr("A scrolling screenshot is already being taken")
CANNOT = tr("This screen cannot be captured while it scrolls")
NO_ROOM = tr("Leave some room on the screen for the Done button")
NOTHING = tr("Nothing was captured while scrolling.")
CUT_SHORT = tr(
    "The screen could no longer be captured. The picture ends where it got to."
)
CHECKING = tr("Checking the scrolled picture for sensitive text.")
# Filled in with `.format(reason=...)` where it is said.
NOT_CHECKED = tr(
    "Sensitive text was not hidden: {reason}. The picture is open in the "
    "editor, and has not been copied or saved."
)


def progress(screens: float) -> str:
    count = max(round(screens), 1)
    return ntr("Scroll down · {n} screen", "Scroll down · {n} screens", count)


# Everything the bar can say, so that it can be wide enough from the start.
ALL = [progress(999), TOO_FAST, UNSURE, FULL]
