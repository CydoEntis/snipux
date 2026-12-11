"""Finding one of the recents by what it says."""

from __future__ import annotations

import datetime
import threading
import time

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import output
from snipux.history import Catalog, RecentsOverlay, WordIndex
from snipux.history.search import matching
from snipux.sensitive import RecognitionFailed, RecognizedWord
from test_clothesline import copied, make_image, saved


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def wait_for(condition) -> None:
    until = time.monotonic() + 5
    while not condition() and time.monotonic() < until:
        QTest.qWait(5)
    assert condition()


def reads(words_by_width):
    """Recognises by how wide the picture is."""
    def recognize(image: QImage):
        words = words_by_width.get(image.width(), "")
        return [[RecognizedWord(word, QRectF()) for word in words.split()]]
    return recognize


@pytest.fixture
def put_up():
    open_ones = []

    def make(copies=(), saves=(), style="clothesline", words=None):
        overlay = RecentsOverlay(list(copies), list(saves), style, words)
        overlay.resize(1280, 800)
        overlay.show()
        open_ones.append(overlay)
        return overlay

    yield make
    for overlay in open_ones:
        if not overlay.is_gone():
            overlay.close()


class TestMatching:
    def test_by_its_words_its_name_and_what_was_read_of_it(self, tmp_path):
        text = copied("text", "The Invoice, due Tuesday")
        path = saved(tmp_path / "Invoice march.png")
        picture = copied("image", make_image())
        said = {picture: "total INVOICE 12"}

        def found(wanted):
            return matching(
                [text, path, picture], wanted, lambda entry: said.get(entry, ""), Catalog()
            )

        assert found("invoice") == [text, path, picture]
        assert found("tuesday invoice") == [text]
        assert found("MARCH") == [path]
        assert found("12") == [picture]
        assert found("  ") == [text, path, picture]
        assert found("nowhere") == []

    def test_by_the_window_it_was_of_and_its_type(self, tmp_path):
        snip = saved(tmp_path / "a.png")
        clip = tmp_path / "b.webm"
        copy = output.CopiedItem(
            "image", make_image(), datetime.datetime(2026, 1, 2, 12, 0), window="Firefox"
        )
        catalog = Catalog()
        catalog.fill([], {snip: ("Slack", ""), clip: ("firefox docs", "0:12")})

        def found(wanted):
            return matching([snip, clip, copy], wanted, lambda _entry: "", catalog)

        assert found("slack") == [snip]
        assert found("firefox") == [clip, copy]
        assert found("recording") == [clip]
        assert found("screenshot firefox") == [copy]


class TestReading:
    def test_each_picture_is_read_once_and_nothing_else_is(self, tmp_path):
        seen = []

        def recognize(image):
            seen.append(image.width())
            assert threading.current_thread() is not threading.main_thread()
            return [[RecognizedWord("hello", QRectF())]]

        entries = [
            copied("image", make_image(30)), copied("text", "words"),
            saved(tmp_path / "a.png"), tmp_path / "clip.webm",
        ]
        index = WordIndex(recognize)
        index.read(entries)
        index.read(entries)
        wait_for(lambda: not index.is_reading)
        index.read(entries)

        assert sorted(seen) == [30, 400]
        assert index.words_of(entries[0]) == index.words_of(entries[2]) == "hello"
        assert index.words_of(entries[1]) == ""

    def test_one_that_cannot_be_read_does_not_stop_the_rest(self):
        def recognize(image):
            if image.width() == 30:
                raise RecognitionFailed("no")
            return [[RecognizedWord("hello", QRectF())]]

        entries = [copied("image", make_image(30)), copied("image", make_image(40))]
        index = WordIndex(recognize)
        index.read(entries)
        wait_for(lambda: not index.is_reading)

        assert [index.words_of(entry) for entry in entries] == ["", "hello"]

    def test_what_is_gone_is_forgotten(self):
        entry = copied("image", make_image())
        index = WordIndex(reads({400: "secret"}))
        index.read([entry])
        wait_for(lambda: not index.is_reading)

        index.read([])

        assert index.words_of(entry) == "" and index._words == {}

    def test_a_file_edited_since_is_read_again(self, tmp_path):
        path = saved(tmp_path / "a.png")
        index = WordIndex(reads({400: "old", 50: "new"}))
        index.read([path])
        wait_for(lambda: not index.is_reading)

        make_image(50).save(str(path), "PNG")
        index.read([path])
        wait_for(lambda: index.words_of(path) == "new")

    def test_with_nothing_to_read_with(self):
        index = WordIndex(None)
        index.read([copied("image", make_image())])

        assert not index.is_reading and not index.can_read


