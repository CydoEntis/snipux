"""Where a buffer's calls run: one after another on a thread of their own
where the buffer allows it, so stopping and starting a recorder never stalls
the screen, and on this thread where it does not."""

from __future__ import annotations

from typing import Callable

from snipux.worker import Worker

Then = Callable[[object, Exception | None], None]


def _ignore(_result: object, _error: Exception | None) -> None:
    pass


class BufferRunner:
    def __init__(self, off_thread: bool, make_worker: Callable[[str], Worker] = Worker):
        self._worker = make_worker("snipux-replay") if off_thread else None

    def run(self, job: Callable[[], object], then: Then = _ignore) -> None:
        """`then` is told what came of it, on this thread."""
        if self._worker is not None:
            self._worker.run(job, then)
            return
        try:
            result = job()
        except Exception as exc:  # noqa: BLE001 - handed to `then`, as the worker does
            then(None, exc)
            return
        then(result, None)

    def wait(self, job: Callable[[], object], seconds: float) -> None:
        """Do `job` after whatever is queued, and return once it is done or
        `seconds` have passed. What it raised is dropped: this is for
        stopping, which goes ahead whatever."""
        if self._worker is not None:
            self._worker.wait_for(job, seconds)
            return
        try:
            job()
        except Exception:  # noqa: BLE001 - see above
            pass

    def stop(self) -> None:
        if self._worker is not None:
            self._worker.stop()
            self._worker = None
