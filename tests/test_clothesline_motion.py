"""The clothesline moving: cards dropping onto it and falling off it."""

from __future__ import annotations

import datetime

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import output
from snipux.history import RecentsOverlay
from snipux.history.dropping import Dropping
from snipux.history.falling import Falling


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def words(*texts) -> list[output.CopiedItem]:
    noon = datetime.datetime(2026, 1, 2, 12, 0)
    return [
        output.CopiedItem("text", text, noon - datetime.timedelta(minutes=n))
        for n, text in enumerate(texts)
    ]


@pytest.fixture
def overlay():
    overlay = RecentsOverlay(words("a", "b", "c"), [])
    overlay.resize(1280, 800)
    yield overlay
    if not overlay.is_gone():
        overlay.close()


class TestDroppingOn:
    def test_the_first_lands_before_the_last_and_all_do(self):
        dropping = Dropping()
        dropping.start()
        dropping._animation.setCurrentTime(0)
        assert [dropping.up(n) for n in range(3)] == [1, 1, 1]

        dropping._animation.setCurrentTime(620)
        assert dropping.up(0) == 0 < dropping.up(5)

        dropping._animation.setCurrentTime(dropping._animation.duration())
        assert [dropping.up(n) for n in (0, 5, 100)] == [0, 0, 0]

    def test_a_card_not_let_go_of_yet_is_out_of_sight(self, overlay):
        line = overlay.rail
        overlay.show()
        line.drop_in()
        line._dropping._animation.setCurrentTime(0)
        line._arrange()

        assert all(card.geometry().bottom() <= 0 for card in line.cards)

    def test_they_hang_where_they_did_once_it_is_over(self, overlay):
        line = overlay.rail
        overlay.show()
        hung = [card.pos() for card in line.cards]

        line.drop_in()
        line._dropping._animation.setCurrentTime(line._dropping._animation.duration())

        assert [card.pos() for card in line.cards] == hung


class TestFallingOff:
    def test_what_is_thrown_away_falls(self, overlay):
        overlay.show()
        first, *rest = [card.entry for card in overlay.rail.cards]

        overlay.refresh(rest, [], falls=True)

        assert overlay.rail._falling.count == 1
        assert not overlay.grab().isNull()

    def test_nothing_else_does(self, overlay):
        overlay.show()
        overlay.refresh([card.entry for card in overlay.rail.cards][1:], [])
        overlay.resize(1000, 700)

        assert overlay.rail._falling.count == 0

    def test_it_is_forgotten_once_it_is_off_the_screen(self, qapp):
        falling = Falling(None)
        falling.resize(100, 1)
        card = Falling(None)
        card.resize(40, 40)
        falling.let_go(card)

        QTest.qWait(400)

        assert falling.count == 0 and not falling.isVisible()

    def test_putting_it_away_stops_it(self, overlay):
        overlay.show()
        overlay.refresh(words("another"), [], falls=True)
        overlay.rail.hide()

        assert overlay.rail._falling.count == 0
