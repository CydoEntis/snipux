"""Labels, callouts and step badges."""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor, QFontMetrics, QFontMetricsF
from PyQt6.QtWidgets import QApplication

from snipux import shapes
from snipux.design.tokens import Color, Font, Metric
from snipux.shapes import Callout, Rectangle, StepMarker, Text, next_step_number, render
from tests.shapes_support import BACKGROUND, RED, make_image


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PyQt6 needs a live QApplication before any QImage/QPainter work, even
    # offscreen, matching the convention in test_editor.py/test_overlay.py.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestTextRendering:
    def test_empty_text_is_a_no_op(self):
        base = make_image()

        result = render(base, [Text(colour=RED, stroke_width=4, point=QPointF(10, 50), text="")])

        assert result == base

    def test_font_size_uses_the_tokens_formula(self):
        # max(TEXT_FONT_SIZE_MIN, stroke_width * TEXT_FONT_SIZE_FACTOR), per
        # docs/design/overlay-redesign.md's "Drawing": "Font size max(12,
        # stroke x 3)" -- this is a different floor/factor than the
        # pre-redesign shared helper StepMarker also used to use.
        floored = Text(colour=RED, stroke_width=1, point=QPointF(0, 0), text="X")
        scaled = Text(colour=RED, stroke_width=10, point=QPointF(0, 0), text="X")

        assert floored._font().pixelSize() == Text.TEXT_FONT_SIZE_MIN
        assert scaled._font().pixelSize() == round(10 * Text.TEXT_FONT_SIZE_FACTOR)

    def test_stroke_width_changes_rendered_glyph_size(self):
        # Regression test for the "setFont was never called" bug PLAN.md
        # flags: without painter.setFont(font), drawText silently uses the
        # painter's default font and every Text renders at one fixed size
        # regardless of stroke width, with no exception to mark the mistake.
        thin = Text(colour=RED, stroke_width=2, point=QPointF(0, 0), text="X")
        thick = Text(colour=RED, stroke_width=20, point=QPointF(0, 0), text="X")

        thin_metrics = QFontMetrics(thin._font())
        thick_metrics = QFontMetrics(thick._font())

        assert thick_metrics.horizontalAdvance("X") > thin_metrics.horizontalAdvance("X")

    def test_draws_the_glyph_inside_the_chip_in_the_shapes_colour(self):
        # `point` is the chip's top-left corner (image-pixel space), not a
        # text baseline -- the pre-redesign version of this class drew
        # straight onto `point`, with no background chip at all.
        base = make_image()
        point = QPointF(10, 10)
        text = Text(colour=RED, stroke_width=20, point=point, text="X")

        result = render(base, [text])

        metrics = QFontMetricsF(text._font())
        pad_h = Metric.TEXT_LABEL_PAD_H
        pad_v = Metric.TEXT_LABEL_PAD_V
        xs = range(int(point.x() + pad_h), int(point.x() + pad_h + metrics.horizontalAdvance("X")))
        ys = range(int(point.y() + pad_v), int(point.y() + pad_v + metrics.height()))
        painted = [result.pixelColor(x, y) for x in xs for y in ys]

        assert any(p == RED for p in painted)

    def test_chip_background_matches_tokens_colour_and_alpha(self):
        base = make_image(fill_color=BACKGROUND)
        point = QPointF(10, 10)
        text = Text(colour=RED, stroke_width=4, point=point, text="Hello")

        result = render(base, [text])

        # A couple of pixels in from the top-left corner: inside the
        # rounded corner's own arc (TEXT_LABEL_RADIUS=5) but well short of
        # the padding (TEXT_LABEL_PAD_H/_V) that keeps the glyph itself
        # away from this pixel -- chip fill only, no ring, no text.
        probe = result.pixelColor(int(point.x()) + 3, int(point.y()) + 3)
        assert probe != QColor(BACKGROUND)

        background = QColor(Color.TEXT_LABEL_BG)
        alpha = Color.TEXT_LABEL_BG_ALPHA
        expected_green = round(background.green() * alpha + 255 * (1 - alpha))
        assert probe.green() == pytest.approx(expected_green, abs=5)

    def test_chip_corners_are_rounded(self):
        base = make_image()
        point = QPointF(10, 10)
        text = Text(colour=RED, stroke_width=4, point=point, text="Hello")
        metrics = QFontMetricsF(text._font())
        chip_width = metrics.horizontalAdvance("Hello") + Metric.TEXT_LABEL_PAD_H * 2

        result = render(base, [text])

        # The exact top-left corner sits outside TEXT_LABEL_RADIUS's arc and
        # stays untouched background; a point on the flat top edge, well
        # clear of either corner, is fully covered chip fill.
        corner = result.pixelColor(int(point.x()), int(point.y()))
        edge = result.pixelColor(int(point.x() + chip_width / 2), int(point.y()))

        assert corner == QColor(BACKGROUND)
        assert edge != QColor(BACKGROUND)


