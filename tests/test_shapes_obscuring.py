"""The marks that replace what is under them, and the spotlight."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter, qRgb
from PySide6.QtWidgets import QApplication

from snipux.design.tokens import Color, Metric
from snipux.shapes import Blur, Pen, Pixelate, Redact, Spotlight, render
from tests.shapes_support import RED, make_gradient_image, make_image


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PySide6 needs a live QApplication before any QImage/QPainter work, even
    # offscreen, matching the convention in test_editor.py/test_overlay.py.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestObscuringShapeFields:
    def test_blur_stores_colour_and_stroke_width(self):
        shape = Blur(colour=RED, stroke_width=3, start=QPointF(0, 0), end=QPointF(10, 10))
        assert shape.colour == RED
        assert shape.stroke_width == 3

    def test_pixelate_stores_colour_and_stroke_width(self):
        shape = Pixelate(colour=RED, stroke_width=3, start=QPointF(0, 0), end=QPointF(10, 10))
        assert shape.colour == RED
        assert shape.stroke_width == 3

    def test_blur_defaults_strength_to_the_token_default(self):
        shape = Blur(colour=RED, stroke_width=3, start=QPointF(0, 0), end=QPointF(10, 10))
        assert shape.strength == Metric.BLUR_DEFAULT

    def test_pixelate_defaults_strength_to_the_token_default(self):
        shape = Pixelate(colour=RED, stroke_width=3, start=QPointF(0, 0), end=QPointF(10, 10))
        assert shape.strength == Metric.BLUR_DEFAULT

    def test_strength_takes_an_explicit_value_within_the_token_range(self):
        shape = Pixelate(
            colour=RED,
            stroke_width=3,
            start=QPointF(0, 0),
            end=QPointF(10, 10),
            strength=Metric.BLUR_MAX,
        )
        assert shape.strength == Metric.BLUR_MAX

    def test_obscuring_shape_draw_raises(self):
        # render() must never call draw() on one of these — it dispatches
        # to apply() instead (see TestBlurOrdering below). This pins that
        # contract so a future regression that reintroduces a draw() call
        # for these shapes fails loudly instead of silently painting
        # nothing.
        shape = Blur(colour=RED, stroke_width=3, start=QPointF(0, 0), end=QPointF(10, 10))
        image = make_image()  # kept alive for the painter's lifetime
        painter = QPainter(image)
        try:
            with pytest.raises(NotImplementedError):
                shape.draw(painter)
        finally:
            painter.end()


class TestBlurOrdering:
    def test_blur_over_a_rectangle_differs_from_blur_over_blank(self):
        # The ordering property this ticket exists for: a Blur later in the
        # shape list must obscure whatever was already drawn, not the
        # untouched base image. Proven by rendering the *same* Blur rect in
        # two lists — one with a solid stroke drawn first, one without — in
        # the same render() call each time, and showing the results differ
        # at a pixel inside the blur. A thick Pen line, not a Rectangle: a
        # rounded-rect stroke this wide relative to the shape no longer
        # reliably fills its own interior (SNX-35), where a plain polyline
        # stroke still does.
        stroke = Pen(
            colour=RED,
            stroke_width=300,  # wildly thick: covers the whole image
            points=[QPointF(0, 50), QPointF(100, 50)],
        )
        blur = Blur(colour=RED, stroke_width=4, start=QPointF(20, 20), end=QPointF(80, 80))

        with_stroke = render(make_image(), [stroke, blur])
        blur_alone = render(make_image(), [blur])

        probe = (50, 50)
        assert with_stroke.pixelColor(*probe) != blur_alone.pixelColor(*probe)

    def test_does_not_mutate_base_image(self):
        base = make_gradient_image()
        original = QImage(base)
        blur = Blur(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(60, 60))

        render(base, [blur])

        assert base == original

    def test_degenerate_rect_is_a_no_op(self):
        # paintEvent re-renders on every mouseMoveEvent during a drag, so
        # apply() must survive being called before the user has dragged
        # anywhere (start == end).
        base = make_image()
        blur = Blur(colour=RED, stroke_width=4, start=QPointF(30, 30), end=QPointF(30, 30))

        result = render(base, [blur])

        assert result == base

    def test_rect_flush_with_image_edge_is_not_clipped(self):
        # Regression case for the clamping guard: a rect edge landing
        # exactly at image.width()/height() (not past it) must still be
        # processed in full, not treated as out-of-bounds.
        base = make_gradient_image(size=(40, 40))
        blur = Blur(colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(40, 40))

        result = render(base, [blur])

        assert result != base  # the whole rect was processed, not skipped
        assert result.pixelColor(39, 39) != base.pixelColor(39, 39)

    def test_rect_extending_past_the_frame_is_clamped_not_raised(self):
        # A drag that starts inside the frame and is released past its
        # edge (or a shape translated there, see render_selection) must be
        # clamped to the frame rather than blowing up on QImage.copy()'s
        # undefined padding for an out-of-bounds rect.
        base = make_gradient_image(size=(40, 40))
        blur = Blur(colour=RED, stroke_width=4, start=QPointF(20, 20), end=QPointF(200, 200))

        result = render(base, [blur])  # must not raise

        assert result != base
        # The far corner of the clamped rect, at the frame's own edge, was
        # obscured...
        assert result.pixelColor(39, 39) != base.pixelColor(39, 39)
        # ...and the shape's clamp did nothing to pixels outside its rect.
        assert result.pixelColor(5, 5) == base.pixelColor(5, 5)


class TestPixelateBlocky:
    def test_uniform_within_a_block_varies_across_blocks(self):
        size = 80
        strength = Metric.BLUR_DEFAULT
        base = make_gradient_image(size=(size, size))
        pixelate = Pixelate(
            colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(size, size),
            strength=strength,
        )

        result = render(base, [pixelate])

        # Block width is derived from the shape's own strength rather than
        # hardcoded, so retuning BLUR_DEFAULT doesn't break this test's
        # premise.
        block_width = size // (size // strength)
        # Two pixels a couple of px apart inside block 0 must match...
        assert result.pixelColor(1, 40) == result.pixelColor(3, 40)
        # ...but a pixel a full block away is not required to, and for this
        # gradient does not.
        assert result.pixelColor(1, 40) != result.pixelColor(block_width + 1, 40)

    def test_higher_strength_downsamples_to_wider_blocks(self):
        # "downsamples by the strength" (docs/design/overlay-redesign.md's
        # "blur" entry): a higher strength means a smaller intermediate
        # image and so coarser, wider blocks once scaled back up.
        size = 80
        base = make_gradient_image(size=(size, size))
        low = Pixelate(
            colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(size, size),
            strength=Metric.BLUR_MIN,
        )
        high = Pixelate(
            colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(size, size),
            strength=Metric.BLUR_MAX,
        )

        low_result = render(QImage(base), [low])
        high_result = render(QImage(base), [high])

        low_block_width = size // (size // Metric.BLUR_MIN)
        high_block_width = size // (size // Metric.BLUR_MAX)
        assert high_block_width > low_block_width
        # A pixel just past the low-strength block boundary already
        # changed colour for `low`, but the coarser `high` block still
        # spans it, so its two neighbouring blocks read as still equal.
        probe_a, probe_b = 1, low_block_width + 1
        assert low_result.pixelColor(probe_a, 40) != low_result.pixelColor(probe_b, 40)
        assert high_result.pixelColor(probe_a, 40) == high_result.pixelColor(probe_b, 40)

    def test_pixelate_distinguishable_from_blur_over_same_region(self):
        blur_base = make_gradient_image(size=(80, 80))
        pixelate_base = make_gradient_image(size=(80, 80))
        rect = (QPointF(0, 0), QPointF(80, 80))

        blur_result = render(blur_base, [Blur(colour=RED, stroke_width=4, start=rect[0], end=rect[1])])
        pixelate_result = render(
            pixelate_base, [Pixelate(colour=RED, stroke_width=4, start=rect[0], end=rect[1])]
        )

        assert blur_result != pixelate_result


class TestRedact:
    """A solid fill leaves nothing of the original behind -- the property
    Blur and Pixelate lack, and the reason automatic hiding uses this one.
    """

    def test_every_pixel_inside_is_black(self):
        base = make_gradient_image(size=(80, 80))

        result = render(base, [Redact(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(50, 40))])

        for x in (10, 30, 49):
            for y in (10, 25, 39):
                assert result.pixelColor(x, y) == QColor(0, 0, 0)

    def test_pixels_outside_are_untouched(self):
        base = make_gradient_image(size=(80, 80))

        result = render(base, [Redact(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(50, 40))])

        assert result.pixelColor(70, 70) == base.pixelColor(70, 70)
        assert result.pixelColor(5, 5) == base.pixelColor(5, 5)

    def test_output_does_not_depend_on_what_was_underneath(self):
        # The recoverability argument, as an assertion: two different
        # images under the same box must export identically inside it.
        a = make_gradient_image(size=(80, 80))
        b = make_image(size=(80, 80), fill_color=qRgb(12, 200, 90))
        box = dict(colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(80, 80))

        assert render(a, [Redact(**box)]) == render(b, [Redact(**box)])

    def test_either_corner_order_fills_the_same_rect(self):
        base = make_gradient_image(size=(80, 80))
        forward = Redact(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(50, 40))
        backward = Redact(colour=RED, stroke_width=4, start=QPointF(50, 40), end=QPointF(10, 10))

        assert render(base, [forward]) == render(base, [backward])

    def test_does_not_mutate_the_base_image(self):
        base = make_gradient_image(size=(80, 80))
        before = QImage(base)

        render(base, [Redact(colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(80, 80))])

        assert base == before


class TestSpotlight:
    """The inverse of Redact: dims everything *outside* its rect, and
    leaves the inside alone.
    """

    def test_pixels_inside_are_untouched(self):
        base = make_gradient_image(size=(80, 80))
        spot = Spotlight(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(50, 40))

        result = render(base, [spot])

        for x in (10, 30, 49):
            for y in (10, 25, 39):
                assert result.pixelColor(x, y) == base.pixelColor(x, y)

    def test_pixels_outside_are_dimmed(self):
        base = make_image(size=(80, 80))
        spot = Spotlight(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(50, 40))

        result = render(base, [spot])
        outside, before = result.pixelColor(70, 70), base.pixelColor(70, 70)

        assert outside != before
        # A translucent near-black laid over white: every channel drops.
        assert outside.red() < before.red()
        assert outside.green() < before.green()
        assert outside.blue() < before.blue()

    def test_two_spotlights_both_stay_lit(self):
        # The property `apply_all` exists for: each rect stays lit even
        # though neither spotlight knows about the other.
        base = make_image(size=(100, 100))
        first = Spotlight(colour=RED, stroke_width=4, start=QPointF(5, 5), end=QPointF(25, 25))
        second = Spotlight(colour=RED, stroke_width=4, start=QPointF(60, 60), end=QPointF(90, 90))

        result = render(base, [first, second])

        assert result.pixelColor(15, 15) == base.pixelColor(15, 15)
        assert result.pixelColor(75, 75) == base.pixelColor(75, 75)
        # Between the two: dimmed, same as anywhere outside a single one.
        assert result.pixelColor(40, 40) != base.pixelColor(40, 40)

    def test_overlapping_spotlights_stay_lit_where_they_overlap(self):
        # A plain even-odd path (`_paint_scrim`'s own trick) breaks here: a
        # point inside both rects crosses the outer boundary and both
        # holes -- three subpaths, an odd count -- and comes out filled
        # again. `apply_all` builds the holes as a `QRegion` union first,
        # so an overlap only ever merges.
        base = make_image(size=(100, 100))
        first = Spotlight(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(50, 50))
        second = Spotlight(colour=RED, stroke_width=4, start=QPointF(30, 30), end=QPointF(70, 70))

        result = render(base, [first, second])

        assert result.pixelColor(40, 40) == base.pixelColor(40, 40)  # the overlap
        assert result.pixelColor(15, 15) == base.pixelColor(15, 15)  # first only
        assert result.pixelColor(65, 65) == base.pixelColor(65, 65)  # second only
        assert result.pixelColor(90, 90) != base.pixelColor(90, 90)  # outside both

    def test_a_second_spotlight_does_not_redim_the_firsts_hole(self):
        # Were each spotlight applied on its own turn rather than combined,
        # the second one's "dim everything outside *my* rect" would darken
        # the first one's hole again the moment it ran -- only the rects'
        # intersection would stay lit instead of their union. Proven by
        # comparing against the first spotlight rendered alone: the pixel
        # inside only the first rect must come out identically either way.
        base = make_image(size=(100, 100))
        first = Spotlight(colour=RED, stroke_width=4, start=QPointF(5, 5), end=QPointF(25, 25))
        second = Spotlight(colour=RED, stroke_width=4, start=QPointF(60, 60), end=QPointF(90, 90))

        together = render(base, [first, second])
        alone = render(QImage(base), [first])

        assert together.pixelColor(15, 15) == alone.pixelColor(15, 15)

    def test_higher_strength_dims_more(self):
        base = make_image(size=(80, 80))
        rect = dict(start=QPointF(10, 10), end=QPointF(50, 40))
        light = Spotlight(colour=RED, stroke_width=4, strength=Metric.BLUR_MIN, **rect)
        heavy = Spotlight(colour=RED, stroke_width=4, strength=Metric.BLUR_MAX, **rect)

        light_result = render(QImage(base), [light])
        heavy_result = render(QImage(base), [heavy])

        assert heavy_result.pixelColor(70, 70).red() < light_result.pixelColor(70, 70).red()

    def test_default_strength_reproduces_the_selection_scrims_own_dim(self):
        # "Something that still reads rather than black" is already this
        # app's own answer for dimming outside a lit region -- the
        # selection scrim's DIM_ALPHA -- not a new number invented here.
        spot = Spotlight(colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(10, 10))

        assert spot.strength == Metric.BLUR_DEFAULT
        assert spot._alpha() == pytest.approx(Color.DIM_ALPHA)

    def test_degenerate_rect_is_a_no_op(self):
        base = make_image()
        spot = Spotlight(colour=RED, stroke_width=4, start=QPointF(30, 30), end=QPointF(30, 30))

        result = render(base, [spot])

        assert result == base

    def test_does_not_mutate_the_base_image(self):
        base = make_gradient_image(size=(80, 80))
        before = QImage(base)

        render(base, [Spotlight(colour=RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(40, 40))])

        assert base == before

    def test_undo_removes_it(self):
        # `MarkStore` is geometry-agnostic, so undoing an add is already
        # covered generically in test_marks.py -- this is the acceptance
        # criterion itself: undo a spotlight and its dim is gone from what
        # actually renders, the same as removing it from the shape list by
        # hand.
        from snipux.marks import MarkStore

        base = make_image(size=(80, 80))
        store = MarkStore()
        store.add(Spotlight(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(50, 40)))

        store.undo()

        assert len(store) == 0
        assert render(base, list(store.marks)) == base
