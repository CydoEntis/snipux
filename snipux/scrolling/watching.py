"""Watching a region while the user scrolls it.

Grabs a frame, joins it, and only then grabs the next: a machine too slow for
the pace gets fewer frames, never a queue of old ones. Joining is done off
the UI thread, and grabbing too where the backend allows it.
"""

from __future__ import annotations

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QImage

from snipux import log
from snipux.worker import Worker

from .grabbing import RegionGrabber
from .progress import Progress

# Between the end of one grab and the next. Quick enough to see a page that
# is being scrolled a screen a second several times over.
_PAUSE_MS = 40
# This many grabs failing in a row is not going to get better.
_MAX_FAILURES = 5


class ScrollWatch(QObject):
    # What the last frame did, and how many regions tall the picture is.
    progressed = pyqtSignal(object, float)
    # Grabbing stopped working. The picture so far is still there to finish.
    failed = pyqtSignal(str)
    # The picture, or a null image where there was none.
    finished = pyqtSignal(QImage)

    def __init__(self, grabber: RegionGrabber, parent: QObject | None = None):
        # Here: a process that never takes one has no use for it.
        from .joining import Joiner

        super().__init__(parent)
        self._grabber = grabber
        self._joiner = Joiner()
        self._worker = Worker("snipux-scrolling")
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
        """Stop, and hand over the picture as it is once the frame being
        joined is in it."""
        self._stop()
        self._worker.run(self._joiner.finish, self._on_picture)
        self._worker.stop()

    def finish_now(self, seconds: float) -> QImage:
        """The same, waited for."""
        self._stop()
        picture = self._worker.wait_for(self._joiner.finish, seconds)
        self._worker.stop()
        return picture if picture is not None else QImage()

    def drop(self) -> None:
        self._stop()
        self._worker.stop()

    def _stop(self) -> None:
        self._running = False
        self._timer.stop()

    def _grab_next(self) -> None:
        if not self._grabber.needs_ui_thread:
            self._worker.run(lambda: self._join(self._grabber.grab()), self._on_joined)
            return
        try:
            frame = self._grabber.grab()
        except Exception as exc:  # noqa: BLE001 -- a failed grab is one lost frame
            self._on_joined(None, exc)
            return
        self._worker.run(lambda: self._join(frame), self._on_joined)

    def _join(self, frame: QImage) -> tuple[Progress, float]:
        """On the worker. A frame the same as the last tells nothing new, and
        what that one did still stands."""
        if self._last is None or frame != self._last:
            self._progress = self._joiner.add(frame)
            self._last = frame
        return self._progress, self._joiner.screens

    def _on_joined(self, result, error: Exception | None) -> None:
        if not self._running:
            return
        if error is not None:
            self._on_failure(error)
            return
        self._failures = 0
        self._timer.start(_PAUSE_MS)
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
