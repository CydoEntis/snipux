"""Lines, arrows and boxes, their fills and their line styles."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from snipux.design.tokens import DASH_CYCLE
from snipux.shapes.style import fill_opacity
from snipux.shapes import Arrow, Ellipse, Line, Rectangle, render
from snipux.shapes.style import line_pen
from tests.shapes_support import BACKGROUND, RED, TEAL, ink_runs, make_image


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PySide6 needs a live QApplication before any QImage/QPainter work, even
    # offscreen, matching the convention in test_editor.py/test_overlay.py.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestArrowVsLine:
    def test_arrow_has_a_visible_head_line_does_not(self):
        start = QPointF(10, 50)
        end = QPointF(90, 50)
        # Straight shaft runs along y=50; this point sits inside the
        # arrowhead's flare (well above the shaft's own stroke width) but
        # nowhere near the plain line, which never paints anything there.
        probe_x, probe_y = 80, 46

        arrow_image = make_image()
        line_image = make_image()

        arrow_result = render(
            arrow_image, [Arrow(colour=RED, stroke_width=4, start=start, end=end)]
        )
        line_result = render(
            line_image, [Line(colour=RED, stroke_width=4, start=start, end=end)]
        )

        assert arrow_result.pixelColor(probe_x, probe_y) != QColor(BACKGROUND)
        assert line_result.pixelColor(probe_x, probe_y) == QColor(BACKGROUND)


class TestArrowHeadGeometry:
    def test_head_size_scales_with_stroke_width(self):
        start = QPointF(10, 50)
        end = QPointF(90, 50)
        # Inside the thick arrow's head flare, but outside both the thin
        # arrow's (much smaller) head and its hairline shaft.
        probe_x, probe_y = 60, 60

        thin_result = render(
            make_image(), [Arrow(colour=RED, stroke_width=1, start=start, end=end)]
        )
        thick_result = render(
            make_image(), [Arrow(colour=RED, stroke_width=10, start=start, end=end)]
        )

        assert thin_result.pixelColor(probe_x, probe_y) == QColor(BACKGROUND)
        assert thick_result.pixelColor(probe_x, probe_y) != QColor(BACKGROUND)

    def test_shaft_stops_short_and_does_not_poke_through_the_tip(self):
        base = make_image()
        # A thick shaft: if drawn all the way to `end` (rather than
        # stopping short by SHAFT_STOP_FRACTION of the head length), the
        # pen's own round cap would bulge out past the head's own apex --
        # which sits exactly at `end`, an infinitesimal point with no
        # rasterized width of its own.
        arrow = Arrow(colour=RED, stroke_width=10, start=QPointF(10, 50), end=QPointF(90, 50))

        result = render(base, [arrow])

        assert result.pixelColor(93, 50) == QColor(BACKGROUND)


class TestRectangleGeometry:
    # #65 gave rectangles a fill. `outline` is the default, so a rectangle
    # made the way every caller made one before is still unfilled -- and so
    # is one that asks for `outline` by name.
    @pytest.mark.parametrize("style", [{}, {"fill": "outline"}], ids=["default", "outline"])
    def test_is_unfilled(self, style):
        base = make_image()
        rect = Rectangle(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(70, 70), **style
        )

        result = render(base, [rect])

        assert result.pixelColor(40, 40) == QColor(BACKGROUND)  # interior: untouched
        assert result.pixelColor(10, 40) == RED  # the outline is still there

    def test_corners_are_rounded(self):
        base = make_image()
        # A thin stroke, so the rounded arc's own width doesn't eat the
        # margin this assertion depends on.
        rect = Rectangle(
            colour=RED, stroke_width=1, start=QPointF(10, 10), end=QPointF(50, 50)
        )

        result = render(base, [rect])

        # The exact top-left corner sits farther from the rounded arc's
        # centre than the straight edge does from its own path, so a sharp
        # corner would be at least as covered as the edge -- the rounded
        # one leaves it markedly *less* covered instead. Compared via the
        # green channel (RED blended with a white background: 255 where
        # nothing is painted, lower the more opaque red coverage a pixel
        # got) rather than exact equality, since antialiasing at a 1px
        # stroke leaves both pixels partially covered, not binary.
        corner_coverage = result.pixelColor(10, 10).green()
        edge_coverage = result.pixelColor(10, 30).green()
        assert corner_coverage > edge_coverage + 50


class TestFill:
    """#65: rectangles and ellipses outlined, filled or both. The fill is
    always the stroke colour, at `fill_opacity`."""

    CORNERS = dict(start=QPointF(10, 10), end=QPointF(90, 90))

    @pytest.mark.parametrize("fill", ["filled", "both"])
    @pytest.mark.parametrize("shape_class", [Rectangle, Ellipse])
    def test_the_interior_is_the_stroke_colour_at_the_handoffs_opacity(self, shape_class, fill):
        shape = shape_class(colour=TEAL, stroke_width=4, fill=fill, **self.CORNERS)

        result = render(make_image(), [shape])

        alpha = fill_opacity(fill)
        centre = result.pixelColor(50, 50)
        for painted, ink in ((centre.red(), TEAL.red()), (centre.green(), TEAL.green()),
                             (centre.blue(), TEAL.blue())):
            assert painted == pytest.approx(ink * alpha + 255 * (1 - alpha), abs=2)

    @pytest.mark.parametrize("shape_class", [Rectangle, Ellipse])
    def test_both_keeps_its_outline_at_full_strength(self, shape_class):
        shape = shape_class(colour=RED, stroke_width=6, fill="both", **self.CORNERS)

        result = render(make_image(), [shape])

        assert result.pixelColor(10, 50) == RED  # the left edge, halfway down

    @pytest.mark.parametrize("shape_class", [Rectangle, Ellipse])
    def test_filled_has_no_outline(self, shape_class):
        # An outline straddles the edge, so half of it lands outside the
        # shape's bounds. A `filled` shape paints nothing there, and its
        # own edge is the tint rather than the full stroke colour.
        shape = shape_class(colour=RED, stroke_width=8, fill="filled", **self.CORNERS)

        result = render(make_image(), [shape])

        assert result.pixelColor(7, 50) == QColor(BACKGROUND)
        assert result.pixelColor(11, 50) != RED

    @pytest.mark.parametrize("style", [{"fill": "solid"}, {"dash": "dashes"}])
    def test_an_unknown_style_is_refused_when_the_mark_is_made(self, style):
        # Not left for draw() to find, inside a paintEvent, on every repaint.
        with pytest.raises(ValueError):
            Rectangle(colour=RED, stroke_width=4, **style)


DASH_PATTERNS = {name: pattern for name, pattern, _label in DASH_CYCLE}


class TestLineStyle:
    """#65: lines, arrows and shape outlines solid, dashed or dotted. The
    handoff's patterns are pixel lengths; QPen counts in pen widths."""

    @pytest.mark.parametrize("shape_class", [Rectangle, Ellipse, Line, Arrow])
    def test_the_default_is_todays_solid_pen(self, shape_class):
        shape = shape_class(colour=RED, stroke_width=4)

        pen = line_pen(shape)

        assert shape.dash == "solid"
        assert getattr(shape, "fill", "outline") == "outline"
        assert pen.style() == Qt.PenStyle.SolidLine
        assert pen.capStyle() == Qt.PenCapStyle.RoundCap

    @pytest.mark.parametrize("dash", ["dashed", "dotted"])
    def test_a_gap_is_the_handoffs_length_at_any_stroke_width(self, dash):
        # Handed to QPen unconverted, a 7px gap would be 14px at a 2px
        # stroke and 84px at 12px. Measured along the centre of the line,
        # both widths must draw the handoff's own on and off lengths.
        on, off = DASH_PATTERNS[dash]
        measured = {}
        for width in (2, 12):
            line = Line(
                colour=RED, stroke_width=width, start=QPointF(10, 50), end=QPointF(190, 50), dash=dash
            )
            runs = ink_runs(render(make_image(size=(200, 100)), [line]), 50, 10, 190)
            measured[width] = runs[:-1]  # the last can be cut short by the line's end

        assert measured[2] == measured[12]
        assert set(measured[2]) == {(True, on), (False, off)}

    def test_solid_is_one_unbroken_run(self):
        line = Line(colour=RED, stroke_width=4, start=QPointF(10, 50), end=QPointF(190, 50))

        runs = ink_runs(render(make_image(size=(200, 100)), [line]), 50, 10, 190)

        assert runs == [(True, 180)]

    def test_a_rectangles_outline_takes_the_pattern(self):
        rect = Rectangle(
            colour=RED, stroke_width=2, start=QPointF(10, 20), end=QPointF(190, 80), dash="dashed"
        )

        runs = ink_runs(render(make_image(size=(200, 100)), [rect]), 20, 20, 180)

        on, off = DASH_PATTERNS["dashed"]
        assert set(runs[1:-1]) == {(True, on), (False, off)}  # both ends fall mid-dash

    def test_an_arrows_head_is_solid_under_a_dotted_shaft(self):
        start, end = QPointF(10, 50), QPointF(190, 50)
        dotted = render(
            make_image(size=(200, 100)),
            [Arrow(colour=RED, stroke_width=4, start=start, end=end, dash="dotted")],
        )
        solid = render(
            make_image(size=(200, 100)), [Arrow(colour=RED, stroke_width=4, start=start, end=end)]
        )

        # The shaft is broken...
        assert (False, DASH_PATTERNS["dotted"][1]) in ink_runs(dotted, 50, 10, 150)
        # ...and the head, from where it covers the shaft to its tip, is the
        # same filled triangle either way.
        head = QRect(180, 38, 12, 25)
        assert dotted.copy(head) == solid.copy(head)