class TestStepMarkerRendering:
    def test_renders_a_filled_badge(self):
        base = make_image()
        marker = StepMarker(colour=RED, stroke_width=4, point=QPointF(50, 50))

        result = render(base, [marker])

        # Off centre: see the note in TestRender above -- the number sits in
        # the middle of the badge and is font-dependent.
        assert result.pixelColor(57, 50) == RED
        assert result.pixelColor(50, 50) != QColor(BACKGROUND)  # badge covers it

    def test_diameter_is_fixed_regardless_of_stroke_width(self):
        # STEP_D is a constant in the design, unlike every drawing tool --
        # a thin and a thick stroke must produce the exact same badge size.
        thin = StepMarker(colour=RED, stroke_width=1, point=QPointF(50, 50))
        thick = StepMarker(colour=RED, stroke_width=20, point=QPointF(50, 50))

        thin_result = render(make_image(), [thin])
        thick_result = render(make_image(), [thick])

        radius = Metric.STEP_D / 2
        inside = (50 + round(radius) - 2, 50)
        # Clear of the shadow's own spread too (see
        # test_has_a_soft_drop_shadow_below_the_badge), not just the fill.
        outside = (50 + round(radius) + 8, 50)

        assert thin_result.pixelColor(*inside) != QColor(BACKGROUND)
        assert thick_result.pixelColor(*inside) != QColor(BACKGROUND)
        assert thin_result.pixelColor(*outside) == QColor(BACKGROUND)
        assert thick_result.pixelColor(*outside) == QColor(BACKGROUND)

    def test_has_a_ring_distinct_from_the_fill(self):
        base = make_image()
        marker = StepMarker(colour=RED, stroke_width=4, point=QPointF(50, 50))

        result = render(base, [marker])

        radius = Metric.STEP_D / 2
        # Right at the circle's own edge (the ring straddles it) versus
        # solidly inside the fill -- the ring's white must show through
        # distinctly from the plain ink-coloured interior.
        ring_pixel = result.pixelColor(50 + round(radius) - 1, 50)
        fill_pixel = result.pixelColor(50, 50)

        assert ring_pixel != fill_pixel

    def test_has_a_soft_drop_shadow_below_the_badge(self):
        base = make_image()
        marker = StepMarker(colour=RED, stroke_width=4, point=QPointF(50, 50))

        result = render(base, [marker])

        radius = Metric.STEP_D / 2
        # Below the badge, outside the ring, is within the shadow's own
        # offset+spread reach -- must be darkened relative to untouched
        # background. The mirrored point above stays untouched, proving the
        # shadow is offset downward rather than a uniform halo around it.
        below = result.pixelColor(50, 50 + round(radius) + 2)
        above = result.pixelColor(50, 50 - round(radius) - 8)

        assert below != QColor(BACKGROUND)
        assert above == QColor(BACKGROUND)

    def test_badge_text_colour_and_font_come_from_tokens(self):
        assert StepMarker.BADGE_TEXT_COLOUR == QColor(Color.ACCENT_FG)

        marker = StepMarker(colour=RED, stroke_width=1, point=QPointF(0, 0))
        font = marker._font()
        size, weight = Font.STEP_BADGE

        assert font.pixelSize() == round(size)
        assert font.weight() == weight

    def test_font_size_is_fixed_regardless_of_stroke_width(self):
        # Unlike Text, the badge numeral doesn't derive its size from
        # stroke_width at all -- it's a fixed tokens.Font.STEP_BADGE size.
        thin = StepMarker(colour=RED, stroke_width=1, point=QPointF(0, 0))
        thick = StepMarker(colour=RED, stroke_width=20, point=QPointF(0, 0))

        assert thin._font().pixelSize() == thick._font().pixelSize()


