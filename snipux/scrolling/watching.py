"""Watching a region while the user scrolls it.

Joining a frame takes several times as long as grabbing one, and a page turned
quickly is past its next piece by then. So grabbing goes on meanwhile, and what
is not joined yet waits, a few frames at most: a wheel is turned in bursts, and
the rest between two is when joining catches up. Joining is done off the UI
thread, and grabbing too where the backend allows it.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage

from snipux import log
from snipux.worker import Worker

from .grabbing import RegionGrabber
from .progress import Progress

# Between the end of one grab and the next. Quick enough to see a page that
# is being scrolled a screen a second several times over.
_PAUSE_MS = 40
# What may wait to be joined. With this much waiting the next grab waits too.
_MOST_WAITING, _MOST_WAITING_BYTES = 8, 200_000_000
# This many grabs failing in a row is not going to get better.
_MAX_FAILURES = 5


class ScrollWatch(QObject):
    # What the last frame did, and how many regions tall the picture is.
    progressed = Signal(object, float)
    # Grabbing stopped working. The picture so far is still there to finish.
    failed = Signal(str)
    # The picture, or a null image where there was none.
    finished = Signal(QImage)

    def __init__(self, grabber: RegionGrabber, parent: QObject | None = None):
        # Here: a process that never takes one has no use for it.
        from .joining import Joiner

        super().__init__(parent)
        self._grabber = grabber
        self._joiner = Joiner()
        self._worker = Worker("snipux-scrolling")
        self._grabs = Worker("snipux-scrolling-grabs")
        self._waiting = self._frame_bytes = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._grab_next)
        self._running = False
        self._failures = 0
        self._last: QImage | None = None
        self._progress = Progress.STARTED

    def start(self, after_ms: int = 0) -> None:
        self._running = True
        self._timer.start(after_ms)

    def finish(self) -> None:
        """Stop, and hand over the picture as it is once every frame taken
        so far is in it."""
        self._stop()
        # Behind the grab that may still be going on.
        self._grabs.run(self._put_together, lambda result, error: None)
        self._grabs.stop()

    def _put_together(self) -> None:
        self._worker.run(self._joiner.finish, self._on_picture)
        self._worker.stop()

    def finish_now(self, seconds: float) -> QImage:
        """The same, waited for."""
        self._stop()
        self._grabs.wait_for(lambda: None, seconds)
        picture = self._worker.wait_for(self._joiner.finish, seconds)
        self._stop_working()
        return picture if picture is not None else QImage()

    def drop(self) -> None:
        self._stop()
        self._stop_working()

    def _stop_working(self) -> None:
        # The grab going on still has a frame to leave with the worker.
        self._grabs.run(self._worker.stop, lambda result, error: None)
        self._grabs.stop()

    def _stop(self) -> None:
        self._running = False
        self._timer.stop()

    def _grab_next(self) -> None:
        if not self._grabber.needs_ui_thread:
            self._grabs.run(self._take, self._on_taken)
            return
        try:
            size = self._take()
        except Exception as exc:  # noqa: BLE001 -- a failed grab is one lost frame
            self._on_taken(None, exc)
            return
        self._on_taken(size, None)

    def _take(self) -> int:
        """Grab a frame and leave it to be joined; how many bytes it is."""
        frame = self._grabber.grab()
        self._worker.run(lambda: self._join(frame), self._on_joined)
        return frame.sizeInBytes()

    def _on_taken(self, size: int | None, error: Exception | None) -> None:
        if not self._running:
            return
        if error is not None:
            self._on_failure(error)
            return
        self._failures = 0
        self._waiting += 1
        self._frame_bytes = size
        if self._has_room:
            self._timer.start(_PAUSE_MS)

    @property
    def _has_room(self) -> bool:
        """A frame too large for that many of its kind still gets its turn."""
        room = _MOST_WAITING_BYTES // max(self._frame_bytes, 1)
        return self._waiting < max(1, min(_MOST_WAITING, room))

    def _join(self, frame: QImage) -> tuple[Progress, float]:
        """On the worker. A frame the same as the last tells nothing new, and
        what that one did still stands."""
        if self._last is None or frame != self._last:
            self._progress = self._joiner.add(frame)
            self._last = frame
        return self._progress, self._joiner.screens

    def _on_joined(self, result, error: Exception | None) -> None:
        # A quick join is heard of before the grab it came from: below nothing
        # for that moment, and never a full queue.
        was_full = not self._has_room
        self._waiting -= 1
        if not self._running:
            return
        if was_full and self._has_room:
            self._timer.start(_PAUSE_MS)
        if error is not None:
            log.note(f"Note: a scrolling screenshot's frame was not joined: {error}")
            return
        self.progressed.emit(*result)
        if result[0] is Progress.FULL:
            self._stop()

    def _on_failure(self, error: Exception) -> None:
        log.note(f"Note: a scrolling screenshot's frame was lost: {error}")
        self._failures += 1
        if self._failures < _MAX_FAILURES:
            self._timer.start(_PAUSE_MS)
            return
        self._stop()
        self.failed.emit(str(error))

    def _on_picture(self, picture, error: Exception | None) -> None:
        if error is not None:
            log.note(f"Note: a scrolling screenshot could not be put together: {error}")
        self.finished.emit(picture if picture is not None else QImage())
