"""One background thread that does one thing after another."""

from __future__ import annotations

import threading
from queue import SimpleQueue
from typing import Callable

from PyQt6.QtCore import QCoreApplication, QObject, Qt, pyqtSignal

from snipux import log


class Worker(QObject):
    """`run` queues a job; what it returns, or the exception it raised, comes
    back on this object's own thread.

    The application owns it until `stop`, whoever else has let go of it: what
    is still on its way back is delivered through it.
    """

    _done = pyqtSignal(object, object, object)  # then, result, error
    _ended = pyqtSignal()

    def __init__(self, name: str):
        super().__init__(QCoreApplication.instance())
        self._jobs: SimpleQueue = SimpleQueue()
        queued = Qt.ConnectionType.QueuedConnection
        self._done.connect(self._deliver, queued)
        self._ended.connect(self.deleteLater, queued)
        # A daemon: a grab that never returns must not keep a quit waiting.
        threading.Thread(target=self._work, name=name, daemon=True).start()

    def run(
        self,
        job: Callable[[], object],
        then: Callable[[object, Exception | None], None],
    ) -> None:
        self._jobs.put((job, then))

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
        while (queued := self._jobs.get()) is not None:
            job, then = queued
            try:
                result, error = job(), None
            except Exception as exc:  # noqa: BLE001 -- the thread's outer boundary
                result, error = None, exc
            self._tell(self._done, then, result, error)
        self._tell(self._ended)

    def _tell(self, signal, *arguments) -> None:
        try:
            signal.emit(*arguments)
        except RuntimeError:
            # Nobody is left to tell: the application is going.
            log.note("Note: a scrolling screenshot's thread outlived it")

    def _deliver(self, then, result, error) -> None:
        then(result, error)
