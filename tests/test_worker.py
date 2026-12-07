"""Background threads: what they held is let go of on the UI thread."""

import gc
import threading
import time

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux.worker import Worker, start_thread


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def until(condition, seconds=10.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        QTest.qWait(5)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert condition()


def thread_named(name: str) -> bool:
    return any(thread.name == name for thread in threading.enumerate())


class Reporter(QObject):
    said = Signal(int)


class Freed:
    """Notes which thread let go of it last."""

    def __init__(self, on: list):
        self._on = on

    def then(self, result, error) -> None:
        pass

    def __del__(self):
        self._on.append(threading.current_thread())


class TestStartThread:
    def test_its_reporter_is_destroyed_on_the_ui_thread_when_it_is_done(self):
        destroyed_on, heard = [], []
        reporter = Reporter()
        reporter.said.connect(heard.append)
        reporter.destroyed.connect(lambda: destroyed_on.append(threading.current_thread()))
        start_thread(reporter, lambda told=reporter: told.said.emit(7), "test-start-thread")
        # Nothing here holds it any more: the thread's is the last reference.
        del reporter

        until(lambda: destroyed_on and not thread_named("test-start-thread"))

        assert heard == [7]
        assert destroyed_on == [threading.main_thread()]

    def test_the_application_holds_it_while_it_runs(self):
        release = threading.Event()
        reporter = Reporter()
        thread = start_thread(reporter, lambda: release.wait(10), "test-held")

        assert reporter.parent() is QCoreApplication.instance()
        release.set()
        thread.join(10)


class TestWorker:
    def test_what_a_job_was_given_is_let_go_of_on_the_ui_thread(self):
        freed_on, done = [], []
        worker = Worker("test-worker")
        freed = Freed(freed_on)
        worker.run(
            lambda: None,
            lambda result, error, held=freed: (held.then(result, error), done.append(1)),
        )
        until(lambda: done)
        # Delivered, and only now let go of here; the worker is still waiting
        # for its next job and must hold nothing of this one.
        del freed
        gc.collect()
        worker.stop()

        until(lambda: freed_on and not thread_named("test-worker"))

        assert freed_on == [threading.main_thread()]

    def test_a_failed_job_hands_back_its_error(self):
        answers = []
        worker = Worker("test-worker-error")

        def fail():
            raise ValueError("no")

        worker.run(fail, lambda result, error: answers.append((result, error)))
        worker.stop()

        until(lambda: answers)
        [(result, error)] = answers
        assert result is None and isinstance(error, ValueError)