class TestStepMarkerNumbering:
    def test_next_step_number_starts_at_one(self):
        assert next_step_number([]) == 1

    def test_next_step_number_counts_only_step_markers(self):
        shapes = [
            StepMarker(colour=RED, stroke_width=4, point=QPointF(10, 10), number=1),
            Rectangle(colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(5, 5)),
            StepMarker(colour=RED, stroke_width=4, point=QPointF(30, 30), number=2),
        ]

        assert next_step_number(shapes) == 3

    def test_render_does_not_mutate_stored_numbers(self):
        base = make_image()
        markers = [
            StepMarker(colour=RED, stroke_width=4, point=QPointF(10, 10), number=1),
            StepMarker(colour=RED, stroke_width=4, point=QPointF(30, 30), number=2),
            StepMarker(colour=RED, stroke_width=4, point=QPointF(50, 50), number=3),
        ]

        render(base, markers)

        assert [marker.number for marker in markers] == [1, 2, 3]

    def test_does_not_renumber_after_an_earlier_marker_is_removed(self):
        # Per docs/design/overlay-redesign.md's "Drawing": numbering is
        # count(existing steps) + 1 at creation, and deliberately does not
        # renumber after a delete -- matches the prototype.
        base = make_image()
        markers = [
            StepMarker(colour=RED, stroke_width=4, point=QPointF(10, 10), number=1),
            StepMarker(colour=RED, stroke_width=4, point=QPointF(30, 30), number=2),
            StepMarker(colour=RED, stroke_width=4, point=QPointF(50, 50), number=3),
        ]

        survivors = markers[1:]  # drop the first, as if the user removed it
        render(base, survivors)

        assert [marker.number for marker in survivors] == [2, 3]


class TestCalloutGeometry:
    """`start` is the tail's own tip -- where the drag began -- and the
    body is the drag's bounding rect, pulled in by `TAIL_LENGTH` at
    whichever corner `start` sits on. See `Callout._geometry`.
    """

    def test_body_is_the_drag_inset_by_the_tail_notch(self):
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(110, 90)
        )

        body = callout.body_rect()

        assert body == QRectF(QPointF(10 + Callout.TAIL_LENGTH, 10 + Callout.TAIL_LENGTH),
                               QPointF(110, 90))

    def test_tail_tip_is_where_the_drag_began_not_where_it_ended(self):
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(110, 90)
        )

        _body, tail = callout._geometry()

        assert tail[0] == QPointF(10, 10)

    def test_body_follows_whichever_corner_start_dragged_from(self):
        # Dragged from the bottom-right this time: the notch -- and the
        # tail -- move to that corner instead.
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(110, 90), end=QPointF(10, 10)
        )

        body = callout.body_rect()

        assert body == QRectF(QPointF(10, 10),
                               QPointF(110 - Callout.TAIL_LENGTH, 90 - Callout.TAIL_LENGTH))

    def test_a_zero_width_drag_leaves_no_room_for_a_tail(self):
        # Below DROP_THRESHOLD this never reaches finalize_mark, but
        # _geometry itself must not produce a negative notch, or divide by
        # zero, for a drag with no width to inset a corner from.
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(10, 90)
        )

        body, tail = callout._geometry()

        assert body.width() == 0
        assert tail is None


