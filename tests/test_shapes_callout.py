"""The callout: point, then place its words (#105)."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QFont, QFontMetricsF
from PySide6.QtWidgets import QApplication

from snipux.design.tokens import Color, Metric
from snipux.shapes import Callout, render
from snipux.shapes.wrap import wrap_text
from tests.shapes_support import BACKGROUND, RED, make_image


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


TIP = QPointF(200, 200)


def callout(end: QPointF, text: str = "", start: QPointF = TIP, width: float = 4) -> Callout:
    return Callout(colour=RED, stroke_width=width, start=start, end=end, text=text)


def font_size(mark: Callout) -> int:
    """Text's formula, which the callout shares."""
    return max(12, round(mark.stroke_width * 3))


def drawn_font(mark: Callout) -> QFontMetricsF:
    """The metrics of the font the mark draws with, worked out here rather
    than borrowed from it: CI's Ubuntu has only DejaVu Sans."""
    font = QFont()
    font.setPixelSize(font_size(mark))
    return QFontMetricsF(font)


class TestPointThenPlace:
    # Release points, one each way, each mostly along one axis.
    DRAGS = {
        "left": QPointF(300, 230),    # tip up-left and mostly left
        "right": QPointF(100, 170),   # tip to the right
        "top": QPointF(230, 320),     # tip above
        "bottom": QPointF(170, 80),   # tip below
    }

    @pytest.mark.parametrize("facing", DRAGS)
    def test_the_tails_tip_is_the_press_point(self, facing):
        mark = callout(self.DRAGS[facing], "words")

        assert mark.tail()[0] == TIP

    @pytest.mark.parametrize("facing", DRAGS)
    def test_the_larger_distance_decides_the_edge_facing_the_tip(self, facing):
        assert callout(self.DRAGS[facing]).facing() == facing

    def test_mostly_left_puts_the_left_edge_centred_on_the_release_point(self):
        end = self.DRAGS["left"]
        body = callout(end, "Hello").body_rect()

        assert body.left() == pytest.approx(end.x())
        assert body.center().y() == pytest.approx(end.y())
        assert body.right() > end.x()

    def test_a_tip_to_the_right_puts_the_right_edge_there(self):
        end = self.DRAGS["right"]
        body = callout(end, "Hello").body_rect()

        assert body.right() == pytest.approx(end.x())
        assert body.center().y() == pytest.approx(end.y())

    def test_a_tip_above_puts_the_top_edge_there(self):
        end = self.DRAGS["top"]
        body = callout(end, "Hello").body_rect()

        assert body.top() == pytest.approx(end.y())
        assert body.center().x() == pytest.approx(end.x())

    def test_a_tip_below_puts_the_bottom_edge_there(self):
        end = self.DRAGS["bottom"]
        body = callout(end, "Hello").body_rect()

        assert body.bottom() == pytest.approx(end.y())
        assert body.center().x() == pytest.approx(end.x())

    @pytest.mark.parametrize("facing", DRAGS)
    def test_the_tip_is_outside_the_body(self, facing):
        assert not callout(self.DRAGS[facing], "Hi").body_rect().contains(TIP)

    def test_the_tail_reaches_any_length(self):
        far = callout(QPointF(900, 260), "Far")

        assert far.tail()[0] == TIP
        assert far.tail()[1].x() >= 900

    def test_a_click_places_a_body_with_no_tail_at_that_point(self):
        mark = callout(TIP + QPointF(3, 2), "Hi")

        assert mark.facing() is None
        assert mark.tail() is None
        assert mark.body_rect().topLeft() == TIP

    def test_just_short_of_eight_pixels_is_still_a_click(self):
        assert callout(TIP + QPointF(7.9, 0)).tail() is None
        assert callout(TIP + QPointF(8, 0)).tail() is not None


