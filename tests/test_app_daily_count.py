import datetime
import time

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from snipux import setup_desktop
from snipux.app.daily_count import DailyCount


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def _today() -> str:
    return datetime.date.today().isoformat()


class _Server:
    """Stands in for snipux.com: what it was asked, and what it answers."""

    def __init__(self, status: int = 204):
        self.status = status
        self.asked: list[str] = []

    def __call__(self, url: str) -> int:
        self.asked.append(url)
        if self.status == 0:
            raise OSError("offline")
        return self.status


def _settle(count: DailyCount) -> None:
    """The ping runs on a real thread: pump until it has answered."""
    deadline = time.monotonic() + 10
    while count._ping is not None and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.005)


def test_the_first_check_of_the_day_counts_and_stamps_it():
    server = _Server()
    count = DailyCount(server)

    assert count.check() is True
    _settle(count)

    assert len(server.asked) == 1
    assert server.asked[0].startswith("https://snipux.com/api/ping?")
    assert setup_desktop.load_usage_counted_on() == _today()


def test_a_day_already_counted_sends_nothing():
    setup_desktop.save_usage_counted_on(_today())
    server = _Server()

    assert DailyCount(server).check() is False
    assert server.asked == []


def test_switched_off_it_sends_nothing():
    setup_desktop.save_count_usage(False)
    server = _Server()

    assert DailyCount(server).check() is False
    assert server.asked == []


@pytest.mark.parametrize("status", [0, 500])
def test_no_answer_leaves_the_day_to_try_again(status):
    server = _Server(status)
    count = DailyCount(server)

    count.check()
    _settle(count)

    assert setup_desktop.load_usage_counted_on() == ""
    assert count.check() is True
    _settle(count)
    assert len(server.asked) == 2


def test_one_count_at_a_time():
    count = DailyCount(_Server())

    assert count.check() is True
    assert count.check() is False
    _settle(count)


def test_starting_checks_now_and_again_every_hour():
    count = DailyCount(_Server())

    count.start()
    _settle(count)

    assert setup_desktop.load_usage_counted_on() == _today()
    assert count._timer.isActive()
    assert count._timer.interval() == 60 * 60 * 1000
    count._timer.stop()


def test_on_until_switched_off(tmp_path):
    assert setup_desktop.load_count_usage(tmp_path) is True

    setup_desktop.save_count_usage(False, tmp_path)

    assert setup_desktop.load_count_usage(tmp_path) is False