@pytest.mark.parametrize("style", ["clothesline", "stack", "grid"])
class TestOnTheOverlay:
    def test_typing_shows_only_what_has_it(self, put_up, style):
        apple, pear = copied("text", "apple", 1), copied("text", "pear")
        overlay = put_up([apple, pear], style=style)

        QTest.keyClick(overlay, "/")
        QTest.keyClicks(overlay.search, "pea")

        assert overlay.search.text() == "pea"
        assert [card.entry for card in overlay.rail.cards] == [pear]

    def test_a_letter_that_means_nothing_else_starts_a_search(self, put_up, style):
        apple, pear = copied("text", "apple", 1), copied("text", "zebra")
        overlay = put_up([apple, pear], style=style)

        QTest.keyClick(overlay, "z")

        assert overlay.search.text() == "z"
        assert [card.entry for card in overlay.rail.cards] == [pear]

    def test_what_is_read_in_the_meantime_is_shown(self, put_up, style):
        picture = copied("image", make_image())
        overlay = put_up([picture], style=style, words=WordIndex(reads({400: "banana"})))

        overlay.search.setText("banana")
        wait_for(lambda: [card.entry for card in overlay.rail.cards] == [picture])

    def test_clearing_it_brings_them_all_back(self, put_up, style):
        overlay = put_up([copied("text", "apple", 1), copied("text", "pear")], style=style)
        overlay.search.setText("zebra")
        assert overlay.rail.cards == [] and "zebra" in overlay.rail.empty
        overlay.grab()

        QTest.keyClick(overlay.search, Qt.Key.Key_Escape)

        assert overlay.search.text() == "" and len(overlay.rail.cards) == 2

    def test_escape_with_nothing_typed_closes_it(self, put_up, style):
        overlay = put_up([copied("text", "apple")], style=style)

        QTest.keyClick(overlay.search, Qt.Key.Key_Escape)

        assert not overlay.isVisible()

    def test_the_arrows_go_through_what_was_found(self, put_up, style):
        a, _b, c = entries = [
            copied("text", "apple", 2), copied("text", "pear", 1), copied("text", "apples"),
        ]
        overlay = put_up(entries, style=style)
        overlay.search.setText("apple")
        overlay.look_at(a)

        QTest.keyClick(overlay, Qt.Key.Key_Right)

        assert overlay.viewer.entry is c

    def test_none_falls_off_for_not_being_found(self, put_up, style):
        overlay = put_up([copied("text", "apple", 1), copied("text", "pear")], style=style)
        if style == "clothesline":
            overlay.rail._dropping.stop()
            overlay.search.setText("pear")
            assert overlay.rail._falling.count == 0

    def test_the_box_is_not_on_any_card(self, put_up, style):
        overlay = put_up([copied("image", make_image(), n) for n in range(9)], style=style)
        overlay.rail.resize(overlay.size())
        box = overlay.search
        top = box.mapTo(overlay, box.rect().topLeft())
        area = box.rect().translated(top)

        assert overlay.rect().contains(area)
        if style == "stack":
            assert not area.intersects(
                overlay.rail._window.rect().translated(
                    overlay.rail._window.mapTo(overlay, overlay.rail._window.rect().topLeft())
                )
            )
