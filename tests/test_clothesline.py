"""The clothesline: what hangs on it, and what is asked of it."""

from __future__ import annotations

import datetime
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QEnterEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import output, platform, setup_desktop
from snipux.history import Action, RecentsOverlay
from snipux.history.actions import actions_for
from snipux.history.entries import newest_first

_NOON = datetime.datetime(2026, 1, 2, 12, 0)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def make_image(width=400, height=300) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(0xFF3366CC)
    return image


def copied(kind, value, minutes=0) -> output.CopiedItem:
    return output.CopiedItem(kind, value, _NOON + datetime.timedelta(minutes=minutes))


def saved(path: Path, minutes=0) -> Path:
    make_image().save(str(path), "PNG")
    at = (_NOON + datetime.timedelta(minutes=minutes)).timestamp()
    os.utime(path, (at, at))
    return path


@pytest.fixture
def put_up():
    """A line over a screen of a known size, and what it was asked to do."""
    lines = []

    def make(copies=(), saves=()):
        overlay = RecentsOverlay(list(copies), list(saves))
        overlay.resize(1280, 800)
        overlay.show()
        asked = []
        overlay.acted.connect(lambda action, entry: asked.append((action, entry)))
        lines.append(overlay)
        return overlay, asked

    yield make
    for overlay in lines:
        if not overlay.is_gone():
            overlay.close()


class TestWhatIsOnIt:
    def test_copies_and_saves_hang_together_newest_first(self, tmp_path):
        old, new = copied("text", "old", 0), copied("text", "new", 2)
        path = saved(tmp_path / "between.png", 1)

        assert newest_first([new, old], [path]) == [new, path, old]

    def test_a_saved_file_that_was_copied_hangs_once(self, tmp_path):
        path = saved(tmp_path / "clip.webm")

        assert newest_first([copied("file", path)], [path]) == [path]

    def test_what_can_be_done_depends_on_what_it_is(self, tmp_path):
        path = saved(tmp_path / "snip.png")

        def names(entry):
            return [action.name for action in actions_for(entry, can_float=True)]

        assert names(copied("text", "words")) == ["COPY", "PIN", "DELETE"]
        assert names(copied("image", make_image())) == [
            "COPY", "SAVE", "EDIT", "PIN", "FLOAT", "DELETE"
        ]
        assert names(path) == ["COPY", "SAVE", "EDIT", "PIN", "FLOAT", "FOLDER", "DELETE"]
        assert names(tmp_path / "clip.webm") == [
            "COPY", "SAVE", "EDIT", "PIN", "FOLDER", "DELETE"
        ]

    def test_floating_is_not_offered_where_the_platform_cannot(self):
        actions = actions_for(copied("image", make_image()), can_float=False)

        assert Action.FLOAT not in actions and Action.PIN in actions

    def test_every_kind_paints(self, put_up, tmp_path):
        overlay, _ = put_up(
            [copied("image", make_image(2000, 900)), copied("image", make_image(20, 10)),
             copied("text", "unbroken" * 60), copied("file", Path("gone " * 30 + ".webm"))],
            [saved(tmp_path / "snip.png")],
        )

        assert len(overlay.rail.cards) == 5
        overlay.grab()
        for card in overlay.rail.cards:
            overlay.look_at(card.entry)
            overlay.grab()

    def test_an_empty_line_paints(self, put_up):
        overlay, _ = put_up()

        assert overlay.rail.cards == []
        overlay.grab()


