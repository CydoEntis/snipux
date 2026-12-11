"""Joining several of the recents into one picture."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux.combo import MOST, Between, Combo, join
from snipux.combo.layout import lay_out
from snipux.combo.style import names
from snipux.history import Action, RecentsOverlay
from test_clothesline import copied, make_image, saved


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def plain(colour, width=300, height=200) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    return image


RED, BLUE = "#ff0000", "#0000ff"
EVERY_COMBO = [
    Combo(stacked, between) for stacked in (False, True) for between in Between
]


class TestLayout:
    @pytest.mark.parametrize("combo", EVERY_COMBO)
    @pytest.mark.parametrize("sizes", [
        [(300, 200), (300, 200)], [(300, 200), (40, 900), (1000, 50)], [(1, 1), (4000, 3000)],
        [(20, 20)] * MOST,
    ])
    def test_nothing_overlaps_and_all_of_it_is_inside(self, combo, sizes):
        layout = lay_out([QSize(*size) for size in sizes], combo)
        whole = QRectF(0, 0, layout.size.width(), layout.size.height())
        pieces = [*layout.pictures, *[name for name in layout.names if not name.isEmpty()]]

        assert all(whole.contains(piece) for piece in pieces)
        for n, piece in enumerate(pieces):
            assert not any(piece.intersects(other) for other in pieces[n + 1 :])
        assert len(layout.gaps) == len(sizes) - 1

    def test_they_are_made_as_high_as_each_other(self):
        layout = lay_out([QSize(300, 200), QSize(300, 150)], Combo())

        assert [picture.height() for picture in layout.pictures] == [150, 150]

    def test_none_is_made_less_than_half_as_big(self):
        layout = lay_out([QSize(300, 1000), QSize(300, 10)], Combo())

        assert layout.pictures[0].height() == 500

    def test_the_whole_of_it_stays_a_size_that_can_be_made(self):
        layout = lay_out([QSize(8000, 8000)] * 9, Combo())

        assert layout.size.width() * layout.size.height() < 70_000_000


class TestPicture:
    def test_side_by_side_and_stacked(self):
        for stacked in (False, True):
            joined = join([plain(RED), plain(BLUE)], Combo(stacked))
            layout = lay_out([QSize(300, 200)] * 2, Combo(stacked))

            for at, colour in zip(layout.pictures, (RED, BLUE)):
                assert joined.pixelColor(at.center().toPoint()) == QColor(colour)

    def test_a_picture_of_a_scaled_screen_is_all_there(self):
        sharp = plain(RED)
        sharp.setDevicePixelRatio(2)
        joined = join([sharp, plain(BLUE)], Combo())
        at = lay_out([QSize(300, 200)] * 2, Combo()).pictures[0]

        assert joined.pixelColor(at.bottomRight().toPoint() - QPoint(2, 2)) == QColor(RED)

    @pytest.mark.parametrize("stacked", [False, True])
    def test_an_arrow_goes_in_the_gap(self, stacked):
        combo = Combo(stacked, Between.ARROWS)
        joined = join([plain(RED), plain(BLUE)], combo)
        (gap,) = lay_out([QSize(300, 200)] * 2, combo).gaps

        assert joined.pixelColor(gap.center().toPoint()) != joined.pixelColor(1, 1)

    def test_names(self):
        assert names(2) == ["Before", "After"]
        assert names(3) == ["1", "2", "3"]
        join([plain(RED)] * 3, Combo(False, Between.NAMES))


@pytest.fixture
def put_up():
    open_ones = []

    def make(copies=(), saves=(), style="clothesline"):
        overlay = RecentsOverlay(list(copies), list(saves), style)
        overlay.resize(1280, 800)
        overlay.show()
        open_ones.append(overlay)
        return overlay

    yield make
    for overlay in open_ones:
        if not overlay.is_gone():
            overlay.close()


def ctrl_click(card) -> None:
    QTest.mouseClick(
        card, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier,
        card.card_rect().center().toPoint(),
    )


@pytest.mark.parametrize("style", ["clothesline", "stack", "grid"])
class TestPicking:
    @pytest.fixture
    def entries(self):
        return [copied("image", plain(RED), 2), copied("image", plain(BLUE), 1),
                copied("text", "words")]

    def test_ctrl_click_picks_in_order(self, put_up, entries, style):
        overlay = put_up(entries, style=style)
        first, second, _words = overlay.rail.cards

        ctrl_click(second)
        assert overlay.bar.isVisible() and not overlay.bar.join_button.isEnabled()
        ctrl_click(first)

        assert overlay.making.picked.entries == [entries[1], entries[0]]
        assert [card.number for card in (first, second)] == [2, 1]
        assert overlay.bar.join_button.isEnabled()
        overlay.grab()

    def test_ctrl_click_again_lets_one_go(self, put_up, entries, style):
        overlay = put_up(entries, style=style)
        first, second, _words = overlay.rail.cards
        ctrl_click(first)
        ctrl_click(second)

        ctrl_click(second)

        assert overlay.making.picked.entries == [entries[0]]

    def test_a_plain_click_lets_them_all_go(self, put_up, entries, style):
        overlay = put_up(entries, style=style)
        first, second, _words = overlay.rail.cards
        ctrl_click(first)

        QTest.mouseClick(
            second, Qt.MouseButton.LeftButton, pos=second.card_rect().center().toPoint()
        )

        assert overlay.making.picked.entries == []
        assert overlay.rail.selected is entries[1]

    def test_clear_lets_them_go(self, put_up, entries, style):
        overlay = put_up(entries, style=style)
        overlay.toggle_pick(entries[0])

        overlay.bar.clear_button.click()

        assert overlay.making.picked.entries == [] and not overlay.bar.isVisible()

    def test_words_cannot_be_picked(self, put_up, entries, style):
        overlay = put_up(entries, style=style)

        ctrl_click(overlay.rail.cards[2])

        assert overlay.making.picked.entries == [] and not overlay.bar.isVisible()

    def test_insert_picks_what_has_the_keyboard(self, put_up, entries, style):
        overlay = put_up(entries, style=style)
        overlay.activateWindow()
        QApplication.processEvents()
        overlay.rail.step(0)

        QTest.keyClick(QApplication.focusWidget() or overlay, Qt.Key.Key_Insert)

        assert overlay.making.picked.entries == [entries[0]]

    def test_one_thrown_away_is_no_longer_picked(self, put_up, entries, style):
        overlay = put_up(entries, style=style)
        overlay.toggle_pick(entries[0])
        overlay.toggle_pick(entries[1])

        overlay.refresh(entries[1:], [])

        assert overlay.making.picked.entries == [entries[1]]
        assert overlay.rail.cards[0].number == 1

    def test_escape_lets_them_go_before_it_closes(self, put_up, entries, style):
        overlay = put_up(entries, style=style)
        overlay.toggle_pick(entries[0])

        QTest.keyClick(overlay, Qt.Key.Key_Escape)
        assert overlay.isVisible() and not overlay.making.picked.entries

        QTest.keyClick(overlay, Qt.Key.Key_Escape)
        assert not overlay.isVisible()

    def test_no_more_than_can_be_made_out(self, put_up, style):
        entries = [copied("image", plain(RED), n) for n in range(MOST + 2)]
        overlay = put_up(entries, style=style)

        for entry in entries:
            overlay.toggle_pick(entry)

        assert len(overlay.making.picked.entries) == MOST


class TestJoining:
    @pytest.fixture
    def joining(self, put_up, tmp_path):
        entries = [copied("image", plain(RED), 1), copied("image", plain(BLUE))]
        overlay = put_up(entries)
        for entry in entries:
            overlay.toggle_pick(entry)
        overlay.bar.join_button.click()
        return overlay

    def test_it_shows_what_they_make(self, joining):
        assert joining.making.is_combining
        before = joining.combining.joined.size()

        joining.combining.ways.buttons["Stacked"].click()

        assert joining.combining.joined.size() != before
        assert joining.combining.combo.stacked
        joining.grab()

    def test_the_names_button_says_what_they_will_be(self, joining):
        button = joining.combining.betweens.buttons[Between.NAMES.value]
        assert button.text() == "Before / after"

        button.click()
        assert joining.combining.combo.between is Between.NAMES

    def test_copy_and_edit_are_asked_for(self, joining):
        asked = []
        joining.joined.connect(lambda action, picture: asked.append((action, picture.size())))
        size = joining.combining.joined.size()

        joining.combining.copy_button.click()
        joining.combining.edit_button.click()
        QTest.keySequence(joining, "Ctrl+C")

        assert asked == [(Action.COPY, size), (Action.EDIT, size), (Action.COPY, size)]

    def test_escape_goes_back_to_picking(self, joining):
        QTest.keyClick(joining, Qt.Key.Key_Escape)

        assert joining.isVisible() and not joining.making.is_combining
        assert len(joining.making.picked.entries) == 2

    def test_keys_for_one_do_nothing(self, joining):
        asked = []
        joining.acted.connect(lambda *what: asked.append(what))

        for key in (Qt.Key.Key_Delete, Qt.Key.Key_Right, Qt.Key.Key_Insert, Qt.Key.Key_A):
            QTest.keyClick(joining, key)

        assert asked == [] and joining.making.is_combining and joining.search.text() == ""

    def test_one_that_goes_meanwhile_ends_it(self, joining):
        joining.refresh([joining.browsing.all[0]], [])

        assert not joining.making.is_combining

    def test_a_file_that_is_gone_is_not_joined(self, put_up, tmp_path):
        path = saved(tmp_path / "a.png")
        overlay = put_up([copied("image", make_image())], [path])
        for entry in list(overlay.browsing.all):
            overlay.toggle_pick(entry)
        path.unlink()

        overlay.bar.join_button.click()

        assert not overlay.making.is_combining
