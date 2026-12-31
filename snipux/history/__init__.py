"""What snipux recently copied and saved, put up over the monitor in use to look
at, copy again, edit, pin or throw away: on the clothesline, in the grid, or in
the stack.

Opened from the tray menu or its own shortcut. Views only: what is asked of something
is reported as `acted` and `app` does it -- the same split flowbars keeps.

The two lists come from where they already live: `output.copy_history()` (in
memory, gone at quit) and the Recent list in `config.json`. Nothing here keeps
a list of its own.
"""

from .actions import Action
from .entries import Entry, file_of, is_recording, picture_of, taken_at, when
from .catalog import Catalog
from .dragging import drag_out
from .overlay import RecentsOverlay
from .search import WordIndex
from .thumbnails import (
    VIDEO_SUFFIXES,
    ThumbnailWarmup,
    cached_thumbnail,
    is_blank,
    remember_thumbnail,
    saved_thumbnail,
)

__all__ = [
    "drag_out",
    "VIDEO_SUFFIXES",
    "Action",
    "Entry",
    "Catalog",
    "RecentsOverlay",
    "ThumbnailWarmup",
    "WordIndex",
    "is_recording",
    "picture_of",
    "cached_thumbnail",
    "is_blank",
    "remember_thumbnail",
    "saved_thumbnail",
    "taken_at",
    "file_of",
    "when",
]
