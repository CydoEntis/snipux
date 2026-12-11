"""Writing a snip to disk without waiting for it."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage

from .. import log, setup_desktop
from ..i18n import tr
from ..worker import start_thread
from . import files


class _SaveJob(QObject):
    """Carries one background write's result back to the UI thread."""

    written = Signal(object)  # OSError | None


# Held until each lands: nothing else refers to a job once its caller's
# window has closed, and a collected one never delivers its signal.
_save_jobs: set[_SaveJob] = set()


def _write_for_job(job: _SaveJob, image: QImage, path: Path) -> None:
    try:
        files.write_image(image, path)
    except OSError as exc:
        job.written.emit(exc)
    except Exception as exc:  # noqa: BLE001 -- the thread's outer boundary
        # Left uncaught, this ends the thread with nothing reported: no
        # file, no clipboard copy and no notice, and the snip is simply
        # gone. Reported as the failed write it amounts to.
        log.note(f"Note: saving {path.name} stopped unexpectedly: {exc!r}")
        job.written.emit(OSError(tr("could not write {path}", path=path)))
    else:
        job.written.emit(None)


def save_image_later(
    image: QImage,
    directory: Path | str | None = None,
    *,
    on_written: Callable[[Path, OSError | None], None],
    pattern: str | None = None,
) -> Path:
    """`save_image`, with the picture encoded on a worker thread: returns the
    path at once and calls `on_written(path, error)` on the UI thread when
    the file is there, or with the `OSError` when it could not be written.

    For a caller with a window to get out of the way first. Encoding
    measures 14 ms for a 1200x800 snip but 130-190 ms at 4K and over 300 ms
    for a 5120x2880 desktop, and the overlay used to stay frozen on screen
    for all of it.

    `image` must be the caller's to give away: the worker reads it while
    the UI thread carries on. The name is chosen here, up front, and kept
    for this write -- see `files._promised_paths`. Raises `OSError` only where
    `save_image` would before writing anything: the folder cannot be made.

    The worker is not a daemon thread, so quitting waits for a write in
    progress instead of abandoning the picture; `on_written` is not called
    for one that finishes that late.
    """
    path = files._unused_path(directory, pattern, setup_desktop.load_screenshot_format())
    files._promised_paths.add(path)
    job = _SaveJob()
    _save_jobs.add(job)

    def landed(error: OSError | None) -> None:
        files._promised_paths.discard(path)
        _save_jobs.discard(job)
        on_written(path, error)

    # Queued: emitted from the worker, delivered here.
    job.written.connect(landed, Qt.ConnectionType.QueuedConnection)
    start_thread(job, partial(_write_for_job, job, image, path), "snipux-save", daemon=False)
    return path


def saves_in_flight() -> int:
    """How many `save_image_later` writes have not reported back yet."""
    return len(_save_jobs)
