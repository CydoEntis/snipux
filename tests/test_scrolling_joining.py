"""The joiner: frames of a page being scrolled, joined into one picture.

The page is drawn here, so every picture is compared with it pixel for pixel.
"""

import random

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QApplication

from scrolling_support import (
    Window,
    blank,
    differing_rows,
    draw_text,
    join,
    list_page,
    picture_page,
    same_rows_page,
    text_page,
)
from snipux.scrolling import Progress
from snipux.scrolling.joining import Joiner, picture, row_limit

WIDTH, ROWS = 800, 600


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def prose():
    return text_page(WIDTH, 3000)


def down(window, step, start=0):
    return [*range(start, window.furthest, step), window.furthest]


def wandering(window, least, most, seed=3):
    chance, tops = random.Random(seed), [0]
    while tops[-1] < window.furthest:
        tops.append(min(window.furthest, tops[-1] + chance.randint(least, most)))
    return tops


def wrong_rows(window, tops, columns=None):
    joiner, _ = join(window, tops)
    return differing_rows(joiner.finish(), window.truth(), columns)


class TestScrollingDown:
    @pytest.mark.parametrize("step", [31, 130, 333, 450])
    def test_the_picture_is_the_page(self, prose, step):
        window = Window(prose, ROWS)
        assert wrong_rows(window, down(window, step)) == []

    def test_uneven_scrolling(self, prose):
        window = Window(prose, ROWS)
        assert wrong_rows(window, wandering(window, 5, 400)) == []

    def test_one_screen_is_one_frame(self, prose):
        window = Window(prose, ROWS)
        joiner, done = join(window, [0, 0, 0])
        assert done == [Progress.STARTED, Progress.STILL, Progress.STILL]
        assert differing_rows(joiner.finish(), window.frame(0)) == []
        assert joiner.screens == 1

    def test_rows_and_screens_grow(self, prose):
        joiner, _ = join(Window(prose, ROWS), [0, 300, 600])
        assert (joiner.rows, joiner.screens) == (1200, 2)

    def test_the_last_small_scroll_is_in_the_picture(self, prose):
        window = Window(prose, ROWS)
        joiner, _ = join(window, [0, 300, 317])
        assert differing_rows(joiner.finish(), window.truth(0, 317)) == []

    def test_pictures_and_blank_stretches(self):
        window = Window(picture_page(WIDTH, 3000, 3), ROWS)
        assert wrong_rows(window, wandering(window, 20, 180)) == []

    def test_dark_and_faint(self):
        page = text_page(WIDTH, 3000, 9, paper="#1b1b1f", ink="#6a6a70", pixels=13)
        window = Window(page, ROWS)
        assert wrong_rows(window, wandering(window, 20, 300)) == []

    def test_a_narrow_column(self):
        window = Window(text_page(260, 2400, 9, pixels=13), 420)
        assert wrong_rows(window, wandering(window, 20, 220)) == []

    def test_nothing_is_nothing(self):
        joiner = Joiner()
        assert joiner.finish().isNull() and joiner.rows == 0 and joiner.screens == 0


class TestGoingBack:
    def test_scrolling_back_up_changes_nothing(self, prose):
        window = Window(prose, ROWS)
        there = down(window, 170)
        assert wrong_rows(window, [*there[:8], *there[8:2:-1], *there]) == []

    def test_stopping_back_up_keeps_what_was_reached(self, prose):
        window = Window(prose, ROWS)
        joiner, _ = join(window, [0, 200, 400, 600, 400, 200])
        assert differing_rows(joiner.finish(), window.truth(0, 600)) == []


class TestTooFast:
    def test_a_jump_is_lost_and_not_joined(self, prose):
        window = Window(prose, ROWS)
        joiner, done = join(window, [0, 1500])
        assert done[-1] is Progress.LOST
        assert differing_rows(joiner.finish(), window.frame(0)) == []

    def test_scrolling_back_a_little_goes_on(self, prose):
        window = Window(prose, ROWS)
        tops = [0, 200, 1700, 1900, 600, *down(window, 250, 700)]
        assert wrong_rows(window, tops) == []

    @pytest.mark.parametrize(
        "page",
        [text_page, picture_page, list_page],
        ids=["text", "pictures", "list"],
    )
    def test_nothing_is_ever_joined_across_a_gap(self, page):
        window = Window(page(WIDTH, 4000), ROWS, header=50)
        chance = random.Random(1)
        for _ in range(12):
            start = chance.randint(0, window.furthest - 1300)
            end = start + chance.randint(ROWS + 1, 1300)
            _, done = join(window, [start, end])
            assert done[-1] is not Progress.MOVED, (start, end)

    def test_two_pictures_under_the_same_white_are_not_one(self):
        # Their last 66 rows in common: blank, then each the top of another
        # picture. Blurred, they agreed well enough to be believed.
        window = Window(picture_page(1200, 7000, 3), 800)
        _, done = join(window, [3122, 5623])
        assert done[-1] is Progress.LOST


class TestWhatStaysPut:
    def test_a_header_and_a_footer_are_kept_once(self, prose):
        window = Window(prose, ROWS, header=70, footer=50)
        assert wrong_rows(window, wandering(window, 20, 260)) == []

    def test_a_scrollbar_does_not_matter(self, prose):
        window = Window(prose, ROWS, header=60, scrollbar=True)
        assert wrong_rows(window, wandering(window, 20, 260), WIDTH - 20) == []

    def test_a_floating_button_is_not_repeated_over_the_text(self, prose):
        window = Window(prose, ROWS, button=True)
        assert wrong_rows(window, wandering(window, 20, 260), WIDTH - 100) == []


