"""What a scrolling screenshot says."""

from __future__ import annotations

from snipux.scrolling import Progress

START = "Scroll down"
TOO_FAST = "Too fast. Scroll back a little"
UNSURE = "Cannot place this. Scroll on slowly"
FULL = "As long as it can get. Press Done"

PROBLEMS = {Progress.LOST: TOO_FAST, Progress.UNSURE: UNSURE}

ALREADY = "A scrolling screenshot is already being taken"
CANNOT = "This screen cannot be captured while it scrolls"
NO_ROOM = "Leave some room on the screen for the Done button"
NOTHING = "Nothing was captured while scrolling."
CUT_SHORT = (
    "The screen could no longer be captured. The picture ends where it got to."
)
CHECKING = "Checking the scrolled picture for sensitive text."
NOT_CHECKED = (
    "Sensitive text was not hidden: {reason}. The picture is open in the "
    "editor, and has not been copied or saved."
)


def progress(screens: float) -> str:
    count = max(round(screens), 1)
    return f"{START} · {count} screen{'' if count == 1 else 's'}"


# Everything the bar can say, so that it can be wide enough from the start.
ALL = [progress(999), TOO_FAST, UNSURE, FULL]
