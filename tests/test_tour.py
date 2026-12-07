"""The first-run tour, as the user sees it: its pages, its keys, its window."""

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux.design import tokens
from snipux.tour import RECENTS, RECORD, SNIP, TEXT, TourWindow, tour_pages
from snipux.tour.art import PageArt
from snipux.tour.dots import PageDots

BOUND = {
    SNIP: "Control+Alt+S",
    RECORD: "Control+Alt+R",
    RECENTS: "Control+Alt+H",
    TEXT: "Control+Alt+C",
}


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window():
    shown = TourWindow(tour_pages(BOUND))
    yield shown
    shown.close()


def _pixel(widget, point: QPointF) -> QColor:
    """The colour `grab()` painted at `point`, in the widget's logical pixels."""
    image = widget.grab().toImage()
    ratio = image.devicePixelRatio()
    return image.pixelColor(int(point.x() * ratio), int(point.y() * ratio))


def _near(colour: QColor, expected: str, slack: int = 6) -> bool:
    want = QColor(expected)
    return all(
        abs(a - b) <= slack
        for a, b in zip(colour.getRgb()[:3], want.getRgb()[:3])
    )


class TestPages:
    def test_six_pages_in_order(self):
        titles = [page.title for page in tour_pages(BOUND)]

        assert titles == [
            "Snip anything",
            "Record your screen",
            "Your recent snips",
            "Copy text from anywhere",
            "The tray has the rest",
            "You're set",
        ]

    def test_each_page_names_its_bound_keys_as_a_keyboard_has_them(self):
        snip, record, recents, text = tour_pages(BOUND)[:4]

        assert snip.keys == ("Ctrl", "Alt", "S")
        assert "Press Ctrl+Alt+S" in snip.text
        assert record.keys == ("Ctrl", "Alt", "R")
        assert "Ctrl+Alt+R" in record.text
        assert recents.keys == ("Ctrl", "Alt", "H")
        assert "tray icon" in recents.text
        assert text.keys == ("Ctrl", "Alt", "C")

    def test_a_changed_shortcut_is_the_one_shown(self):
        snip = tour_pages({**BOUND, SNIP: "Super+Shift+X"})[0]

        assert snip.keys == ("Super", "Shift", "X")
        assert "Super+Shift+X" in snip.text
        assert "Ctrl+Alt+S" not in snip.text

    @pytest.mark.parametrize("job, index, tray_row", [
        (SNIP, 0, "Snip"),
        (RECORD, 1, "Snip"),
        (RECENTS, 2, "Show recents"),
        (TEXT, 3, "Copy text from the screen"),
    ])
    def test_one_that_is_off_says_where_in_the_tray_to_find_it(self, job, index, tray_row):
        page = tour_pages({**BOUND, job: None})[index]

        assert page.keys == ()
        assert "Ctrl" not in page.text
        assert "tray" in page.text
        assert tray_row in page.text

    def test_the_tray_page_draws_the_menu_rows_it_names(self):
        tray = tour_pages(BOUND)[4]

        assert tray.menu
        assert "Measure the screen" in tray.menu
        assert "Record steps" in tray.menu


