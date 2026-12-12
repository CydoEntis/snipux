"""Putting what a tool wrote on Snipux's Recent list.

The same list, through the same call, as a snip or recording the app saves:
the running Snipux reads it afresh each time it shows it, so the file turns
up in the editor's file list and the recents without this process talking
to that one.
"""

from __future__ import annotations

from pathlib import Path

from snipux import config

from .notes import tell

# Said in the description of every tool that writes a file, so a model knows
# the user can be shown it.
SHOWN_WITH_OPEN_IN_EDITOR = (
    "The file goes on Snipux's Recent list, and open_in_editor shows it to the "
    "user in Snipux's editor."
)


def remember(*paths: Path) -> None:
    for path in paths:
        if not config.add_recent_capture(path):
            tell(f"{path} could not be put on the Recent list")
