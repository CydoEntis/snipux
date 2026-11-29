"""The history panel: a narrow column down the right of the screen listing
what snipux recently copied and saved, large enough to recognise a snip by
its picture rather than its filename, and a click away from the clipboard.

Opened by clicking the tray icon (and from the tray menu, since
GNOME's indicator passes no clicks on). A view only: it reports a click as
`copy_requested`/`open_requested` and `app.py` decides what that means --
the same split flowbars.py keeps.

The two lists come from where they already live: `output.copy_history()`
(in memory, gone at quit) and the Recent list in `config.json`. Nothing
here keeps a list of its own.
"""

from .card import when
from .metrics import PANEL_W
from .panel import HistoryPanel
from .thumbnails import (
    VIDEO_SUFFIXES,
    ThumbnailWarmup,
    remember_thumbnail,
    saved_thumbnail,
)

__all__ = [
    "PANEL_W",
    "VIDEO_SUFFIXES",
    "HistoryPanel",
    "ThumbnailWarmup",
    "remember_thumbnail",
    "saved_thumbnail",
    "when",
]
