"""The clothesline: what snipux recently copied and saved, hung on a rope
over the monitor in use, to look at, copy again, edit, pin or throw away.

Opened by clicking the tray icon (and from the tray menu, since GNOME's
indicator passes no clicks on). Views only: what is asked of something on the
line is reported as `acted` and `app` does it -- the same split flowbars keeps.

The two lists come from where they already live: `output.copy_history()` (in
memory, gone at quit) and the Recent list in `config.json`. Nothing here keeps
a list of its own.
"""

from .actions import Action
from .entries import Entry, is_recording, picture_of, when
from .overlay import ClotheslineOverlay
from .thumbnails import (
    VIDEO_SUFFIXES,
    ThumbnailWarmup,
    remember_thumbnail,
    saved_thumbnail,
)

__all__ = [
    "VIDEO_SUFFIXES",
    "Action",
    "ClotheslineOverlay",
    "Entry",
    "ThumbnailWarmup",
    "is_recording",
    "picture_of",
    "remember_thumbnail",
    "saved_thumbnail",
    "when",
]
