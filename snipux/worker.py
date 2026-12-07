"""Background threads, and getting what they did back to the UI thread.

Under PySide6 the last reference to a QObject decides which thread destroys
it. One let go of by a worker thread is torn down there, while the UI thread
may be disconnecting a receiver from it at that very moment -- and PySide
looks up the dying object's Python overrides from the UI thread, a crash.
So nothing a worker thread holds may be the last thing holding a QObject:
`start_thread` gives the one it reports through to the application until it
is done, and `Worker` hands back everything a job was given.
"""

from __future__ import annotations

import threading
from queue import SimpleQueue
from typing import Callable

from PySide6.QtCore import QCoreApplication, QMetaObject, QObject, Qt, Signal

from snipux import log


def start_thread(
    reporter: QObject, target: Callable[[], object], name: str, *, daemon: bool = True
) -> threading.Thread:
    """Run `target` on a thread of its own, telling the UI thread what came
    of it through `reporter`'s signals.

    The application owns `reporter` from here until `target` has returned,
    and it is then deleted on the UI thread: whoever started it may let go of
    it at any time, and its signals are still delivered.
    """
    reporter.setParent(QCoreApplication.instance())

    def run() -> None:
        try:
            target()
        finally:
            try:
                # Queued behind what it said: `reporter` may be a receiver
                # too, and deleting it drops what is still on its way to it.
                # A plain deleteLater can be carried out ahead of that.
                QMetaObject.invokeMethod(
                    reporter, "deleteLater", Qt.ConnectionType.QueuedConnection
                )
            except RuntimeError:
                # The application is gone, and took it along.
                pass

    thread = threading.Thread(target=run, name=name, daemon=daemon)
    thread.start()
    return thread


class Worker(QObject):
    """`run` queues a job; what it returns, or the exception it raised, comes
    back on this object's own thread.

    The application owns it until `stop`, whoever else has let go of it: what
    is still on its way back is delivered through it.
    """

    # A list of the job, then, result and error, emptied where it lands: the
    # last of each is let go of on this object's thread, never the worker's.
    _done = Signal(object)

    def __init__(self, name: str):
        super().__init__()
        self._jobs: SimpleQueue = SimpleQueue()
        self._done.connect(self._deliver, Qt.ConnectionType.QueuedConnection)
        # A daemon: a grab that never returns must not keep a quit waiting.
        start_thread(self, self._work, name)

    def run(
        self,
        job: Callable[[], object],
        then: Callable[[object, Exception | None], None],
    ) -> None:
        self._jobs.put([job, then])

    def wait_for(self, job: Callable[[], object], seconds: float) -> object | None:
        """Do `job` after whatever is queued, and block until it is done.
        None where it failed or took longer."""
        finished, results = threading.Event(), []

        def noted() -> None:
            try:
                results.append(job())
            finally:
                finished.set()

        self.run(noted, lambda result, error: None)
        finished.wait(seconds)
        return results[0] if results else None

    def stop(self) -> None:
        """Once what is queued has been done."""
        self._jobs.put(None)

    def _work(self) -> None:
        while (parcel := self._jobs.get()) is not None:
            self._do(parcel)

    def _do(self, parcel: list) -> None:
        try:
            result, error = parcel[0](), None
        except Exception as exc:  # noqa: BLE001 -- the thread's outer boundary
            result, error = None, exc
        parcel += [result, error]
        del result, error
        try:
            self._done.emit(parcel)
        except RuntimeError:
            # Nobody is left to tell: the application is going.
            log.note("Note: a background thread outlived snipux")

    def _deliver(self, parcel: list) -> None:
        _job, then, result, error = parcel
        parcel.clear()
        then(result, error)