class TestWhatChangesByItself:
    def test_only_the_animated_block_differs(self, prose):
        block = QRect(100, 900, 300, 200)
        window = Window(prose, ROWS, animated=block)
        rows = wrong_rows(window, wandering(window, 20, 260))
        assert rows != [-1]
        assert all(block.top() <= row <= block.bottom() for row in rows)

    def test_a_large_animation_does_not_shift_the_rest(self):
        # Coloured in strongly enough that a row off fitted as well.
        block = QRect(100, 1200, 500, 300)
        window = Window(picture_page(1200, 7000, 3), 800, animated=block, header=60)
        tops = [753, 996, 1049, 1075, 1335, 1487]
        joiner, _ = join(window, tops)
        assert joiner.finish().height() == 800 + 1487 - 753

    def test_noise_leaves_the_height_right(self, prose):
        window = Window(prose, ROWS, noise=10)
        joiner, _ = join(window, [0, 250, 500, 750])
        assert joiner.finish().height() == ROWS + 750

    def test_frames_caught_between_two_rows(self, prose):
        window = Window(prose, ROWS)
        tops = [0]
        for rest in range(300, 2101, 300):
            tops += [rest - 120.4, rest - 33.6, rest]
        joiner, _ = join(window, tops)
        # To the row only where frames are: these are up to half of one off.
        assert abs(joiner.finish().height() - (ROWS + 2100)) <= 3

    def test_a_picture_that_loads_late(self):
        page = text_page(WIDTH, 3000)
        empty = page.copy()
        painter = QPainter(empty)
        painter.fillRect(100, 700, 400, 240, page.pixelColor(0, 0))
        painter.end()
        before, after = Window(empty, ROWS), Window(page, ROWS)
        joiner, _ = join(before, [0, 180, 360])
        _, done = join(after, [360, *down(after, 150, 480)], joiner)
        assert Progress.LOST not in done
        assert joiner.finish().height() == after.truth().height()


class TestRepeatingRows:
    @pytest.mark.parametrize("jump", [700, 1500, 2100])
    def test_a_list_jumped_past_is_lost_not_guessed(self, jump):
        # Its rows look alike, so a part that shares nothing with the last
        # one still fits a little somewhere.
        window = Window(list_page(WIDTH, 4000), ROWS)
        joiner, done = join(window, [0, 100, 100 + jump])
        assert done[-1] is Progress.LOST
        assert joiner.finish().height() == ROWS + 100

    def test_a_lost_list_goes_on_from_where_it_was_left(self):
        window = Window(list_page(WIDTH, 4000), ROWS)
        joiner, _ = join(window, [0, 100, 1700, 250, 500])
        assert differing_rows(joiner.finish(), window.truth(0, 500)) == []

    @pytest.mark.parametrize("step", [60, 96, 310])
    def test_a_list(self, step):
        window = Window(list_page(WIDTH, 3000), ROWS)
        assert wrong_rows(window, down(window, step)) == []

    def test_a_jump_to_rows_that_look_alike_is_said(self):
        # A whole number of rows further on: only the labels differ.
        window = Window(list_page(WIDTH, 4000), ROWS)
        _, done = join(window, [0, 48 * 30])
        assert done[-1] is Progress.LOST

    def test_a_clock_ticking_on_a_list_is_not_a_jump(self):
        page = list_page(WIDTH, 3000)
        block = QRect(300, 200, 200, 60)
        _, done = join(Window(page, ROWS, animated=block), [0, 0, 0])
        assert done[1:] == [Progress.STILL] * 2

    def test_rows_all_the_same_are_never_guessed_at(self):
        window = Window(same_rows_page(WIDTH, 2400), ROWS)
        joiner, done = join(window, down(window, 55))
        assert Progress.MOVED not in done
        assert joiner.finish().height() == ROWS

    def test_a_blank_screen_is_not_joined(self):
        page = blank(WIDTH, 3200)
        draw_text(page, QRect(30, 20, 700, 300), 4)
        draw_text(page, QRect(30, 1400, 700, 1700), 5)
        joiner, _ = join(Window(page, ROWS), [0, 200, 400, 600, 800, 1000, 1200])
        assert joiner.finish().height() <= ROWS + 400


class TestLimits:
    def test_full_says_so_and_keeps_the_picture(self, prose, monkeypatch):
        monkeypatch.setattr(picture, "MAX_ROWS", 1500)
        window = Window(prose, ROWS)
        joiner, done = join(window, down(window, 200))
        assert done[-1] is Progress.FULL and joiner.is_full
        whole = joiner.finish()
        assert whole.height() <= 1500
        assert differing_rows(whole, window.truth(0, whole.height() - ROWS)) == []

    def test_a_wide_region_has_fewer_rows(self):
        assert row_limit(1000) > row_limit(6000) > ROWS

    @pytest.mark.parametrize("size", [(8, 8), (3, 200), (200, 3), (40, 40)])
    def test_a_tiny_region_is_safe(self, size):
        window = Window(text_page(*size), size[1])
        joiner, _ = join(window, [0, 0])
        assert joiner.finish().size() == window.frame(0).size()

    def test_a_frame_of_another_size_is_not_joined(self, prose):
        joiner, _ = join(Window(prose, ROWS), [0, 200])
        _, done = join(Window(prose, ROWS - 100), [250], joiner)
        assert done == [Progress.LOST]