class TestTheLine:
    def test_a_click_selects_one_and_a_double_click_looks_at_it(self, put_up):
        first, second = copied("text", "first", 1), copied("text", "second")
        overlay, _ = put_up([first, second])
        card = overlay.rail.cards[1]
        at = card.card_rect().center().toPoint()

        QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=at)
        assert overlay.rail.selected is second and not overlay.is_looking

        QTest.mouseDClick(card, Qt.MouseButton.LeftButton, pos=at)
        assert overlay.is_looking and overlay.viewer.entry is second

    def test_a_cards_buttons_ask_for_it(self, put_up):
        item = copied("text", "it")
        overlay, asked = put_up([item])
        (card,) = overlay.rail.cards

        card.buttons[Action.COPY].click()
        card.buttons[Action.PIN].click()
        card.buttons[Action.DELETE].click()

        assert asked == [(Action.COPY, item), (Action.PIN, item), (Action.DELETE, item)]
        assert not overlay.is_looking

    def test_the_buttons_show_on_the_selected_card_and_the_one_pointed_at(self, put_up):
        overlay, _ = put_up([copied("text", "a", 1), copied("text", "b")])
        first, second = overlay.rail.cards

        def shown():
            return [card.has_actions_showing for card in (first, second)]

        assert shown() == [True, False]

        QApplication.sendEvent(second, QEnterEvent(QPointF(), QPointF(), QPointF()))
        assert shown() == [True, True]

        QApplication.sendEvent(second, QEvent(QEvent.Type.Leave))
        assert shown() == [True, False]

    def test_a_long_line_stops_at_its_last_card(self, put_up):
        overlay, _ = put_up([copied("image", make_image(), n) for n in range(10)])
        line = overlay.rail
        assert line.cards[-1].x() > line.width()
        assert not line.left_arrow.isVisible() and line.right_arrow.isVisible()

        line.scroll_to(100, glide=False)
        last = line.cards[-1]
        assert last.x() < line.width() and last.x() + last.width() / 2 > 0
        assert line.left_arrow.isVisible() and not line.right_arrow.isVisible()
        assert line.count_text().endswith("of 10")

        line.scroll_to(-5, glide=False)
        assert line.first == 0

    def test_selecting_a_card_off_screen_brings_it_into_view(self, put_up):
        overlay, _ = put_up([copied("image", make_image(), n) for n in range(10)])
        line = overlay.rail

        overlay.select(line.cards[-1].entry)
        line.scroll_to(line.first, glide=False)

        last = line.cards[-1]
        assert 0 <= last.card_rect().left() + last.x()
        assert last.x() + last.card_rect().right() <= line.width()

    def test_the_newest_is_selected_to_begin_with(self, put_up):
        items = [copied("text", str(n), -n) for n in range(3)]
        overlay, _ = put_up(items)

        assert overlay.rail.selected is items[0]

    def test_the_arrow_keys_browse(self, put_up):
        items = [copied("text", str(n), -n) for n in range(3)]
        overlay, _ = put_up(items)

        QTest.keyClick(overlay, Qt.Key.Key_Right)
        QTest.keyClick(overlay, Qt.Key.Key_Right)
        QTest.keyClick(overlay, Qt.Key.Key_Right)
        assert overlay.rail.selected is items[2]
        QTest.keyClick(overlay, Qt.Key.Key_Left)

        assert overlay.rail.selected is items[1]

    @pytest.mark.parametrize("key, modifier, action", [
        (Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, Action.COPY),
        (Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier, Action.COPY),
        (Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier, Action.SAVE),
        (Qt.Key.Key_E, Qt.KeyboardModifier.NoModifier, Action.EDIT),
        (Qt.Key.Key_P, Qt.KeyboardModifier.NoModifier, Action.PIN),
        (Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier, Action.DELETE),
    ])
    def test_the_keys_act_on_the_selected_one(self, put_up, key, modifier, action):
        item = copied("image", make_image())
        overlay, asked = put_up([item])

        QTest.keyClick(overlay, key, modifier)

        assert asked == [(action, item)]

    def test_a_key_for_what_cannot_be_done_does_nothing(self, put_up):
        overlay, asked = put_up([copied("text", "words")])

        QTest.keyClick(overlay, Qt.Key.Key_E)

        assert asked == []

    def test_space_looks_at_the_selected_one_and_back(self, put_up):
        item = copied("text", "it")
        overlay, _ = put_up([item])

        QTest.keyClick(overlay, Qt.Key.Key_Space)
        assert overlay.is_looking
        QTest.keyClick(overlay, Qt.Key.Key_Space)

        assert not overlay.is_looking

    def test_ctrl_z_asks_to_undo(self, put_up):
        overlay, _ = put_up([copied("text", "it")])
        asked = []
        overlay.undo_asked.connect(lambda: asked.append(True))

        QTest.keyClick(overlay, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)

        assert asked == [True]

    def test_the_toast_offers_undo(self, put_up):
        overlay, _ = put_up([copied("text", "it")])
        asked = []
        overlay.undo_asked.connect(lambda: asked.append(True))

        overlay.say("Deleted", undo=True)
        assert overlay.toast.text == "Deleted"
        overlay.toast.undo_button.click()

        assert asked == [True] and overlay.toast.text == ""

    def test_a_card_is_named(self, put_up):
        overlay, _ = put_up([copied("text", "some words")])

        assert "some words" in overlay.rail.cards[0].accessibleName()


