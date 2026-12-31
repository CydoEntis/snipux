"""Small copies of what was saved, kept so that asking twice reads once."""

from __future__ import annotations

import threading
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QImage, QImageReader

from ..worker import start_thread

# Wide enough for the panel's preview at 2x, so a thumbnail made once serves
# both the panel and the tray menu's small icons.
_THUMB_EDGE = 640

_LOOK_AT = 12
_NEARLY_BLACK = 14

VIDEO_SUFFIXES = {".mp4", ".webm", ".mkv", ".mov"}

# Path -> (the file's mtime when the thumbnail was made, the thumbnail),
# least recently used first. Bounded: a session runs for days, and one entry
# per save ever made is ~1 MB each that nothing would ever ask for again.
# Fewer than the Recent list is long: Recents asks only for what it paints,
# and reads one again if it has been dropped.
_THUMBNAIL_CACHE_MAX = 64
_thumbnails: OrderedDict[Path, tuple[int, QImage | None]] = OrderedDict()
# `ThumbnailWarmup` fills the cache from its own thread.
_thumbnails_lock = threading.Lock()


def saved_thumbnail(path: Path) -> QImage | None:
    """A small copy of the image at `path`, or None for anything that is not
    one (a recording, a file gone missing). Cached by modification time: the
    tray menu asks for these every time it opens, and decoding a full-screen
    PNG each time would make it visibly slow to appear."""
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    with _thumbnails_lock:
        cached = _thumbnails.get(path)
        if cached is not None and cached[0] == stamp:
            _thumbnails.move_to_end(path)
            return cached[1]
    thumbnail = _read_thumbnail(path)
    _cache_thumbnail(path, stamp, thumbnail)
    return thumbnail


def cached_thumbnail(path: Path) -> QImage | None:
    """`saved_thumbnail`'s answer if it already has one, without reading."""
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    with _thumbnails_lock:
        cached = _thumbnails.get(path)
    return cached[1] if cached is not None and cached[0] == stamp else None


def remember_thumbnail(path: Path, image: QImage) -> None:
    """Make the thumbnail for `path` from `image`, the picture just written
    there, so the tray menu rebuilt a moment later does not decode the file
    it was saved to -- about 70 ms for a 4K PNG, on the UI thread, measured
    on Windows."""
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return
    if image.isNull():
        return
    size = _thumbnail_size(image.size())
    thumbnail = image.copy() if size == image.size() else image.scaled(
        size,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    _cache_thumbnail(path, stamp, thumbnail)


def is_blank(image: QImage) -> bool:
    """Whether there is nothing to see in it: the first frame of a recording
    is often black, or the desktop fading in."""
    small = image.scaled(_LOOK_AT, _LOOK_AT, mode=Qt.TransformationMode.SmoothTransformation)
    return all(
        small.pixelColor(x, y).lightness() < _NEARLY_BLACK
        for x in range(small.width()) for y in range(small.height())
    )


def _thumbnail_size(size: QSize) -> QSize:
    """`size` fitted inside the thumbnail edge, never scaled up. Pixels of
    the image, not of any screen."""
    if size.width() <= _THUMB_EDGE and size.height() <= _THUMB_EDGE:
        return size
    return size.scaled(_THUMB_EDGE, _THUMB_EDGE, Qt.AspectRatioMode.KeepAspectRatio)


def _read_thumbnail(path: Path) -> QImage | None:
    if path.suffix.lower() in VIDEO_SUFFIXES:
        return None
    reader = QImageReader(str(path))
    size = reader.size()
    if size.isValid():
        # Scaled by the reader, so no full-size copy is handed back here to
        # shrink. A format that can decode small (JPEG) also reads faster;
        # PNG cannot, and takes as long as it did -- which is why a fresh
        # save goes through `remember_thumbnail` instead.
        reader.setScaledSize(_thumbnail_size(size))
    image = reader.read()
    return None if image.isNull() else image


def _cache_thumbnail(path: Path, stamp: int, thumbnail: QImage | None) -> None:
    with _thumbnails_lock:
        _thumbnails[path] = (stamp, thumbnail)
        _thumbnails.move_to_end(path)
        while len(_thumbnails) > _THUMBNAIL_CACHE_MAX:
            _thumbnails.popitem(last=False)


class ThumbnailWarmup(QObject):
    """Makes the thumbnails for `paths` off the UI thread, then says so.

    For launch: the Recent list survives a restart and the cache does not,
    so the first tray menu after one decoded every recent save before it
    could appear -- about 70 ms each for a 4K PNG. `QImageReader` and
    `QImage` need no GUI thread; the same plain daemon thread and signal
    `updates.UpdateCheck` uses, for the same reasons.
    """

    finished = Signal()

    def __init__(self, paths: list[Path], parent: QObject | None = None):
        super().__init__(parent)
        self._paths = list(paths)

    def start(self) -> None:
        start_thread(self, self._run, "snipux-thumbnails")

    def _run(self) -> None:
        for path in self._paths:
            saved_thumbnail(path)
        self.finished.emit()
