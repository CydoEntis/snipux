"""Spotting the difference between two pictures."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRect, QSize
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from snipux.compare import Differences, Way, compare, picture_of_changes
from snipux.compare.cells import CELL, changed_cells
from snipux.compare.mask import changed_pixels

# What every box is grown by, all round, and the colour it is drawn in: the
# expected boxes below are worked out by hand from them.
PAD = 4
BOX = QColor("#ff1f5a")
WHITE = "#ffffff"


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def plain(width=400, height=300, colour=WHITE) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    return image


def with_rects(image: QImage, *rects: tuple[int, int, int, int], colour="#000000") -> QImage:
    image = image.copy()
    painter = QPainter(image)
    for rect in rects:
        painter.fillRect(QRect(*rect), QColor(colour))
    painter.end()
    return image


def padded(x, y, width, height) -> QRect:
    return QRect(x - PAD, y - PAD, width + 2 * PAD, height + 2 * PAD)


class TestBoxes:
    def test_each_change_gets_a_box_round_it(self):
        newer = with_rects(plain(), (50, 40, 30, 20), (300, 200, 30, 20))

        found = compare(plain(), newer)

        assert found.boxes == [padded(50, 40, 30, 20), padded(300, 200, 30, 20)]
        assert found.said() == "2 changes"

    def test_a_box_fits_the_change_not_the_grid(self):
        newer = with_rects(plain(), (13, 21, 5, 7))

        assert compare(plain(), newer).boxes == [padded(13, 21, 5, 7)]

    def test_changes_close_together_are_one(self):
        # Six pixels apart: two words of one line.
        newer = with_rects(plain(), (100, 100, 20, 10), (126, 100, 20, 10))

        found = compare(plain(), newer)

        assert found.boxes == [padded(100, 100, 46, 10)] and found.said() == "1 change"

    def test_changes_far_apart_are_not(self):
        newer = with_rects(plain(), (100, 100, 20, 10), (180, 100, 20, 10))

        assert len(compare(plain(), newer).boxes) == 2

    def test_boxes_do_not_overlap(self):
        # An L and a block in its corner: their groups' extents overlap.
        newer = with_rects(
            plain(), (40, 40, 200, 6), (40, 40, 6, 200), (150, 150, 40, 40)
        )

        boxes = compare(plain(), newer).boxes

        assert all(not one.intersects(other) for n, one in enumerate(boxes)
                   for other in boxes[n + 1:])

    def test_a_box_at_the_edge_stays_inside(self):
        newer = with_rects(plain(), (0, 0, 10, 10), (390, 290, 10, 10))

        assert compare(plain(), newer).boxes == [QRect(0, 0, 14, 14), QRect(386, 286, 14, 14)]

    def test_everything_changed_is_one_box(self):
        found = compare(plain(), plain(colour="#000000"))

        assert found.boxes == [QRect(0, 0, 400, 300)]

    def test_on_a_scaled_screen_it_is_in_its_pixels(self):
        older, newer = plain(), with_rects(plain(), (50, 40, 30, 20))
        for image in (older, newer):
            image.setDevicePixelRatio(2.0)

        assert compare(older, newer).boxes == [padded(50, 40, 30, 20)]


class TestNoise:
    def test_identical_pictures_have_no_differences(self):
        found = compare(plain(), plain())

        assert found.boxes == [] and found.said() == "No differences"

    def test_a_faint_change_is_not_one(self):
        # A shadow or a fringe smoothed a little differently: well under an
        # eighth of the way in any channel.
        newer = with_rects(plain(), (50, 50, 100, 100), colour="#f0eef2")

        assert compare(plain(), newer).boxes == []

    def test_a_strong_change_of_one_channel_is_one(self):
        newer = with_rects(plain(), (50, 50, 100, 100), colour="#ffff00")

        assert compare(plain(), newer).boxes == [padded(50, 50, 100, 100)]

    @pytest.mark.parametrize("rect", [(200, 100, 1, 1), (201, 150, 2, 1), (60, 60, 1, 18),
                                      (300, 40, 2, 24)])
    def test_a_pixel_or_two_or_a_caret_is_not_one(self, rect):
        assert compare(plain(), with_rects(plain(), rect)).boxes == []

    @pytest.mark.parametrize("rect", [(200, 100, 4, 4), (60, 60, 1, 120), (40, 40, 160, 2)])
    def test_anything_bigger_is(self, rect):
        assert compare(plain(), with_rects(plain(), rect)).boxes == [padded(*rect)]

    def test_noise_beside_a_change_does_no_harm(self):
        newer = with_rects(plain(), (50, 40, 30, 20), (250, 250, 1, 1))

        assert compare(plain(), newer).boxes == [padded(50, 40, 30, 20)]


class TestSizes:
    def test_only_the_top_left_they_share_is_compared(self):
        older = plain(400, 300)
        newer = with_rects(plain(500, 200), (20, 20, 10, 10), (450, 20, 20, 20))

        found = compare(older, newer)

        assert found.compared == QSize(400, 200) and found.sizes_differ
        assert found.boxes == [padded(20, 20, 10, 10)]
        assert "Sizes differ" in found.said() and "400 × 200" in found.said()

    def test_nothing_in_common_does_not_crash(self):
        found = compare(QImage(), plain())

        assert found.boxes == [] and found.sizes_differ

    def test_a_sliver_is_compared(self):
        found = compare(plain(1, 300), with_rects(plain(3, 300), (0, 0, 1, 300)))

        assert found.boxes == [QRect(0, 0, 1, 300)]


class TestGrid:
    def test_the_first_look_finds_the_cells_a_change_is_in(self):
        newer = with_rects(plain(), (CELL * 3 + 7, CELL * 2, 2, CELL + 1))

        rows = changed_cells(changed_pixels(plain(), newer))

        assert rows[:5] == [0, 0, 0b11000, 0b11000, 0]
        assert not any(rows[5:])


def count_of(colour: QColor, image: QImage, area: QRect | None = None) -> int:
    area = area or image.rect()
    return sum(
        image.pixelColor(x, y) == colour
        for y in range(area.top(), area.bottom() + 1)
        for x in range(area.left(), area.right() + 1)
    )


class TestPicture:
    @pytest.fixture
    def pair(self):
        older = plain(200, 150, "#dddddd")
        return older, with_rects(older, (60, 50, 30, 20))

    def test_the_newer_one_with_its_changes_boxed(self, pair):
        older, newer = pair
        made = picture_of_changes(older, newer, compare(older, newer), Way.MARKED)

        assert made.width() > newer.width() and made.height() > newer.height()
        assert count_of(BOX, made) > 0
        assert count_of(QColor("#000000"), made) == 30 * 20

    def test_side_by_side_has_the_boxes_on_both(self, pair):
        older, newer = pair
        made = picture_of_changes(older, newer, compare(older, newer), Way.SIDE_BY_SIDE)
        half = made.width() // 2

        assert made.width() > older.width() + newer.width()
        assert count_of(BOX, made, QRect(0, 0, half, made.height())) > 0
        assert count_of(BOX, made, QRect(half, 0, made.width() - half, made.height())) > 0

    def test_no_boxes_where_nothing_changed(self, pair):
        older, _newer = pair
        found = Differences(older.size(), older.size())

        for way in Way:
            assert count_of(BOX, picture_of_changes(older, older, found, way)) == 0

    def test_pictures_of_different_sizes(self, pair):
        older, newer = pair
        bigger = plain(260, 120)
        found = compare(older, bigger)

        made = picture_of_changes(older, bigger, found, Way.SIDE_BY_SIDE)

        assert made.width() > older.width() + bigger.width()
        assert made.height() > older.height()
