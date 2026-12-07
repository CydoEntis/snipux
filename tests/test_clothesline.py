"""The clothesline: what hangs on it, and what is asked of it."""

from __future__ import annotations

import datetime
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QEnterEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import output, platform
from snipux.history import Action, RecentsOverlay
from snipux.history.actions import actions_for
from snipux.history.entries import newest_first
from snipux.history.metrics import EDGE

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
            return [action.name for action in actions_for(entry, can_pin=True)]

        assert names(copied("text", "words")) == ["COPY", "DELETE"]
        assert names(copied("image", make_image())) == ["COPY", "EDIT", "PIN", "SAVE", "DELETE"]
        assert names(path) == ["COPY", "EDIT", "PIN", "FOLDER", "DELETE"]
        assert names(tmp_path / "clip.webm") == ["COPY", "EDIT", "FOLDER", "DELETE"]

    def test_pin_is_not_offered_where_there_is_none(self):
        actions = actions_for(copied("image", make_image()), can_pin=False)

        assert Action.PIN not in actions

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
    def test_a_click_looks_at_one(self, put_up):
        first, second = copied("text", "first", 1), copied("text", "second")
        overlay, _ = put_up([first, second])

        QTest.mouseClick(overlay.rail.cards[1], Qt.MouseButton.LeftButton, pos=QPoint(60, 60))

        assert overlay.is_looking and overlay.viewer.entry is second

    def test_a_card_has_copy_view_and_delete_on_it(self, put_up):
        item = copied("text", "it")
        overlay, asked = put_up([item])
        (card,) = overlay.rail.cards

        card.copy_button.click()
        card.delete_button.click()

        assert asked == [(Action.COPY, item), (Action.DELETE, item)]
        assert not overlay.is_looking

        card.view_button.click()

        assert overlay.is_looking and overlay.viewer.entry is item

    def test_the_buttons_show_on_the_card_that_is_pointed_at(self, put_up):
        overlay, _ = put_up([copied("text", "a", 1), copied("text", "b")])
        overlay.rail.step(0)
        first, second = overlay.rail.cards

        def shown():
            return [
                [b.isVisible() for b in (c.copy_button, c.view_button, c.delete_button)]
                for c in (first, second)
            ]

        assert shown() == [[False] * 3, [False] * 3]

        QApplication.sendEvent(second, QEnterEvent(QPointF(), QPointF(), QPointF()))
        assert shown() == [[False] * 3, [True] * 3]

        QApplication.sendEvent(second, QEvent(QEvent.Type.Leave))
        assert shown() == [[False] * 3, [False] * 3]

    @pytest.mark.parametrize("item", [
        copied("text", "one word"),
        copied("image", make_image(900, 12)),
        copied("image", make_image(12, 900)),
        copied("image", make_image(8, 8)),
    ])
    def test_the_buttons_are_in_the_middle_of_its_picture(self, put_up, item):
        overlay, _ = put_up([item])
        (card,) = overlay.rail.cards
        face = card._face_rect()
        row = card.copy_button.geometry() | card.delete_button.geometry()

        assert face.contains(QRectF(row))
        assert abs(QRectF(row).center().x() - face.center().x()) <= 1
        assert abs(QRectF(row).center().y() - face.center().y()) <= 1
        assert row.center().x() == pytest.approx(card.view_button.geometry().center().x(), abs=1)

    def test_a_long_line_can_be_pulled_to_its_end_and_no_further(self, put_up):
        overlay, _ = put_up([copied("image", make_image(), n) for n in range(10)])
        line = overlay.rail
        assert line.cards[-1].x() > line.width()

        line.pull(100_000)
        last = line.cards[-1]
        assert last.x() + last.width() == line.width() - EDGE

        line.pull(-100_000)
        assert line.cards[0].x() == EDGE

    def test_the_arrows_bring_a_card_into_view(self, put_up):
        overlay, _ = put_up([copied("image", make_image(), n) for n in range(10)])
        line = overlay.rail
        overlay.activateWindow()
        QApplication.processEvents()

        line.hold(line.cards[-1].entry)

        last = line.cards[-1]
        assert 0 <= last.x() and last.x() + last.width() <= line.width()

    def test_the_keys_copy_and_delete_what_has_the_keyboard(self, put_up):
        item = copied("text", "it")
        overlay, asked = put_up([item])
        overlay.activateWindow()
        QApplication.processEvents()
        overlay.rail.step(0)
        card = overlay.rail.cards[0]

        QTest.keyClick(card, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(card, Qt.Key.Key_Delete)
        QTest.keyClick(card, Qt.Key.Key_Return)

        assert asked == [(Action.COPY, item), (Action.DELETE, item)]
        assert overlay.is_looking

    def test_a_card_is_named(self, put_up):
        overlay, _ = put_up([copied("text", "some words")])

        assert overlay.rail.cards[0].accessibleName().startswith("some words")


class TestLookingAtOne:
    def test_its_buttons_ask_for_it(self, put_up, monkeypatch):
        monkeypatch.setattr(platform.current, "can_pin", lambda: True)
        item = copied("image", make_image())
        overlay, asked = put_up([item])
        overlay.look_at(item)

        for action in (Action.COPY, Action.EDIT, Action.PIN, Action.SAVE, Action.DELETE):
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

        shown = overlay.viewer._body.picture_rect()
        ratio = overlay.devicePixelRatioF()
        assert (shown.width() * ratio, shown.height() * ratio) == pytest.approx((40, 30))

    def test_a_click_on_a_recording_opens_it(self, put_up, tmp_path):
        clip = saved(tmp_path / "clip.webm")
        overlay, asked = put_up([], [clip])
        overlay.look_at(clip)
        QApplication.processEvents()
        body = overlay.viewer._body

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
        body = overlay.viewer._body

        QTest.mouseClick(body, Qt.MouseButton.LeftButton, pos=body.rect().center())
        assert overlay.is_looking
        QTest.mouseClick(body, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))

        assert not overlay.is_looking
