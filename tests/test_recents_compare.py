"""Comparing two of the recents."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux.compare import Way
from snipux.history import Action, RecentsOverlay
from test_clothesline import copied, make_image, saved
from test_compare import padded, plain, with_rects
from test_scrolling_watching import until

BEFORE = plain()
AFTER = with_rects(BEFORE, (50, 40, 30, 20), (300, 200, 30, 20))


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def put_up():
    open_ones = []

    def make(copies=(), saves=()):
        overlay = RecentsOverlay(list(copies), list(saves))
        overlay.resize(1280, 800)
        overlay.show()
        open_ones.append(overlay)
        return overlay

    yield make
    for overlay in open_ones:
        if not overlay.is_gone():
            overlay.close()


def picking(overlay, *entries) -> None:
    for entry in entries:
        overlay.toggle_pick(entry)


class TestTheButton:
    def test_only_for_two(self, put_up):
        entries = [copied("image", make_image(), n) for n in range(3)]
        overlay = put_up(entries)
        shown = []
        for entry in entries:
            picking(overlay, entry)
            shown.append(overlay.bar.compare_button.isVisible())

        assert shown == [False, True, False]

    def test_a_recording_or_words_make_no_second_picture(self, put_up, tmp_path):
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"not really")
        words = copied("text", "words")
        overlay = put_up([copied("image", make_image()), words], [clip])

        picking(overlay, *overlay.browsing.all)

        assert len(overlay.making.picked.entries) == 1
        assert not overlay.bar.compare_button.isVisible()


@pytest.fixture
def comparing(put_up):
    # Picked newer first: which is the older is when each was taken.
    older, newer = copied("image", BEFORE, 1), copied("image", AFTER, 2)
    overlay = put_up([older, newer])
    picking(overlay, newer, older)
    overlay.bar.compare_button.click()
    until(lambda: overlay.comparing.found is not None)
    return overlay


class TestComparing:
    def test_it_shows_what_changed(self, comparing):
        page = comparing.comparing
        found = page.found

        assert comparing.making.is_comparing
        assert found.older is BEFORE and found.newer is AFTER
        assert found.differences.boxes == [padded(50, 40, 30, 20), padded(300, 200, 30, 20)]
        assert page.said.text() == "2 changes"
        comparing.grab()

    def test_side_by_side(self, comparing):
        page = comparing.comparing
        marked = page.made.width()

        page.ways.buttons[Way.SIDE_BY_SIDE.value].click()

        assert page.way is Way.SIDE_BY_SIDE and page.made.width() > marked

    def test_copy_and_edit_are_asked_for(self, comparing):
        asked = []
        comparing.compared.connect(lambda action, picture: asked.append((action, picture.size())))
        size = comparing.comparing.made.size()

        comparing.comparing.copy_button.click()
        comparing.comparing.edit_button.click()
        QTest.keySequence(comparing, "Ctrl+C")

        assert asked == [(Action.COPY, size), (Action.EDIT, size), (Action.COPY, size)]

    def test_keys_for_one_do_nothing(self, comparing):
        asked = []
        comparing.acted.connect(lambda *what: asked.append(what))

        for key in (Qt.Key.Key_Delete, Qt.Key.Key_Right, Qt.Key.Key_Insert, Qt.Key.Key_A):
            QTest.keyClick(comparing, key)

        assert asked == [] and comparing.making.is_comparing

    def test_escape_goes_back_to_picking(self, comparing):
        QTest.keyClick(comparing, Qt.Key.Key_Escape)

        assert comparing.isVisible() and not comparing.making.is_comparing
        assert len(comparing.making.picked.entries) == 2

    def test_one_that_goes_meanwhile_ends_it(self, comparing):
        comparing.refresh([comparing.browsing.all[0]], [])

        assert not comparing.making.is_comparing

    def test_identical_ones(self, put_up):
        entries = [copied("image", BEFORE, 1), copied("image", BEFORE.copy(), 2)]
        overlay = put_up(entries)
        picking(overlay, *entries)

        overlay.bar.compare_button.click()
        until(lambda: overlay.comparing.found is not None)

        assert overlay.comparing.said.text() == "No differences"

    def test_different_sizes_are_said(self, put_up):
        entries = [copied("image", plain(400, 300), 1), copied("image", plain(300, 300), 2)]
        overlay = put_up(entries)
        picking(overlay, *entries)

        overlay.bar.compare_button.click()
        until(lambda: overlay.comparing.found is not None)

        assert "Sizes differ" in overlay.comparing.said.text()

    def test_nothing_can_be_done_before_it_is_ready(self, put_up):
        entries = [copied("image", BEFORE, 1), copied("image", AFTER, 2)]
        overlay = put_up(entries)
        picking(overlay, *entries)
        asked = []
        overlay.compared.connect(lambda *what: asked.append(what))

        overlay.bar.compare_button.click()
        overlay.comparing.copy()

        assert asked == [] and not overlay.comparing.copy_button.isEnabled()
        until(lambda: overlay.comparing.copy_button.isEnabled())

    def test_a_file_that_is_gone_goes_back(self, put_up, tmp_path):
        path = saved(tmp_path / "a.png")
        overlay = put_up([copied("image", make_image())], [path])
        picking(overlay, *overlay.browsing.all)
        path.unlink()

        overlay.bar.compare_button.click()

        until(lambda: not overlay.making.is_comparing)
        assert overlay.comparing.found is None

    def test_a_saved_one_is_read_from_its_file(self, put_up, tmp_path):
        path = saved(tmp_path / "a.png", minutes=1)
        newer = with_rects(make_image(), (10, 10, 40, 40), colour="#ffffff")
        overlay = put_up([copied("image", newer, 2)], [path])
        picking(overlay, *overlay.browsing.all)

        overlay.bar.compare_button.click()
        until(lambda: overlay.comparing.found is not None)

        assert overlay.comparing.found.differences.boxes == [QRect(padded(10, 10, 40, 40))]

    def test_closing_while_it_compares_is_fine(self, put_up):
        entries = [copied("image", BEFORE, 1), copied("image", AFTER, 2)]
        overlay = put_up(entries)
        picking(overlay, *entries)

        overlay.bar.compare_button.click()
        overlay.close()
        QTest.qWait(200)

        assert overlay.is_gone() or not overlay.isVisible()