class TestCalloutRendering:
    def test_body_outline_is_painted_and_its_interior_is_not(self):
        base = make_image(size=(200, 200))
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(110, 90)
        )

        result = render(base, [callout])

        body = callout.body_rect()
        assert result.pixelColor(round(body.left()), round(body.center().y())) == RED
        assert result.pixelColor(
            round(body.center().x()), round(body.center().y())
        ) == QColor(BACKGROUND)

    def test_the_tail_is_painted_from_its_tip_to_the_body(self):
        base = make_image(size=(200, 200))
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(110, 90)
        )

        result = render(base, [callout])

        _body, tail = callout._geometry()
        tip, base_a = tail[0], tail[1]
        midpoint = QPointF((tip.x() + base_a.x()) / 2, (tip.y() + base_a.y()) / 2)
        assert result.pixelColor(round(midpoint.x()), round(midpoint.y())).green() < 128

    def test_text_paints_inside_the_body_in_the_marks_colour(self):
        base = make_image(size=(200, 200))
        callout = Callout(
            colour=RED, stroke_width=6, start=QPointF(10, 10), end=QPointF(150, 100),
            text="Hi",
        )

        result = render(base, [callout])

        rect = callout._text_rect(callout.body_rect())
        metrics = QFontMetricsF(callout._font())
        xs = range(int(rect.left()), int(rect.left() + metrics.horizontalAdvance("Hi")) + 1)
        ys = range(int(rect.top()), int(rect.top() + metrics.height()) + 1)
        painted = [result.pixelColor(x, y) for x in xs for y in ys]

        assert any(p == RED for p in painted)

    def test_empty_text_paints_no_glyphs(self):
        base = make_image(size=(200, 200))
        with_text = render(base, [Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(150, 100), text="X",
        )])
        without_text = render(base, [Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(150, 100), text="",
        )])

        assert with_text != without_text


class TestCalloutWrapping:
    """The wrap point depends on the font this mark actually draws with --
    worked out from `QFontMetrics` below rather than assumed, per
    CLAUDE.md: CI's Ubuntu runner only has DejaVu Sans, wider than this
    desk's own font, and Windows rasterises text differently again.
    """

    def test_empty_text_wraps_to_no_lines(self):
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(90, 70)
        )

        assert callout.wrapped_lines() == []

    def test_text_narrower_than_the_body_stays_on_one_line(self):
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(300, 200), text="Hi",
        )

        assert callout.wrapped_lines() == ["Hi"]

    def test_long_text_wraps_without_losing_or_reordering_any_word(self):
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(90, 70),
            text="one two three four five six seven eight nine ten",
        )
        metrics = QFontMetricsF(callout._font())
        max_width = callout._text_rect(callout.body_rect()).width()

        lines = callout.wrapped_lines()

        assert len(lines) > 1
        assert " ".join(lines).split() == callout.text.split()
        for line in lines:
            assert metrics.horizontalAdvance(line) <= max_width + 0.5

    def test_a_single_word_wider_than_the_body_gets_its_own_line(self):
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(50, 70),
            text="a supercalifragilisticexpialidocious word",
        )

        lines = callout.wrapped_lines()

        assert "supercalifragilisticexpialidocious" in lines


class TestCalloutHitTest:
    def test_hits_the_body_outline_not_its_interior(self):
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(110, 90)
        )
        body = callout.body_rect()

        assert callout.hit_test(QPointF(body.left(), body.center().y())) is True
        assert callout.hit_test(body.center()) is False

    def test_hits_the_tail(self):
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(110, 90)
        )
        _body, tail = callout._geometry()
        tip, base_a = tail[0], tail[1]
        midpoint = QPointF((tip.x() + base_a.x()) / 2, (tip.y() + base_a.y()) / 2)

        assert callout.hit_test(midpoint) is True

    def test_misses_well_clear_of_the_mark(self):
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(110, 90)
        )

        assert callout.hit_test(QPointF(500, 500)) is False

    def test_filled_callout_counts_its_interior_as_a_hit(self):
        callout = Callout(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(110, 90),
            fill="filled",
        )
        body = callout.body_rect()

        assert callout.hit_test(body.center()) is True