class TestLookingAtOne:
    def test_its_buttons_ask_for_it(self, put_up, monkeypatch):
        monkeypatch.setattr(platform.current, "can_pin", lambda: True)
        item = copied("image", make_image())
        overlay, asked = put_up([item])
        overlay.look_at(item)

        for action in (
            Action.COPY, Action.EDIT, Action.PIN, Action.FLOAT, Action.SAVE, Action.DELETE
        ):
            overlay.viewer.buttons[action].click()
            assert asked[-1] == (action, item)

    def test_the_arrows_go_along_the_line_and_stop_at_its_ends(self, put_up):
        items = [copied("text", str(n), -n) for n in range(3)]
        overlay, _ = put_up(items)
        overlay.look_at(items[0])
        assert not overlay.viewer.before_button.isEnabled()

        QTest.keyClick(overlay, Qt.Key.Key_Left)
        assert overlay.viewer.entry is items[0]
        overlay.viewer.after_button.click()
        QTest.keyClick(overlay, Qt.Key.Key_Right)
        QTest.keyClick(overlay, Qt.Key.Key_Right)

        assert overlay.viewer.entry is items[2]
        assert not overlay.viewer.after_button.isEnabled()

    def test_the_next_along_is_shown_when_one_is_deleted(self, put_up):
        items = [copied("text", str(n), -n) for n in range(3)]
        overlay, _ = put_up(items)
        overlay.look_at(items[1])

        overlay.refresh([items[0], items[2]], [])
        assert overlay.viewer.entry is items[2]
        overlay.refresh([items[0]], [])
        assert overlay.viewer.entry is items[0]
        overlay.refresh([], [])
        assert not overlay.is_looking

    def test_a_small_picture_is_not_blown_up(self, put_up):
        item = copied("image", make_image(40, 30))
        overlay, _ = put_up([item])
        overlay.look_at(item)
        QApplication.processEvents()

        shown = overlay.viewer.body.picture_rect()
        ratio = overlay.devicePixelRatioF()
        assert (shown.width() * ratio, shown.height() * ratio) == pytest.approx((40, 30))

    def test_a_click_on_a_recording_opens_it(self, put_up, tmp_path):
        clip = saved(tmp_path / "clip.webm")
        overlay, asked = put_up([], [clip])
        overlay.look_at(clip)
        QApplication.processEvents()
        body = overlay.viewer.body

        QTest.mouseClick(
            body, Qt.MouseButton.LeftButton, pos=body.picture_rect().center().toPoint()
        )

        assert asked == [(Action.EDIT, clip)]


class TestLeaving:
    def test_escape_goes_back_to_the_line_and_then_closes(self, put_up):
        item = copied("text", "it")
        overlay, _ = put_up([item])
        overlay.look_at(item)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)
        assert overlay.isVisible() and not overlay.is_looking
        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert not overlay.isVisible()

    def test_a_click_beside_the_line_closes_it(self, put_up):
        overlay, _ = put_up([copied("text", "it")])

        QTest.mouseClick(
            overlay.rail, Qt.MouseButton.LeftButton, pos=QPoint(20, overlay.height() - 20)
        )

        assert not overlay.isVisible()

    def test_a_click_on_the_picture_stays(self, put_up):
        item = copied("image", make_image())
        overlay, _ = put_up([item])
        overlay.look_at(item)
        QApplication.processEvents()
        body = overlay.viewer.body

        QTest.mouseClick(body, Qt.MouseButton.LeftButton, pos=body.rect().center())
        assert overlay.is_looking
        QTest.mouseClick(body, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))

        assert not overlay.is_looking


@pytest.mark.parametrize("place", ["top_left", "top_right", "bottom_left", "bottom_right"])
def test_the_message_stands_where_settings_say(place, put_up):
    setup_desktop.save_toast_place(place)
    overlay, _ = put_up([copied("text", "it")])

    overlay.say("Copied")

    at, room = overlay.toast.geometry(), overlay.rect()
    assert (at.center().x() < room.center().x()) == place.endswith("left")
    assert (at.center().y() < room.center().y()) == place.startswith("top")
    assert not at.intersects(overlay.topbar.geometry())
