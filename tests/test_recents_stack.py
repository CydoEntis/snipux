"""The recents as a stack, and choosing it."""

from __future__ import annotations

import datetime

import pytest
from PySide6.QtCore import QMargins, QPoint, QRect, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from snipux import output, platform, setup_desktop
from snipux.history import Action, RecentsOverlay, showing
from snipux.history.line import Line
from snipux.history.metrics import STACK_EDGE, STACK_PAD, STACK_W
from snipux.history.showing import is_left_of
from snipux.history.stack import Stack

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
            assert card.thumb_rect().width() <= card.width()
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

        overlay.rail.cards[1].buttons[Action.COPY].click()
        overlay.rail.cards[0].buttons[Action.DELETE].click()

        assert asked == [(Action.COPY, items[1]), (Action.DELETE, items[0])]

    def test_an_empty_one_paints(self, put_up):
        overlay, _asked = put_up([])

        assert not overlay.grab().isNull()


class TestClicks:
    def test_one_on_a_card_selects_it_and_two_look_at_it(self, put_up):
        items = copies(2)
        overlay, _asked = put_up(items)
        card = overlay.rail.cards[1]
        at = card.card_rect().center().toPoint()

        QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=at)
        assert overlay.rail.selected is items[1] and not overlay.is_looking
        QTest.mouseDClick(card, Qt.MouseButton.LeftButton, pos=at)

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

    def test_a_style_that_is_not_one_is_the_clothesline(self, tmp_path):
        setup_desktop.save_recents_style("heap", tmp_path)

        assert setup_desktop.load_recents_style(tmp_path) == "clothesline"

    def test_the_overlay_is_built_as_chosen(self):
        overlay = RecentsOverlay([], [], "stack")

        assert isinstance(overlay.rail, Stack)
        overlay.close()


class TestOverTheDesktop:
    """Reported on Hyprland: the whole screen dimmed and blurred beside the
    strip, and its title and search under the desktop's bar."""

    @pytest.fixture
    def shown(self, monkeypatch):
        """Put up as on Wayland, which is where the compositor is asked about
        blur, with a 30px bar along the top of the screen."""
        monkeypatch.setattr(showing, "detect_session_type", lambda: "wayland")
        monkeypatch.setattr(
            platform.current, "reserved_margins", lambda screen: QMargins(0, 30, 0, 0)
        )
        for name in ("place_capture_overlay", "keep_others_maximised", "take_keyboard_focus"):
            monkeypatch.setattr(platform.current, name, lambda *args: False, raising=False)
        blurred = []
        monkeypatch.setattr(
            platform.current, "set_blur_behind",
            lambda widget, on: blurred.append(on), raising=False,
        )
        overlays = []

        def make(style):
            overlay = RecentsOverlay(copies(2), [], style)
            overlay.show_over_active_screen()
            overlays.append(overlay)
            return overlay, blurred

        yield make
        for overlay in overlays:
            if not overlay.is_gone():
                overlay.close()

    def test_the_strip_starts_below_the_desktops_bar(self, shown):
        overlay, _blurred = shown("stack")

        strip = overlay.rail.strip
        assert strip.mapTo(overlay, QPoint(0, 0)).y() == 30 + STACK_EDGE
        assert strip.height() == overlay.height() - 30 - 2 * STACK_EDGE

    @pytest.mark.parametrize("style", ["clothesline", "grid"])
    def test_the_top_bar_is_below_it_too(self, shown, style):
        overlay, _blurred = shown(style)

        assert overlay.topbar.y() >= 30
        assert overlay.rail.y() == 30
        assert overlay.chrome.hint.geometry().bottom() < overlay.height()

    def test_the_desktop_beside_the_stack_is_left_alone(self, shown):
        overlay, blurred = shown("stack")

        picture = QImage(overlay.size(), QImage.Format.Format_ARGB32_Premultiplied)
        picture.fill(0)
        overlay.render(picture, QPoint(), QRect(), QWidget.RenderFlag(0))

        assert picture.pixelColor(40, 200).alpha() <= 1
        assert blurred == [False]

    @pytest.mark.parametrize("style", ["clothesline", "grid"])
    def test_the_others_keep_their_backdrop(self, shown, style):
        overlay, blurred = shown(style)

        picture = QImage(overlay.size(), QImage.Format.Format_ARGB32_Premultiplied)
        picture.fill(0)
        overlay.render(picture, QPoint(), QRect(), QWidget.RenderFlag(0))

        assert picture.pixelColor(2, 200).alpha() > 100
        assert blurred == [True]

    def test_switching_views_switches_the_blur(self, shown):
        overlay, blurred = shown("stack")

        overlay.show_view("grid")
        overlay.show_view("stack")

        assert blurred == [False, True, False]

    def test_a_click_beside_the_strip_closes_it(self, shown):
        overlay, _blurred = shown("stack")

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(40, 200))

        assert not overlay.isVisible()
