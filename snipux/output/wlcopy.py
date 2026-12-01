"""Keeping a copy past the process that made it, with `wl-copy`."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from functools import partial
from typing import Callable

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication

from .. import log

# `wl-copy` hands the data to a child of its own and returns in a few
# milliseconds -- or never, on a compositor that will not take the selection.
# Long enough for a loaded machine, short enough to sit through once on the
# way out.
WL_COPY_TIMEOUT_SECONDS = 3.0
# How long the worker below waits for the UI thread to answer a question. Only
# a quit leaves one unanswered, and then the copy is the thing to keep.
_ASK_TIMEOUT_SECONDS = 1.0


@dataclass(eq=False)
class _KeepJob:
    """One copy on its way to `wl-copy`."""

    # Run on the worker: a 4K picture takes 130-190 ms to encode.
    encode: Callable[[], bytes]
    run: Callable[..., object]
    # Whether Snipux held the clipboard once this was put on it, and so
    # whether no longer holding it means something else was copied since.
    owned: bool
    answered: threading.Event = field(default_factory=threading.Event)
    still_owned: bool = True


class _KeepRelay(QObject):
    """Asks, from the worker, whether Snipux still holds the clipboard: only
    the UI thread may look at it."""

    asked = pyqtSignal(object)  # _KeepJob

    def __init__(self):
        super().__init__()
        # Queued: emitted from the worker, answered on the UI thread.
        self.asked.connect(self._answer, Qt.ConnectionType.QueuedConnection)

    def _answer(self, job: _KeepJob) -> None:
        job.still_owned = QGuiApplication.clipboard().ownsClipboard()
        job.answered.set()


class _Keeper:
    """The worker thread, there while there is a copy to hand over."""

    def __init__(self):
        self._lock = threading.Lock()
        # The newest copy not yet started on. One slot: a copy made while
        # another is waiting replaces it, as it has on the clipboard already.
        self._next: _KeepJob | None = None
        self._running = False
        self._relay: _KeepRelay | None = None

    def running(self) -> bool:
        with self._lock:
            return self._running

    def add(self, job: _KeepJob) -> None:
        if self._relay is None:
            self._relay = _KeepRelay()
        with self._lock:
            self._next = job
            if self._running:
                # A `wl-copy` for the last copy may land after this one was
                # put on the clipboard and take it over. That is ours to put
                # right, so it must not read as something copied elsewhere.
                job.owned = False
                return
            self._running = True
        threading.Thread(
            target=self._work, args=(self._relay,), name="snipux-wl-copy"
        ).start()

    def _work(self, relay: _KeepRelay) -> None:
        """The worker: one copy at a time, the newest only."""
        while True:
            with self._lock:
                job, self._next = self._next, None
                if job is None:
                    self._running = False
                    return
            try:
                self._keep_one(job, relay)
            except Exception as exc:  # noqa: BLE001 -- the thread's outer boundary
                # Left uncaught it would end the thread still marked running,
                # and no later copy would be kept.
                log.note(
                    f"Note: handing the copy to wl-copy stopped unexpectedly: {exc!r}"
                )

    def _keep_one(self, job: _KeepJob, relay: _KeepRelay) -> None:
        data = job.encode()
        if job.owned:
            relay.asked.emit(job)
            if job.answered.wait(_ASK_TIMEOUT_SECONDS) and not job.still_owned:
                # Copied somewhere else while this was being encoded, and that
                # is what the user means to paste.
                return
        with self._lock:
            if self._next is not None:
                return
        _pipe_to_wl_copy(job.run, data)


_keeper = _Keeper()


def copies_in_flight() -> bool:
    """Whether a copy is still on its way to `wl-copy`."""
    return _keeper.running()


def keep_after_quit(mime_type: str, encode: Callable[[], bytes]) -> None:
    """Hand what was just put on the Qt clipboard to `wl-copy` as well, where
    there is one, so it outlives this process. `encode` gives the bytes.

    On a worker thread. Encoding and the wait for `wl-copy` used to happen on
    the UI thread, ahead of the overlay closing, so every copy froze the
    screen for as long as both took -- 3 seconds of it where `wl-copy` never
    answered. The copy itself never waits on this: the caller has put it on
    the clipboard and seen it accepted.

    Not a daemon thread: quitting waits for it, or the copy would die with
    the process, which is the one thing this is for.
    """
    if shutil.which("wl-copy") is None:
        return
    _keeper.add(
        _KeepJob(
            encode=encode,
            run=partial(
                subprocess.run,
                ["wl-copy", "--type", mime_type],
                check=True,
                timeout=WL_COPY_TIMEOUT_SECONDS,
                env=_off_the_disk(),
            ),
            owned=QGuiApplication.clipboard().ownsClipboard(),
        )
    )


def _off_the_disk() -> dict[str, str]:
    """`wl-copy` keeps what it holds in a file in its temporary folder, which
    may be on disk and outlast a power cut. The session's runtime folder is in
    memory."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if not os.path.isdir(runtime):
        return dict(os.environ)
    return {**os.environ, "TMPDIR": runtime}


def _pipe_to_wl_copy(run: Callable[..., object], data: bytes) -> None:
    """Best effort: the Qt clipboard already holds it, so a failure here is
    noted and never raised."""
    try:
        run(input=data)
    except subprocess.TimeoutExpired:
        log.note(
            f"Note: wl-copy did not finish within {WL_COPY_TIMEOUT_SECONDS:g} "
            "seconds and was stopped. The copy is on the clipboard now, but "
            "may not still be there after Snipux quits."
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        log.note(
            f"Note: wl-copy could not take the copy ({exc}). It is on the "
            "clipboard now, but may not still be there after Snipux quits."
        )
