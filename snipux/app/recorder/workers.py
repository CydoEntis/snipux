"""Running a recorder's blocking start and stop with the interface alive."""

from __future__ import annotations

import threading

from PySide6.QtCore import QEventLoop, QObject, Signal


class RecorderStarter(QObject):
    """Runs a recorder's blocking `start()` off the UI thread.

    `org.gnome.Shell.Screencast.ScreencastArea` takes ~500ms to answer --
    measured, and reproduced with `gdbus`, so it is Shell building its
    capture pipeline rather than anything snipux does. Called from the UI
    thread that whole time, the window stops painting and every control
    stops responding: reported as the app feeling stuck between pressing
    Record and recording.

    This does not make the recording start any sooner. Nothing can: the
    first frame lands when Shell says it does. It only stops the interface
    dying while that happens.

    The connection the backend opens therefore belongs to the worker thread
    and is used from the UI thread afterwards, by `stop()`. That is safe
    because it is a plain socket used strictly one thread at a time -- the
    signal below is what orders the two -- and not because jeepney promises
    anything about concurrent use, which it does not.
    """

    done = Signal()

    def __init__(self, registry, rect, path, audio_source="off", options=None):
        super().__init__()
        self._registry = registry
        self._rect = rect
        self._path = path
        self._audio_source = audio_source
        self._options = options
        self.result: tuple | None = None
        self.error: Exception | None = None
        self._finished = threading.Event()

    def run(self) -> None:
        """Worker thread. Never touches a widget."""
        try:
            self.result = self._registry.start(
                self._rect, self._path, self._audio_source, self._options
            )
        except Exception as exc:  # noqa: BLE001 - handed back, not swallowed
            self.error = exc
        # Queued, because this object lives on the UI thread: the receiver
        # runs there, which is what makes the result safe to read.
        _report_done(self)

    def wait_until_finished(self) -> None:
        """Block until `start()` has returned, for the reason
        `RecorderStopper` gives. A recorder still starting when the app
        leaves would otherwise be a child process nobody ever stops."""
        self._finished.wait()


class RecorderStopper(QObject):
    """Runs a recorder's blocking `stop()` off the UI thread -- the twin of
    `RecorderStarter`, for a backend that says `stops_off_thread`.

    GNOME's stop joins a paused recording's pieces and muxes its sound with
    ffmpeg, synchronously, and gpu-screen-recorder's waits for the recorder
    to close its file. On the UI thread the bar sat on "Saving…" with the
    whole app unresponsive for as long as that took.

    Only the backend's `stop()` runs here. Landing the file -- the move,
    the player, every message -- stays on the UI thread, after this
    reports back.
    """

    done = Signal()

    def __init__(self, backend):
        super().__init__()
        self._backend = backend
        self.error: Exception | None = None
        self._finished = threading.Event()

    def run(self) -> None:
        """Worker thread. Never touches a widget."""
        try:
            self._backend.stop()
        except Exception as exc:  # noqa: BLE001 - handed back, not swallowed
            self.error = exc
        _report_done(self)

    def wait_until_finished(self) -> None:
        """Block until `stop()` has returned, however the wait for it ended.

        `QApplication.quit()` ends every running event loop, the nested one
        waiting on `done` included, so that loop returning does not mean
        the file is finished. Nothing may move or report on it until this
        says so.
        """
        self._finished.wait()


def _report_done(worker: RecorderStarter | RecorderStopper) -> None:
    """Worker thread. `done` goes before `_finished` is set: a waiter whose
    loop quit early lets the worker go as soon as `_finished` is set, and an
    emit still running then is on a deleted object -- a crash under PySide6."""
    try:
        worker.done.emit()
    finally:
        worker._finished.set()


def wait_for(worker: RecorderStarter | RecorderStopper) -> None:
    """Run `worker` on a thread of its own and this thread's events until it is
    done, then raise here whatever it raised there, exactly as the inline
    call would have.

    A nested event loop rather than a flow built around callbacks: every
    caller still gets a recording that is running, or over, by the time this
    returns. The price is re-entrancy, which `RecordingState` guards.
    """
    loop = QEventLoop()
    worker.done.connect(loop.quit)
    # A thread of its own rather than Qt's pool: the pool is a Qt global
    # that PySide6 tears down after Python has gone, and a Python callable
    # it still held then crashed snipux on the way out.
    thread = threading.Thread(target=worker.run, name="snipux-recorder", daemon=True)
    thread.start()
    loop.exec()
    # Quitting ends the nested loop early, so this is what keeps a file from
    # being moved before it is finished.
    worker.wait_until_finished()
    # And this keeps the thread from being the last to let go of `worker`,
    # which would destroy it there while `loop` is still disconnecting from it.
    thread.join()
    if worker.error is not None:
        raise worker.error
