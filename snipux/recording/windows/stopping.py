"""Waiting for a recorder that was told to stop to have finished its file."""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtMultimedia import QMediaRecorder

_POLL_SECONDS = 0.005


def reached_stopped(app, recorder, timeout_seconds: float) -> bool:
    """Block until `recorder.recorderState()` reaches `StoppedState`, for at
    most `timeout_seconds`. Returns whether it did.

    `QMediaRecorder.stop()` is not documented as synchronous, and a
    playable file needs the container's moov atom written before
    `stop()` returns -- so this checks state rather than
    assuming. Polling needs an actual `time.sleep()` between checks,
    not just repeated `processEvents()` calls with no pause between
    them -- confirmed by hand that spinning `processEvents()` back to
    back with no sleep never once observes the state change, even
    after 50 calls, because the real transition happens on a worker
    thread that needs actual elapsed wall time to post its result
    back, not just event-loop turns to *deliver* one if it were
    already queued. `recorderStateChanged` was not waited on instead:
    connecting anything to it raised in the Qt bindings this was written
    against (see `pipeline.wire_errors()`).
    """
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        app.processEvents()
        if recorder.recorderState() == QMediaRecorder.RecorderState.StoppedState:
            return True
        time.sleep(_POLL_SECONDS)
    return False


def became_whole(app, is_whole: Callable[[], bool], timeout_seconds: float) -> bool:
    """Block until the file a stopped recorder wrote is whole, for at most
    `timeout_seconds`. Returns whether it is.

    This used to hold for a fixed second after `StoppedState`, on the
    strength of one file that came back "moov atom not found" when
    opened straight away. Measured since, on Windows 11 with Qt
    6.11 over 13 recordings (1.5-3s, 1280x720 and 2560x1440, both
    paths): `StoppedState` arrived 20-41ms after `stop()`, and every
    file already had its moov atom, opened in `QMediaPlayer` at once,
    and was byte-for-byte the same a second later. So the second is
    gone, and what it was guarding is checked directly instead: the
    file is read for its moov atom (`is_whole`), and only one
    that lacks it is waited on, for at most
    `timeout_seconds`.
    """
    deadline = time.monotonic() + timeout_seconds
    while not is_whole():
        if time.monotonic() >= deadline:
            return False
        app.processEvents()
        time.sleep(_POLL_SECONDS)
    return True
