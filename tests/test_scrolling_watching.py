"""Grabbing a region over and over, and joining it off the UI thread."""

import threading
import time

import pytest
from PySide6.QtCore import QPointF, QRectF, QSizeF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from scrolling_support import Window, differing_rows, text_page
from snipux.capture import BackendRegistry, CaptureBackend, CaptureError, Frame
from snipux.scrolling import Progress, RegionGrabber, ScrollWatch
from snipux.worker import Worker
from snipux.scrolling.joining import Joiner

REGION = QRectF(0, 0, 300, 240)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def page():
    return text_page(300, 1400)


def until(condition, seconds=10.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        QTest.qWait(5)
    assert condition()


class Screen(CaptureBackend):
    """A screen holding one window that is scrolled a step a grab."""

    def __init__(self, page, tops, **is_):
        self._window = Window(page, round(REGION.height()))
        self._tops = list(tops)
        self._is = {"unnoticed": True, "ui": False, **is_}
        self.threads = set()
        self.grabs = 0
        self.fails = 0

    def name(self):
        return "screen"

    def is_available(self):
        return True

    def is_unnoticed(self):
        return self._is["unnoticed"]

    def needs_ui_thread(self):
        return self._is["ui"]

    def capture(self):
        self.threads.add(threading.current_thread())
        if self.fails:
            self.fails -= 1
            raise RuntimeError("no picture")
        top = self._tops[min(self.grabs, len(self._tops) - 1)]
        self.grabs += 1
        image = self._window.frame(top)
        return Frame(
            image=image, logical_origin=QPointF(0, 0), logical_size=QSizeF(image.size())
        )


def watch_of(*backends):
    return ScrollWatch(RegionGrabber(BackendRegistry(list(backends)), REGION))


def finished(watch):
    pictures = []
    watch.finished.connect(pictures.append)
    watch.finish()
    until(lambda: pictures)
    return pictures[0]


class TestWhichBackendsAreAsked:
    def test_never_one_that_would_be_noticed(self, page):
        portal = Screen(page, [0], unnoticed=False)
        grabber = RegionGrabber(BackendRegistry([portal]), REGION)
        assert not grabber.is_possible
        with pytest.raises(CaptureError):
            grabber.grab()
        assert portal.grabs == 0

    def test_not_even_when_the_others_fail(self, page):
        silent, portal = Screen(page, [0]), Screen(page, [0], unnoticed=False)
        silent.fails = 9
        with pytest.raises(CaptureError, match="no picture"):
            RegionGrabber(BackendRegistry([silent, portal]), REGION).grab()
        assert portal.grabs == 0

    def test_a_failing_one_gives_way_to_the_next_for_good(self, page):
        first, second = Screen(page, [0]), Screen(page, [0])
        first.fails = 1
        grabber = RegionGrabber(BackendRegistry([first, second]), REGION)
        grabber.grab()
        grabber.grab()
        assert (first.grabs, second.grabs) == (0, 2)

    def test_the_next_is_not_run_on_the_wrong_thread(self, page):
        worker, ui = Screen(page, [0]), Screen(page, [0], ui=True)
        worker.fails = 1
        grabber = RegionGrabber(BackendRegistry([worker, ui]), REGION)
        with pytest.raises(CaptureError):
            grabber.grab()
        assert ui.grabs == 0 and grabber.needs_ui_thread
        grabber.grab()
        assert ui.grabs == 1

    def test_a_region_off_every_screen_is_a_failure(self, page):
        grabber = RegionGrabber(
            BackendRegistry([Screen(page, [0])]), QRectF(0, 0, 0, 0)
        )
        with pytest.raises(CaptureError):
            grabber.grab()


class TestWatching:
    def test_the_picture_is_what_was_scrolled(self, page):
        screen = Screen(page, [0, 60, 120, 180, 240, 300])
        watch, seen = watch_of(screen), []
        watch.progressed.connect(lambda progress, screens: seen.append(screens))
        watch.start()
        until(lambda: screen.grabs > 6)
        until(lambda: seen and seen[-1] > 2)
        picture = finished(watch)
        truth = Window(page, 240).truth(0, 300)
        assert differing_rows(picture, truth) == []

    def test_a_slow_join_does_not_hold_up_the_grabbing(self, page, monkeypatch):
        add = Joiner.add
        monkeypatch.setattr(
            Joiner, "add", lambda self, frame: (time.sleep(0.15), add(self, frame))[1]
        )
        screen = Screen(page, [0, 90, 180, 270, 360, 450])
        watch, seen = watch_of(screen), []
        watch.progressed.connect(lambda progress, screens: seen.append(progress))
        watch.start()
        until(lambda: screen.grabs >= 6)
        assert len(seen) < 4
        # Every frame that waited is in it.
        assert finished(watch).height() == 240 + 450

    def test_only_so_many_wait_to_be_joined(self, page, monkeypatch):
        gate = threading.Event()
        monkeypatch.setattr(
            Joiner, "add", lambda self, frame: (gate.wait(10), Progress.MOVED)[1]
        )
        screen = Screen(page, range(0, 900, 30))
        watch = watch_of(screen)
        watch.start()
        until(lambda: screen.grabs == 8)
        QTest.qWait(200)
        assert screen.grabs == 8
        gate.set()
        until(lambda: screen.grabs > 10)
        watch.drop()

    def test_a_backend_that_may_is_kept_off_the_ui_thread(self, page):
        screen = Screen(page, [0])
        watch = watch_of(screen)
        watch.start()
        until(lambda: screen.grabs)
        watch.drop()
        assert threading.main_thread() not in screen.threads

    def test_one_that_may_not_is_kept_on_it(self, page):
        screen = Screen(page, [0, 80, 160], ui=True)
        watch = watch_of(screen)
        watch.start()
        until(lambda: screen.grabs > 3)
        assert screen.threads == {threading.main_thread()}
        assert finished(watch).height() == 240 + 160

    def test_the_same_frame_again_says_what_the_last_one_did(self, page):
        # Stopped where it was lost: without this a page that jumped once and
        # then stood still would never be said to have gone too fast.
        screen = Screen(page, [0, 900])
        watch, seen = watch_of(screen), []
        watch.progressed.connect(lambda progress, screens: seen.append(progress))
        watch.start()
        until(lambda: seen.count(Progress.LOST) >= 3)
        watch.drop()

    def test_a_lost_grab_is_one_lost_frame(self, page):
        screen = Screen(page, [0, 80, 160])
        screen.fails = 2
        watch, failures = watch_of(screen), []
        watch.failed.connect(failures.append)
        watch.start()
        until(lambda: screen.grabs > 4)
        assert failures == []
        assert finished(watch).height() == 240 + 160

    def test_grabs_that_keep_failing_end_it_with_the_picture_kept(self, page):
        screen = Screen(page, [0, 80])
        watch, failures = watch_of(screen), []
        watch.failed.connect(failures.append)
        watch.start()
        until(lambda: screen.grabs > 3)
        screen.fails = 99
        until(lambda: failures)
        assert "no picture" in failures[0]
        assert finished(watch).height() == 240 + 80

    def test_full_ends_the_grabbing(self, page, monkeypatch):
        monkeypatch.setattr(Joiner, "add", lambda self, frame: Progress.FULL)
        screen = Screen(page, [0])
        watch, seen = watch_of(screen), []
        watch.progressed.connect(lambda progress, screens: seen.append(progress))
        watch.start()
        until(lambda: seen)
        QTest.qWait(150)
        assert seen == [Progress.FULL] and screen.grabs == 1
        watch.drop()

    def test_nothing_is_grabbed_before_its_time_or_after_it_is_dropped(self, page):
        screen = Screen(page, [0])
        watch = watch_of(screen)
        watch.start(after_ms=60_000)
        QTest.qWait(50)
        watch.drop()
        QTest.qWait(50)
        assert screen.grabs == 0

    def test_finishing_before_the_first_frame_is_no_picture(self, page):
        watch = watch_of(Screen(page, [0]))
        watch.start(after_ms=60_000)
        assert finished(watch).isNull()

    def test_finishing_now_waits_for_it(self, page):
        screen = Screen(page, [0, 80])
        watch = watch_of(screen)
        watch.start()
        until(lambda: screen.grabs > 3)
        assert watch.finish_now(5.0).height() == 240 + 80

    def test_a_picture_outlives_everyone_who_asked_for_it(self, page):
        screen, pictures = Screen(page, [0]), []
        watch = watch_of(screen)
        watch.start()
        until(lambda: screen.grabs)
        watch.finished.connect(pictures.append)
        watch.finish()
        del watch
        until(lambda: pictures)
        assert pictures[0].height() == 240


class TestTheWorker:
    def test_one_thing_after_another_and_answers_here(self):
        worker, answers = Worker("test"), []
        here = threading.current_thread()
        for number in range(3):
            worker.run(
                lambda number=number: number,
                lambda result, error: answers.append(
                    (result, threading.current_thread() is here)
                ),
            )
        until(lambda: len(answers) == 3)
        worker.stop()
        assert answers == [(0, True), (1, True), (2, True)]

    def test_a_job_that_raises_is_told_apart(self):
        worker, errors = Worker("test"), []
        worker.run(lambda: 1 / 0, lambda result, error: errors.append(error))
        until(lambda: errors)
        worker.stop()
        assert isinstance(errors[0], ZeroDivisionError)

    def test_waiting_gives_up(self):
        worker, gate = Worker("test"), threading.Event()
        worker.run(gate.wait, lambda result, error: None)
        assert worker.wait_for(lambda: 1, 0.05) is None
        gate.set()
        worker.stop()
