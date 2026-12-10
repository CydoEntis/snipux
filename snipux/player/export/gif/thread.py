"""A GIF file written on a thread of its own: a busy 640-wide frame takes up
to a tenth of a second, and a GIF's frames come fifteen to the second."""

from __future__ import annotations

import queue
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from .... import log
from ....worker import start_thread
from .writer import GifWriter
from ....i18n import tr


class GifThread(QObject):
    wrote_one = Signal()
    # Why it failed, or nothing.
    closed = Signal(str)

    def __init__(self, part: Path, name: str, parent: QObject | None = None):
        super().__init__(parent)
        self.part = part
        self._name = name               # of the file the user asked for
        # (a picture, when it is shown from), and at the end only a time.
        self._frames: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None
        self._stopped = False

    @property
    def has_started(self) -> bool:
        return self._thread is not None

    @property
    def waiting(self) -> int:
        return self._frames.qsize()

    def add(self, image: QImage, at: float) -> None:
        if self._thread is None:
            self._thread = start_thread(self, self._run, "snipux-gif", daemon=False)
        self._frames.put((image, at))

    def end(self, at: float) -> None:
        self._frames.put(at)

    def stop(self) -> None:
        self._stopped = True
        if self._thread is not None:
            # Wakes it, and it sees that this is over.
            self._frames.put(0.0)
            self._thread.join(2.0)

    def _run(self) -> None:
        why = ""
        try:
            self._write()
        except OSError as exc:
            why = tr("could not write {name}: {error}", name=self._name, error=exc)
        except Exception as exc:  # noqa: BLE001 -- the thread's outer boundary
            log.note(f"Note: writing a GIF stopped unexpectedly: {exc!r}")
            why = tr("the GIF could not be written")
        try:
            self.closed.emit(why)
        except RuntimeError:
            pass                # closed with the export still running

    def _write(self) -> None:
        writer = None
        with open(self.part, "wb") as out:
            while True:
                item = self._frames.get()
                if self._stopped:
                    return
                if not isinstance(item, tuple):
                    writer.finish(item)
                    return
                image, at = item
                if writer is None:
                    writer = GifWriter(out, image.width(), image.height())
                writer.add(image, at)
                self.wrote_one.emit()
