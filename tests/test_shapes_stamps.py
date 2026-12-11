"""Stamps: symbols drawn from paths, and word badges."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QPointF, QRect, QRectF
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from snipux import markedit
from snipux.design import tokens
from snipux.marks import begin_stroke, extend_stroke
from snipux.shapes import Stamp, finalize_mark, render, transformed
from tests.shapes_support import RED, make_image

SYMBOLS = [kind for kind, _label in tokens.STAMP_SYMBOLS]
BADGES = [kind for kind, _label in tokens.STAMP_BADGES]


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def _stamp(kind, start=(20, 20), end=(80, 80), colour=RED) -> Stamp:
    return Stamp(
        colour=QColor(colour), stroke_width=5, start=QPointF(*start), end=QPointF(*end),
        kind=kind,
    )


def _near(colour: QColor, wanted: QColor, slack: int = 40) -> bool:
    return all(
        abs(a - b) <= slack
        for a, b in zip(colour.getRgb()[:3], wanted.getRgb()[:3])
    )


def _where(image, wanted: QColor) -> list[tuple[int, int]]:
    return [
        (x, y)
        for y in range(image.height())
        for x in range(image.width())
        if _near(image.pixelColor(x, y), wanted)
    ]


def _extent(points) -> QRect:
    xs = [x for x, _y in points]
    ys = [y for _x, y in points]
    return QRect(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)


class TestEveryStampPaints:
    @pytest.mark.parametrize("kind", tokens.STAMP_KINDS)
    def test_it_paints_its_colour_inside_its_box_and_nowhere_else(self, kind):
        # Grey under it, so the white or black outline shows as well.
        image = render(make_image((120, 120), QColor("#808080")), [_stamp(kind)])

        red = _where(image, RED)

        assert len(red) > 300, f"{kind} painted almost nothing"
        assert QRect(19, 19, 63, 63).contains(_extent(red))

    @pytest.mark.parametrize("kind", tokens.STAMP_KINDS)
    def test_its_outline_stands_out_from_its_fill(self, kind):
        # Red is dark enough for a white outline; on grey that white is
        # what keeps the stamp's edge from melting into what is under it.
        image = render(make_image((120, 120), QColor("#808080")), [_stamp(kind)])

        assert len(_where(image, QColor("#ffffff"))) > 20

    def test_a_light_fill_gets_a_dark_outline(self):
        image = render(make_image((120, 120), QColor("#808080")), [_stamp("star", colour="#ffff00")])

        assert len(_where(image, QColor("#141414"))) > 20

    @pytest.mark.parametrize("kind", SYMBOLS)
    def test_a_symbol_is_never_stretched(self, kind):
        # A wide box: the symbol is the square in its middle.
        stamp = _stamp(kind, (0, 20), (200, 60))

        assert stamp.painted_rect() == QRectF(80, 20, 40, 40)

    def test_an_unknown_stamp_is_refused_when_it_is_made(self):
        with pytest.raises(ValueError):
            _stamp("smiley")


class TestClickOrDrag:
    def _drawn(self, kind, start, end):
        shape = begin_stroke(
            "stamp", QPointF(*start), colour=RED, stroke_width=5, stamp=kind
        )
        extend_stroke(shape, QPointF(*end))
        return finalize_mark(shape)

    def test_a_click_places_a_symbol_at_its_default_size_centred_on_the_click(self):
        placed = self._drawn("check", (100, 100), (100, 100))

        side = tokens.Metric.STAMP_SIDE
        box = markedit.bounds(placed)
        assert box.size().width() == pytest.approx(side)
        assert box.size().height() == pytest.approx(side)
        assert box.center() == QPointF(100, 100)

    def test_a_press_that_hardly_moves_is_still_a_click(self):
        placed = self._drawn("star", (100, 100), (102, 101))

        assert markedit.bounds(placed).width() == pytest.approx(tokens.Metric.STAMP_SIDE)

    def test_a_drag_places_it_at_the_dragged_size(self):
        placed = self._drawn("heart", (10, 10), (130, 130))

        assert markedit.bounds(placed) == QRectF(10, 10, 120, 120)

    def test_a_drag_out_of_proportion_fits_its_box_to_what_it_paints(self):
        placed = self._drawn("heart", (10, 10), (210, 70))

        assert markedit.bounds(placed) == QRectF(80, 10, 60, 60)

    def test_a_drag_too_flat_to_show_anything_is_a_click(self):
        placed = self._drawn("check", (100, 100), (300, 102))

        assert markedit.bounds(placed).height() == pytest.approx(tokens.Metric.STAMP_SIDE)

    def test_a_click_places_a_badge_at_its_default_height(self):
        placed = self._drawn("todo", (100, 100), (100, 100))

        box = markedit.bounds(placed)
        assert box.height() == pytest.approx(tokens.Metric.STAMP_BADGE_H)
        assert box.center().x() == pytest.approx(100)
        assert box.width() > box.height()

    def test_shift_drags_a_square(self):
        shape = begin_stroke("stamp", QPointF(10, 10), colour=RED, stroke_width=5)
        extend_stroke(shape, QPointF(90, 40), constrain=True)

        assert markedit.bounds(shape) == QRectF(10, 10, 80, 80)


class TestBadgesAreSizedByTheirWord:
    """The one place a stamp uses a font. Measured off what was painted, so
    the checks hold whatever font this machine has."""

    def _placed(self, kind):
        return finalize_mark(
            begin_stroke("stamp", QPointF(150, 50), colour=RED, stroke_width=5, stamp=kind)
        )

    def test_a_longer_word_is_a_wider_badge(self):
        widths = {kind: markedit.bounds(self._placed(kind)).width() for kind in ("ok", "fixed")}

        assert widths["fixed"] > widths["ok"] + 10

    @pytest.mark.parametrize("kind", BADGES)
    def test_the_word_is_inside_its_pill_with_room_either_side(self, kind):
        badge = self._placed(kind)
        image = render(make_image((300, 100), QColor("#000000")), [badge])
        pill = markedit.bounds(badge)

        # White on red is the word and the thin ring round the pill. Across
        # the middle third of its height, a fifth of it in from each end,
        # it is only the word: every letter crosses that band, and the
        # ring is nearer the ends than that.
        third, fifth = pill.height() / 3, pill.height() / 5
        middle = pill.adjusted(fifth, third, -fifth, -third)
        word = [
            (x, y) for x, y in _where(image, QColor("#ffffff"))
            if middle.contains(QPointF(x, y))
        ]

        assert len(word) > 10
        inked = _extent(word)
        assert inked.left() > pill.left() + pill.height() / 4
        assert inked.right() < pill.right() - pill.height() / 4

    def test_squeezed_narrower_it_shrinks_as_a_whole(self):
        badge = self._placed("fixed")
        box = markedit.bounds(badge)
        narrow = replace(
            badge, end=QPointF(box.left() + box.width() / 2, box.bottom())
        )

        painted = narrow.painted_rect()

        assert painted.width() == pytest.approx(box.width() / 2)
        assert painted.height() == pytest.approx(box.height() / 2)


class TestEditingAStamp:
    def test_it_has_a_box_of_handles(self):
        assert set(markedit.handles(_stamp("check"))) == {
            "nw", "n", "ne", "e", "se", "s", "sw", "w",
        }

    def test_a_corner_handle_resizes_it(self):
        resized = markedit.resized(_stamp("check"), "se", QPointF(120, 120))

        assert resized.painted_rect() == QRectF(20, 20, 100, 100)

    def test_it_moves(self):
        moved = markedit.moved(_stamp("star"), QPointF(5, -5))

        assert moved.painted_rect() == QRectF(25, 15, 60, 60)

    def test_restyling_recolours_it_and_keeps_what_it_is(self):
        stamp = _stamp("warning")
        style = replace(markedit.style_of(stamp), colour="#00ff00")

        restyled = markedit.styled(stamp, style)

        assert restyled.colour == QColor("#00ff00") and restyled.kind == "warning"
        assert markedit.tool_of(stamp) == "stamp"

    def test_it_is_hit_anywhere_on_it_and_not_beside_it(self):
        stamp = _stamp("check")

        assert stamp.hit_test(QPointF(50, 50))
        assert not stamp.hit_test(QPointF(100, 50))

    def test_a_larger_export_scales_it_with_its_points(self):
        # As `render_selection` moves a mark drawn on a 1.5x monitor.
        scaled = transformed(
            _stamp("fixed"), lambda point: point * 1.5, length_scale=1.5
        )

        # Near enough: its type is a whole number of pixels at either size.
        assert scaled.painted_rect().height() == pytest.approx(
            _stamp("fixed").painted_rect().height() * 1.5, rel=0.03
        )