class TestNavigation:
    def test_it_opens_on_the_first_page_with_nothing_to_go_back_to(self, window):
        assert window.index == 0
        assert window.title.text() == "Snip anything"
        assert window.back_button.isHidden()
        assert not window.skip_button.isHidden()
        assert window.next_button.text() == "Next"

    def test_next_and_back_turn_the_pages(self, window):
        window.next_button.click()
        window.next_button.click()
        assert window.title.text() == "Your recent snips"
        assert not window.back_button.isHidden()
        assert window.dots.current == 2

        window.back_button.click()
        assert window.title.text() == "Record your screen"
        assert window.dots.current == 1

    def test_the_last_page_is_done_and_done_closes_it(self, window):
        window.show()
        for _ in range(len(window.pages) - 1):
            window.next_button.click()

        assert window.title.text() == "You're set"
        assert window.next_button.text() == "Done"
        assert window.skip_button.isHidden()

        window.next_button.click()
        assert not window.isVisible()

    def test_skip_closes_it_from_any_page(self, window):
        window.show()
        window.next_button.click()

        window.skip_button.click()

        assert not window.isVisible()

    def test_escape_skips(self, window):
        window.show()

        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert not window.isVisible()

    def test_escape_skips_with_a_button_focused(self, window):
        window.show()
        window.next_button.setFocus()

        QTest.keyClick(window.next_button, Qt.Key.Key_Escape)

        assert not window.isVisible()

    def test_the_arrow_keys_turn_the_pages(self, window):
        QTest.keyClick(window, Qt.Key.Key_Right)
        QTest.keyClick(window, Qt.Key.Key_Right)
        QTest.keyClick(window, Qt.Key.Key_Left)

        assert window.index == 1

    def test_back_on_the_first_page_stays_there(self, window):
        QTest.keyClick(window, Qt.Key.Key_Left)

        assert window.index == 0

    def test_return_on_next_turns_the_page(self, window):
        QTest.keyClick(window.next_button, Qt.Key.Key_Return)

        assert window.index == 1


class TestPainting:
    def _art(self, page, width=420):
        art = PageArt()
        art.resize(width, art.height())
        art.show_page(page)
        return art

    def test_the_keys_are_drawn_as_caps_under_the_icon(self):
        art = self._art(tour_pages(BOUND)[0])

        caps = art.key_cap_rects()
        assert len(caps) == 3
        assert all(cap.top() > art.disc_rect().bottom() for cap in caps)
        assert all(cap.right() <= art.width() for cap in caps)
        first = caps[0]
        assert _near(
            _pixel(art, QPointF(first.left() + 4, first.top() + 6)), tokens.Win.CONTROL_BG
        )

    def test_a_page_with_no_keys_draws_no_caps_and_centres_its_icon(self):
        art = self._art(tour_pages({**BOUND, SNIP: None})[0])

        assert art.key_cap_rects() == []
        assert abs(art.disc_rect().center().y() - art.height() / 2) < 1

    def test_the_icon_is_drawn_in_the_accent(self):
        art = self._art(tour_pages(BOUND)[0])
        disc = art.disc_rect()
        image = art.grab().toImage()
        ratio = image.devicePixelRatio()
        accent = QColor(tokens.Color.ACCENT)

        lit = sum(
            1
            for x in range(int(disc.left() * ratio), int(disc.right() * ratio))
            for y in range(int(disc.top() * ratio), int(disc.bottom() * ratio))
            if _near(image.pixelColor(x, y), accent.name(), 24)
        )

        assert lit > 20

    def test_the_tray_page_draws_a_menu_instead(self):
        art = self._art(tour_pages(BOUND)[4])
        menu = art.menu_rect()

        assert art.key_cap_rects() == []
        assert menu.height() > 4 * 20
        assert _near(
            _pixel(art, QPointF(menu.right() - 4, menu.bottom() - 4)), tokens.Win.WINDOW_BG
        )

    def test_the_current_dot_is_the_accent(self):
        dots = PageDots(6)
        dots.show_page(2)
        rects = dots.dot_rects()

        assert rects[2].width() > rects[0].width()
        assert _near(_pixel(dots, rects[2].center()), tokens.Color.ACCENT)
        assert _near(_pixel(dots, rects[0].center()), tokens.Win.TOGGLE_OFF)

    def test_every_page_of_the_window_paints(self, window):
        for _ in window.pages:
            assert not window.grab().isNull()
            window.next_page()

    def test_the_words_fit_the_window(self, window):
        margins = window.body.layout().contentsMargins()
        width = window.width() - margins.left() - margins.right()
        metric = tokens.WinMetric
        body = window.height() - metric.TITLEBAR_H - metric.FOOTER_H
        room = body - margins.top() - margins.bottom() - window.art.height() - window.dots.height()
        for page in window.pages:
            window.title.setText(page.title)
            window.text.setText(page.text)
            needed = window.title.heightForWidth(width) + window.text.heightForWidth(width)
            # And the two gaps around the title.
            assert needed + 28 <= room, page.title