class TestBodyFitsItsWords:
    def test_an_empty_body_is_one_line_tall(self):
        mark = callout(QPointF(300, 230))
        metrics = drawn_font(mark)

        assert mark.body_rect().height() == pytest.approx(
            metrics.height() + 2 * Metric.TEXT_LABEL_PAD_V
        )

    def test_it_wraps_at_twenty_times_the_font_size_and_grows_downward(self):
        words = " ".join(["callout"] * 40)
        short = callout(QPointF(300, 230), "callout")
        long = callout(QPointF(300, 230), words)
        metrics = drawn_font(long)
        expected = wrap_text(words, metrics, 20 * font_size(long))

        lines = long.wrapped_lines()

        assert lines == expected and len(lines) > 1
        assert long.body_rect().top() == pytest.approx(short.body_rect().top())
        assert long.body_rect().height() == pytest.approx(
            len(lines) * metrics.height() + 2 * Metric.TEXT_LABEL_PAD_V
        )

    def test_every_line_fits_inside_the_body(self):
        mark = callout(QPointF(300, 230), " ".join(["word"] * 60) + " " + "x" * 200)
        metrics = drawn_font(mark)
        text = mark.text_rect()

        for line in mark.wrapped_lines():
            assert metrics.horizontalAdvance(line) <= text.width() + 0.01
        assert metrics.horizontalAdvance(mark.wrapped_lines()[0]) <= 20 * font_size(mark) + 0.01

    def test_no_word_or_letter_is_lost_by_wrapping(self):
        words = "a " + "y" * 120 + " short words then more"
        mark = callout(QPointF(300, 230), words)

        assert "".join(mark.wrapped_lines()).replace(" ", "") == words.replace(" ", "")

    def test_a_tip_below_grows_the_body_upward_off_the_tip(self):
        end = QPointF(170, 80)
        mark = callout(end, " ".join(["callout"] * 40))

        assert mark.body_rect().bottom() == pytest.approx(end.y())

    def test_a_bigger_size_makes_bigger_words(self):
        small = callout(QPointF(300, 230), "Hi", width=4)
        big = callout(QPointF(300, 230), "Hi", width=10)

        assert big.body_rect().height() > small.body_rect().height()


class TestLooksLikeATextLabel:
    def test_the_body_is_the_labels_background(self):
        mark = callout(QPointF(60, 60), "", start=QPointF(10, 10))
        result = render(make_image(size=(200, 200)), [mark])

        middle = mark.body_rect().center().toPoint()
        expected = QColor(Color.TEXT_LABEL_BG)
        alpha = Color.TEXT_LABEL_BG_ALPHA
        painted = result.pixelColor(middle)
        white = QColor(BACKGROUND)
        assert painted.red() == pytest.approx(
            expected.red() * alpha + white.red() * (1 - alpha), abs=2
        )

    def test_the_tail_is_filled_like_the_body(self):
        mark = callout(QPointF(120, 40), "", start=QPointF(20, 40))
        result = render(make_image(size=(250, 100)), [mark])

        in_tail = QPointF(100, 40).toPoint()
        in_body = mark.body_rect().center().toPoint()
        assert result.pixelColor(in_tail) == result.pixelColor(in_body)

    def test_the_words_are_in_the_marks_colour(self):
        mark = callout(QPointF(60, 40), "Hi", start=QPointF(10, 40), width=8)
        result = render(make_image(size=(250, 120)), [mark])

        rect = mark.text_rect().toRect()
        painted = [result.pixelColor(x, y) for x in range(rect.left(), rect.right())
                   for y in range(rect.top(), rect.bottom())]
        assert any(p.red() > 200 and p.green() < 60 for p in painted)


class TestHitting:
    def test_the_whole_body_is_a_hit(self):
        mark = callout(QPointF(300, 230), "Hello")

        assert mark.hit_test(mark.body_rect().center())

    def test_the_tail_is_a_hit(self):
        mark = callout(QPointF(300, 230), "Hello")

        assert mark.hit_test(QPointF(250, 215))

    def test_well_clear_is_a_miss(self):
        assert not callout(QPointF(300, 230), "Hello").hit_test(QPointF(50, 400))


class TestCaret:
    def test_the_caret_follows_the_words_onto_a_wrapped_line(self):
        mark = callout(QPointF(300, 230), " ".join(["callout"] * 40))
        metrics = drawn_font(mark)

        caret = mark.caret_line(len(mark.text))

        rows = len(mark.wrapped_lines())
        assert caret.p1().y() == pytest.approx(mark.text_rect().top() + (rows - 1) * metrics.height())
        assert mark.body_rect().contains(caret.p2() - QPointF(0, 0.5))

    def test_an_empty_bodys_caret_is_inside_it(self):
        mark = callout(QPointF(300, 230))

        assert mark.body_rect().contains(mark.caret_line(0).p1())

    def test_a_selection_covers_a_rect_per_line(self):
        mark = callout(QPointF(300, 230), " ".join(["callout"] * 40))

        assert len(mark.selection_rects(0, len(mark.text))) == len(mark.wrapped_lines())


class TestScale:
    def test_lines_break_where_the_screen_broke_them_at_any_scale(self):
        mark = callout(QPointF(300, 230), " ".join(["callout"] * 40))
        bigger = Callout(
            colour=RED, stroke_width=4, start=TIP * 1.5, end=QPointF(450, 345),
            text=mark.text, length_scale=1.5,
        )

        assert bigger.wrapped_lines() == mark.wrapped_lines()
        assert bigger.body_rect().size().width() == pytest.approx(
            mark.body_rect().width() * 1.5, rel=0.08
        )
