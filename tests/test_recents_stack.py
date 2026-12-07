"""The recents as a stack, and choosing it."""

from __future__ import annotations

import datetime

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import output, setup_desktop
from snipux.history import Action, RecentsOverlay
from snipux.history.line import Line
from snipux.history.metrics import STACK_EDGE, STACK_PAD, STACK_W
from snipux.history.showing import is_left_of
from snipux.history.stack import Stack
from snipux.settings import SettingsWindow

_NOON = datetime.datetime(2026, 1, 2, 12, 0)
_SCREEN = QRect(0, 0, 1280, 800)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def copies(count, width=400, height=300):
    made = []
    for n in range(count):
        image = QImage(width, height, QImage.Format.Format_RGB32)
        image.fill(0xFF000000 + n)
        made.append(output.CopiedItem("image", image, _NOON - datetime.timedelta(minutes=n)))
    return made


@pytest.fixture
def put_up():
    overlays = []

    def make(copied, area=_SCREEN, on_left=False):
        overlay = RecentsOverlay(list(copied), [], "stack")
        overlay.rail.keep_to(area, on_left=on_left)
        overlay.resize(_SCREEN.size())
        overlay.show()
        asked = []
        overlay.acted.connect(lambda action, entry: asked.append((action, entry)))
        overlays.append(overlay)
        return overlay, asked

    yield make
    for overlay in overlays:
        if not overlay.is_gone():
            overlay.close()


class TestWhereItIs:
    def test_it_is_as_tall_as_the_room_there_is_and_on_the_right(self, put_up):
        overlay, _asked = put_up(copies(1), QRect(0, 30, 1280, 770))

        strip = overlay.rail.strip.geometry()
        assert strip.top() == 30 + STACK_EDGE
        assert strip.height() == 770 - 2 * STACK_EDGE
        assert strip.width() == STACK_W
        assert strip.right() == 1279 - STACK_EDGE

    def test_it_is_on_the_left_when_the_tray_is(self, put_up):
        overlay, _asked = put_up(copies(1), on_left=True)

        assert overlay.rail.strip.x() == STACK_EDGE

    @pytest.mark.parametrize(
        "tray, left",
        [
            (QRect(10, 780, 20, 20), True),
            (QRect(1200, 780, 20, 20), False),
            (QRect(2000, 780, 20, 20), False),
            (QRect(), False),
        ],
    )
    def test_the_trays_side_is_the_right_unless_known_to_be_the_left(self, tray, left):
        assert is_left_of(tray, _SCREEN) is left


class TestTheCards:
    def test_the_newest_is_on_top_and_each_is_as_wide_as_the_strip(self, put_up):
        items = copies(4)
        overlay, _asked = put_up(items)

        cards = overlay.rail.cards
        assert [card.entry for card in cards] == items
        assert [card.y() for card in cards] == sorted(card.y() for card in cards)
        assert {card.width() for card in cards} == {STACK_W - 2 * STACK_PAD}

    def test_a_picture_of_any_shape_fits_the_strip(self, put_up):
        overlay, _asked = put_up([*copies(1, 3000, 40), *copies(1, 40, 3000)])

        for card in overlay.rail.cards:
            assert card.face.size.width() <= card.width()
            assert card.height() < 300
        assert not overlay.grab().isNull()

    def test_a_long_one_scrolls_to_its_end_and_no_further(self, put_up):
        overlay, _asked = put_up(copies(30))
        stack = overlay.rail
        assert stack.thumb_rect() is not None

        stack.pull(10**6)
        last = stack.cards[-1]
        assert last.y() + last.height() <= stack.strip.height()

        stack.pull(-(10**6))
        assert stack.cards[0].y() == 0

    def test_a_short_one_has_no_scroll_bar(self, put_up):
        overlay, _asked = put_up(copies(1))

        assert overlay.rail.thumb_rect() is None

    def test_down_goes_down_it_and_brings_the_card_into_view(self, put_up):
        items = copies(12)
        overlay, _asked = put_up(items)
        overlay.activateWindow()
        QApplication.processEvents()

        overlay.rail.step(0)
        for _ in range(9):
            QTest.keyClick(overlay, Qt.Key.Key_Down)

        card = overlay.rail.cards[9]
        assert overlay.rail.current() is items[9]
        assert 0 <= card.y() and card.y() + card.height() <= card.parentWidget().height()

    def test_its_buttons_ask_for_the_same_things(self, put_up):
        items = copies(2)
        overlay, asked = put_up(items)

        overlay.rail.cards[1].copy_button.click()
        overlay.rail.cards[0].delete_button.click()

        assert asked == [(Action.COPY, items[1]), (Action.DELETE, items[0])]

    def test_an_empty_one_paints(self, put_up):
        overlay, _asked = put_up([])

        assert not overlay.grab().isNull()


class TestClicks:
    def test_one_on_a_card_looks_at_it(self, put_up):
        items = copies(2)
        overlay, _asked = put_up(items)

        QTest.mouseClick(overlay.rail.cards[1], Qt.MouseButton.LeftButton)

        assert overlay.is_looking and overlay.viewer.entry is items[1]

    def test_one_beside_the_strip_closes_it(self, put_up):
        overlay, _asked = put_up(copies(1))

        QTest.mouseClick(overlay.rail, Qt.MouseButton.LeftButton, pos=QPoint(100, 400))

        assert not overlay.isVisible()

    def test_one_on_the_strip_between_cards_does_not(self, put_up):
        overlay, _asked = put_up(copies(1))
        strip = overlay.rail.strip

        QTest.mouseClick(
            strip, Qt.MouseButton.LeftButton, pos=QPoint(5, strip.height() - 60)
        )

        assert overlay.isVisible()


class TestChoosingIt:
    def test_the_clothesline_is_what_there_is_until_then(self, tmp_path):
        assert setup_desktop.load_recents_style(tmp_path) == "clothesline"
        overlay = RecentsOverlay([], [])
        assert isinstance(overlay.rail, Line)
        overlay.close()

    def test_settings_saves_it(self, tmp_path):
        window = SettingsWindow(config_dir=tmp_path)

        window.tray_pane.recents.choose("stack")
        assert window.changes.dirty
        window._save()

        assert setup_desktop.load_recents_style(tmp_path) == "stack"

    def test_a_style_that_is_not_one_is_the_clothesline(self, tmp_path):
        setup_desktop.save_recents_style("heap", tmp_path)

        assert setup_desktop.load_recents_style(tmp_path) == "clothesline"

    def test_the_overlay_is_built_as_chosen(self):
        overlay = RecentsOverlay([], [], "stack")

        assert isinstance(overlay.rail, Stack)
        overlay.close()
