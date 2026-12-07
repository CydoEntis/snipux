"""What every mark carries, and the order marks are flattened in."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from snipux.shapes import (
    Arrow,
    Blur,
    Crop,
    Ellipse,
    Highlighter,
    Line,
    Pen,
    Pixelate,
    Rectangle,
    Shape,
    StepMarker,
    Text,
    render,
)
from tests.shapes_support import BLUE, RED, make_image


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PySide6 needs a live QApplication before any QImage/QPainter work, even
    # offscreen, matching the convention in test_editor.py/test_overlay.py.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestShapeFields:
    def test_pen_stores_colour_and_stroke_width(self):
        shape = Pen(colour=RED, stroke_width=4, points=[QPointF(0, 0)])
        assert shape.colour == RED
        assert shape.stroke_width == 4

    def test_highlighter_stores_colour_and_stroke_width(self):
        shape = Highlighter(colour=RED, stroke_width=8, points=[QPointF(0, 0)])
        assert shape.colour == RED
        assert shape.stroke_width == 8

    def test_arrow_stores_colour_and_stroke_width(self):
        shape = Arrow(
            colour=RED, stroke_width=2, start=QPointF(0, 0), end=QPointF(10, 10)
        )
        assert shape.colour == RED
        assert shape.stroke_width == 2

    def test_line_stores_colour_and_stroke_width(self):
        shape = Line(
            colour=RED, stroke_width=2, start=QPointF(0, 0), end=QPointF(10, 10)
        )
        assert shape.colour == RED
        assert shape.stroke_width == 2

    def test_rectangle_stores_colour_and_stroke_width(self):
        shape = Rectangle(
            colour=RED, stroke_width=2, start=QPointF(0, 0), end=QPointF(10, 10)
        )
        assert shape.colour == RED
        assert shape.stroke_width == 2

    def test_ellipse_stores_colour_and_stroke_width(self):
        shape = Ellipse(
            colour=RED, stroke_width=2, start=QPointF(0, 0), end=QPointF(10, 10)
        )
        assert shape.colour == RED
        assert shape.stroke_width == 2

    def test_text_stores_colour_stroke_width_and_text(self):
        shape = Text(
            colour=RED, stroke_width=3, point=QPointF(5, 5), text="hello"
        )
        assert shape.colour == RED
        assert shape.stroke_width == 3
        assert shape.text == "hello"

    def test_step_marker_stores_colour_and_stroke_width(self):
        shape = StepMarker(colour=RED, stroke_width=3, point=QPointF(5, 5))
        assert shape.colour == RED
        assert shape.stroke_width == 3
        assert shape.number == 0  # not meaningful until assigned by next_step_number()


class TestRender:
    def test_does_not_mutate_base_image(self):
        base = make_image()
        original = QImage(base)  # separate copy to compare against after render()
        shape = Rectangle(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(50, 50)
        )

        render(base, [shape])

        assert base == original

    def test_returns_a_new_image_with_the_shape_painted(self):
        base = make_image()
        shape = Rectangle(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(50, 50)
        )

        result = render(base, [shape])

        assert result.pixelColor(10, 30) == RED  # left border

    def test_draws_multiple_shapes_in_list_order(self):
        base = make_image()
        # Stroke well clear of the image edge and thick enough that its
        # centerline pixel is fully covered, not antialiased against the
        # background — a clean "which colour is on top" comparison.
        first = Rectangle(
            colour=RED, stroke_width=6, start=QPointF(10, 10), end=QPointF(70, 70)
        )
        second = Rectangle(
            colour=BLUE, stroke_width=6, start=QPointF(10, 10), end=QPointF(70, 70)
        )

        result = render(base, [first, second])

        # Same rect drawn twice: the later shape in the list wins at the
        # overlapping border pixel, proving draw order is respected.
        assert result.pixelColor(10, 40) == BLUE

    def test_draws_text_and_step_marker_in_list_order(self):
        base = make_image()
        text = Text(colour=RED, stroke_width=4, point=QPointF(10, 50), text="hi")
        marker = StepMarker(colour=BLUE, stroke_width=4, point=QPointF(50, 50))

        result = render(base, [text, marker])

        # Sampled 7px off centre, not at it: the badge's own number is drawn
        # across the middle, so the centre pixel is whatever colour that
        # glyph happens to be in the font this machine has. CI paints a
        # digit wide enough to cover the centre; this machine does not.
        # 7px is inside the fill (radius 13, less the 2px ring) and clear of
        # any digit.
        assert result.pixelColor(57, 50) == BLUE  # badge fill
        assert result != base


class TestShapeHitTest:
    """SNX-38: each shape's own answer to "does this point land on me,"
    which OverlayWindow's eraser (erase_at, overlay) uses to pick the
    topmost mark under a click. Shape is coordinate-space agnostic (see
    the module docstring), so these points aren't asserted to be any
    particular image/window space -- just whichever space a given test's
    shape happens to use.
    """

    def test_pen_with_fewer_than_two_points_is_never_hit(self):
        # No segment exists yet to hit-test against -- a bare click, not a
        # drag, never reaches a second mouseMoveEvent to append one.
        pen = Pen(colour=RED, stroke_width=4, points=[QPointF(10, 10)])

        assert pen.hit_test(QPointF(10, 10)) is False

    def test_pen_hits_along_its_polyline(self):
        pen = Pen(
            colour=RED, stroke_width=4,
            points=[QPointF(0, 0), QPointF(50, 0), QPointF(50, 50)],
        )

        assert pen.hit_test(QPointF(25, 0)) is True  # midpoint of the first segment
        assert pen.hit_test(QPointF(50, 25)) is True  # midpoint of the second segment
        assert pen.hit_test(QPointF(200, 200)) is False

    def test_highlighter_hit_test_uses_its_own_widened_stroke(self):
        # Highlighter widens its painted stroke to stroke_width x
        # HIGHLIGHT_MULT (its own _pen() override) -- a point that misses a
        # same-stroke-width Pen must still hit an identically-placed
        # Highlighter, since _stroke_hit_test reads the width from _pen()
        # rather than stroke_width directly.
        points = [QPointF(0, 0), QPointF(100, 0)]
        pen = Pen(colour=RED, stroke_width=2, points=list(points))
        highlighter = Highlighter(colour=RED, stroke_width=2, points=list(points))
        off_line_point = QPointF(50, 6)  # 6px above the shared line

        assert pen.hit_test(off_line_point) is False
        assert highlighter.hit_test(off_line_point) is True

    def test_thin_line_still_hits_within_the_tolerance(self):
        # AC: "a hit test on a stroked shape allows for the stroke width,
        # so a click on a thin line still hits it" -- a 1px-wide line's
        # actual painted width alone (0.5px either side) would never catch
        # an ordinary click; HIT_TOLERANCE is what makes it clickable.
        line = Line(colour=RED, stroke_width=1, start=QPointF(0, 20), end=QPointF(100, 20))

        assert line.hit_test(QPointF(50, 20)) is True  # dead centre
        assert line.hit_test(QPointF(50, 22)) is True  # 2px off, within tolerance
        assert line.hit_test(QPointF(50, 60)) is False  # well clear of the line

    def test_arrow_hits_along_its_shaft(self):
        arrow = Arrow(colour=RED, stroke_width=3, start=QPointF(0, 0), end=QPointF(100, 0))

        assert arrow.hit_test(QPointF(50, 0)) is True
        assert arrow.hit_test(QPointF(50, 60)) is False

    def test_rectangle_hits_its_border_not_its_interior(self):
        rect = Rectangle(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(60, 60))

        assert rect.hit_test(QPointF(10, 35)) is True  # left border
        assert rect.hit_test(QPointF(35, 35)) is False  # empty interior: not a hit
        assert rect.hit_test(QPointF(200, 200)) is False

    def test_ellipse_hits_its_border_not_its_interior(self):
        ellipse = Ellipse(colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(100, 60))

        assert ellipse.hit_test(QPointF(50, 0)) is True  # top of the ellipse's border
        assert ellipse.hit_test(QPointF(50, 30)) is False  # centre: empty interior

    def test_line_hits_along_its_own_length(self):
        line = Line(colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(100, 0))

        assert line.hit_test(QPointF(50, 0)) is True  # midpoint
        assert line.hit_test(QPointF(50, 20)) is False  # well off the line

    def test_crop_hits_its_border_not_its_interior(self):
        # SNX-64: Crop gained its own hit_test override when it was
        # restored as a committable mark in overlay, mirroring
        # Rectangle's identical "stroked outline only" reasoning above --
        # unlike the base-class fallback it relied on before, exercised by
        # test_unrecognised_shape_is_never_hit below.
        crop = Crop(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(60, 60))

        assert crop.hit_test(QPointF(10, 35)) is True  # left border
        assert crop.hit_test(QPointF(35, 35)) is False  # empty interior: not a hit

    def test_blur_and_pixelate_hit_their_whole_filled_rect(self):
        blur = Blur(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(60, 60))
        pixelate = Pixelate(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(60, 60)
        )

        for shape in (blur, pixelate):
            # Interior counts here, unlike a stroke-only shape: the whole
            # patch is visibly "the annotation."
            assert shape.hit_test(QPointF(35, 35)) is True
            assert shape.hit_test(QPointF(200, 200)) is False

    def test_step_marker_hits_within_its_radius(self):
        marker = StepMarker(colour=RED, stroke_width=4, point=QPointF(50, 50), number=1)

        assert marker.hit_test(QPointF(50, 50)) is True  # centre
        assert marker.hit_test(QPointF(50 + StepMarker.RADIUS - 1, 50)) is True  # just inside
        assert marker.hit_test(QPointF(200, 200)) is False

    def test_text_hits_near_its_anchor_point(self):
        text = Text(colour=RED, stroke_width=4, point=QPointF(50, 50), text="hi")

        assert text.hit_test(QPointF(50, 50)) is True
        assert text.hit_test(QPointF(500, 500)) is False

    def test_unrecognised_shape_is_never_hit(self):
        # Every concrete Shape shipped here now overrides hit_test (Crop
        # gained its own in SNX-64, the last one that hadn't), so the base
        # class's own safe default -- "a shape type without an override is
        # simply never a hit, even for a point squarely inside its
        # geometry" -- needs a throwaway subclass to exercise directly.
        @dataclass
        class _UnhandledShape(Shape):
            start: QPointF = field(default_factory=QPointF)
            end: QPointF = field(default_factory=QPointF)

            def draw(self, painter):
                pass

        shape = _UnhandledShape(colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(100, 100))

        assert shape.hit_test(QPointF(50, 50)) is False

    def test_a_dashed_line_is_hit_in_its_gaps(self):
        # The eraser aims at the line, not at its ink: a click between two
        # dashes still takes it.
        line = Line(
            colour=RED, stroke_width=2, start=QPointF(10, 50), end=QPointF(190, 50), dash="dashed"
        )

        assert line.hit_test(QPointF(22, 50)) is True  # 10 + a 9px dash: inside the first gap

    @pytest.mark.parametrize("shape_class", [Rectangle, Ellipse])
    def test_only_a_filled_shape_counts_its_interior_as_a_hit(self, shape_class):
        # `filled` hides what is under it, so its interior is the mark.
        # `both`'s faint tint does not, and keeps the outline-only rule.
        corners = dict(start=QPointF(10, 10), end=QPointF(90, 90))
        centre = QPointF(50, 50)

        assert shape_class(colour=RED, stroke_width=4, fill="filled", **corners).hit_test(centre) is True
        assert shape_class(colour=RED, stroke_width=4, fill="both", **corners).hit_test(centre) is False
        assert shape_class(colour=RED, stroke_width=4, **corners).hit_test(centre) is False


class TestRenderNeverLeavesAPainterOpen:
    """CLAUDE.md's one Qt rule, and the one that has already cost a bug: a
    pixmap read while a painter is still active is not guaranteed to show
    what was painted. `render()` rebinds its painter several times and had
    no try/finally, so a shape raising out of draw() left one open on the
    image the caller then reads.
    """

    def _base(self):
        image = QImage(40, 30, QImage.Format.Format_RGB32)
        image.fill(0xFF202020)
        return image

    def test_a_raising_shape_does_not_leave_the_painter_active(self):
        @dataclass
        class Exploding(Shape):
            def draw(self, painter):
                raise RuntimeError("boom")

            def hit_test(self, point):
                return False

        base = self._base()
        with pytest.raises(RuntimeError):
            render(base, [Exploding(colour=QColor("#ffffff"), stroke_width=1.0)])

        # The proof: a fresh painter can claim the image. Qt refuses a
        # second painter on a device that already has an active one.
        probe = QPainter()
        assert probe.begin(base), "a painter was left open on the image"
        probe.end()

    def test_a_normal_render_still_returns_a_finished_image(self):
        base = self._base()
        pen = Pen(colour=QColor("#ff0000"), stroke_width=3.0,
                  points=[QPointF(2, 2), QPointF(20, 20)])

        out = render(base, [pen])

        probe = QPainter()
        assert probe.begin(out)
        probe.end()
