"""What a drag commits, and a selection cropped and exported."""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QPointF, QRectF, QSizeF
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

from snipux.capture import Frame
from snipux.shapes import (
    Arrow,
    Callout,
    Crop,
    Ellipse,
    Highlighter,
    Line,
    Pen,
    Rectangle,
    Text,
    finalize_mark,
    render,
    render_selection,
)
from snipux.shapes.finalize import DROP_THRESHOLD
from snipux.shapes.renderer import apply_crop
from tests.shapes_support import BACKGROUND, BLUE, RED, make_image


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PyQt6 needs a live QApplication before any QImage/QPainter work, even
    # offscreen, matching the convention in test_editor.py/test_overlay.py.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestFinalizeMark:
    def test_freehand_with_one_point_is_discarded(self):
        pen = Pen(colour=RED, stroke_width=4, points=[QPointF(10, 10)])
        highlighter = Highlighter(colour=RED, stroke_width=4, points=[QPointF(10, 10)])

        assert finalize_mark(pen) is None
        assert finalize_mark(highlighter) is None

    def test_freehand_with_multiple_points_survives_unchanged(self):
        pen = Pen(colour=RED, stroke_width=4, points=[QPointF(10, 10), QPointF(20, 20)])

        assert finalize_mark(pen) is pen

    def test_shape_smaller_than_the_drop_threshold_in_both_axes_is_discarded(self):
        tiny = Rectangle(
            colour=RED, stroke_width=4, start=QPointF(10, 10),
            end=QPointF(10 + DROP_THRESHOLD, 10 + DROP_THRESHOLD),
        )

        assert finalize_mark(tiny) is None

    def test_shape_past_the_threshold_in_only_one_axis_survives(self):
        # A deliberate horizontal drag: zero height, well past the
        # threshold in width -- must not be treated as a stray click.
        horizontal = Rectangle(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(50, 10)
        )
        vertical_arrow = Arrow(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(10, 50)
        )

        assert finalize_mark(horizontal) is not None
        assert finalize_mark(vertical_arrow) is vertical_arrow

    def test_rectangle_dragged_up_left_is_normalised_on_release(self):
        dragged_up_left = Rectangle(
            colour=RED, stroke_width=4, start=QPointF(50, 50), end=QPointF(10, 10)
        )

        result = finalize_mark(dragged_up_left)

        assert result.start == QPointF(10, 10)
        assert result.end == QPointF(50, 50)

    def test_normalising_a_rectangle_keeps_its_style(self):
        # Normalising builds a new Rectangle; the style must come with it.
        dragged_up_left = Rectangle(
            colour=RED, stroke_width=4, start=QPointF(50, 50), end=QPointF(10, 10),
            fill="both", dash="dotted",
        )

        result = finalize_mark(dragged_up_left)

        assert (result.fill, result.dash) == ("both", "dotted")

    def test_arrow_direction_is_preserved_not_normalised(self):
        # Unlike Rectangle, an Arrow dragged "backwards" (tail bottom-right,
        # head top-left) must keep start=tail/end=head -- normalising its
        # corners the way Rectangle's are would silently flip the arrow.
        arrow = Arrow(colour=RED, stroke_width=4, start=QPointF(50, 50), end=QPointF(10, 10))

        result = finalize_mark(arrow)

        assert result.start == QPointF(50, 50)
        assert result.end == QPointF(10, 10)

    @pytest.mark.parametrize("shape_class", [Ellipse, Line, Crop, Callout])
    def test_restored_shape_tools_discard_a_stray_click(self, shape_class):
        # SNX-64: Ellipse/Line/Crop joined Arrow/Rectangle/ObscuringShape in
        # finalize_mark's drop-threshold check when they were wired up as
        # overlay.py mark tools -- a click too small to be a deliberate
        # drag must not leave an invisible mark behind for any of them,
        # same as it already didn't for Rectangle. Callout joined the same
        # group when it was added.
        tiny = shape_class(
            colour=RED, stroke_width=4, start=QPointF(10, 10),
            end=QPointF(10 + DROP_THRESHOLD, 10 + DROP_THRESHOLD),
        )

        assert finalize_mark(tiny) is None

    @pytest.mark.parametrize("shape_class", [Ellipse, Line, Crop])
    def test_restored_shape_tools_keep_their_own_corner_order(self, shape_class):
        # Unlike Rectangle, none of these three depend on a particular
        # corner order (Ellipse/Crop's own draw()/hit_test() both already
        # normalise internally via _rect_from_corners; Line has no notion
        # of "corners" at all) -- so, like Arrow, they come back exactly as
        # dragged.
        dragged_up_left = shape_class(
            colour=RED, stroke_width=4, start=QPointF(50, 50), end=QPointF(10, 10)
        )

        result = finalize_mark(dragged_up_left)

        assert result.start == QPointF(50, 50)
        assert result.end == QPointF(10, 10)

    def test_callout_keeps_its_corner_order_since_start_is_the_tail_tip(self):
        # Unlike the shapes above, Callout's start isn't just "a corner" --
        # it's where the drag began, the tail's own tip. Normalising it
        # away the way Rectangle's is would silently move what the mark is
        # pointing at.
        dragged_up_left = Callout(
            colour=RED, stroke_width=4, start=QPointF(50, 50), end=QPointF(10, 10)
        )

        result = finalize_mark(dragged_up_left)

        assert result.start == QPointF(50, 50)
        assert result.end == QPointF(10, 10)

    def test_other_shapes_commit_unchanged(self):
        text = Text(colour=RED, stroke_width=4, point=QPointF(5, 5), text="hi")

        assert finalize_mark(text) is text


class TestCropShape:
    def test_crop_stores_colour_and_stroke_width(self):
        shape = Crop(colour=RED, stroke_width=2, start=QPointF(0, 0), end=QPointF(10, 10))
        assert shape.colour == RED
        assert shape.stroke_width == 2

    def test_crop_paints_an_outline_not_a_fill(self):
        base = make_image()
        crop = Crop(colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(70, 70))

        result = render(base, [crop])

        # A dashed line has gaps, so scan the left border for *any* painted
        # pixel rather than asserting one exact point is RED.
        left_border = [result.pixelColor(10, y) for y in range(10, 71)]
        assert any(colour == RED for colour in left_border)
        assert result.pixelColor(40, 40) == QColor(BACKGROUND)  # interior: untouched


class TestApplyCrop:
    def _frame(self, image_size=(100, 100), logical_size=None, fill_color=BACKGROUND):
        image = make_image(size=image_size, fill_color=fill_color)
        logical_size = logical_size or QSizeF(*image_size)
        return Frame(image=image, logical_origin=QPointF(0, 0), logical_size=logical_size)

    def test_restricts_image_to_the_crop_rect(self):
        frame = self._frame(image_size=(100, 100))
        crop_rect = QRectF(10, 10, 40, 30)

        result = apply_crop(frame, [], crop_rect)

        assert result.image.width() == 40
        assert result.image.height() == 30

    def test_bakes_in_annotations_before_cropping(self):
        frame = self._frame(image_size=(100, 100))
        # A stroke straddling the crop boundary, thick enough to paint
        # solidly at (25, 25) crop-relative == (35, 35) image-absolute.
        mark = Pen(
            colour=RED, stroke_width=100, points=[QPointF(20, 20), QPointF(50, 50)]
        )
        crop_rect = QRectF(10, 10, 40, 40)

        result = apply_crop(frame, [mark], crop_rect)

        assert result.image.pixelColor(25, 25) == RED

    def test_logical_geometry_scales_with_the_crop(self):
        # scale_x == scale_y == 2: image pixels are twice logical units.
        frame = self._frame(image_size=(200, 150), logical_size=QSizeF(100, 75))
        frame.logical_origin = QPointF(5, 5)
        crop_rect = QRectF(20, 20, 60, 40)

        result = apply_crop(frame, [], crop_rect)

        assert result.logical_origin == QPointF(5 + 10, 5 + 10)
        assert result.logical_size == QSizeF(30, 20)

    def test_zero_area_crop_produces_an_empty_image(self):
        # Canvas is expected to guard against this before calling
        # apply_crop (see test_editor.py), but apply_crop itself must not
        # raise if it's ever called with a degenerate rect.
        frame = self._frame(image_size=(100, 100))
        crop_rect = QRectF(10, 10, 0, 0)

        result = apply_crop(frame, [], crop_rect)

        assert result.image.width() == 0
        assert result.image.height() == 0


class TestRenderSelection:
    """SNX-34: the export path for OverlayWindow's ink layer. Unlike
    apply_crop (used by the old editor.py Canvas), the shapes passed in here
    are in overlay-window coordinates -- local to `frame`'s own top-left,
    the same space `selection` is in -- not already matching the base
    image's own pixel space.
    """

    def _frame(self, image_size=(200, 200), logical_size=None, logical_origin=(0, 0)):
        image = make_image(size=image_size)
        logical_size = logical_size or QSizeF(*image_size)
        return Frame(
            image=image,
            logical_origin=QPointF(*logical_origin),
            logical_size=logical_size,
        )

    def test_positions_a_mark_at_its_window_coordinates_inside_the_selection(self):
        frame = self._frame(image_size=(300, 300))
        # A mark drawn well inside a selection whose own top-left is (50, 50).
        mark = Rectangle(
            colour=RED, stroke_width=6, start=QPointF(60, 60), end=QPointF(120, 120)
        )
        selection = QRectF(50, 50, 100, 100)

        result = render_selection(frame, [mark], selection)

        assert result.width() == 100
        assert result.height() == 100
        # (60, 60) in window coordinates is (10, 10) once selection's own
        # origin is translated away -- this is the ticket's one translation.
        assert result.pixelColor(10, 40) == RED  # left border

    def test_mark_outside_the_selection_is_not_painted(self):
        frame = self._frame(image_size=(300, 300))
        mark = Rectangle(
            colour=RED, stroke_width=6, start=QPointF(10, 10), end=QPointF(30, 30)
        )
        selection = QRectF(50, 50, 100, 100)

        result = render_selection(frame, [mark], selection)

        # A mark that never falls inside the exported crop leaves it exactly
        # as an un-annotated crop would look -- present, never deleted, just
        # not painted this time (mirrors OverlayWindow's live clip).
        assert result == frame.crop(selection).image

    def test_selection_origin_is_translated_only_once(self):
        # A window whose own origin is away from (0, 0) (a monitor left of
        # the virtual desktop's primary) must not double-apply that offset:
        # a mark's position within the exported crop depends only on where
        # it sits relative to `selection`, not on `frame.logical_origin`.
        frame = self._frame(image_size=(300, 300), logical_origin=(500, 300))
        mark = Rectangle(
            colour=RED, stroke_width=6, start=QPointF(60, 60), end=QPointF(120, 120)
        )
        selection = QRectF(50, 50, 100, 100)

        result = render_selection(frame, [mark], selection)

        assert result.pixelColor(10, 40) == RED

    def test_scales_marks_into_image_pixel_space_under_display_scaling(self):
        # image is 2x logical: a mark's window-coordinate point must land at
        # twice its logical offset in the exported pixels, the same ratio
        # Frame.crop() itself derives.
        frame = self._frame(image_size=(200, 200), logical_size=QSizeF(100, 100))
        mark = Rectangle(
            colour=RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(40, 40)
        )
        selection = QRectF(0, 0, 100, 100)

        result = render_selection(frame, [mark], selection)

        assert result.width() == 200
        assert result.height() == 200
        assert result.pixelColor(20, 50) == RED  # left border at 2x scale

    def test_bakes_marks_in_draw_order_like_render(self):
        frame = self._frame(image_size=(100, 100))
        first = Rectangle(
            colour=RED, stroke_width=6, start=QPointF(10, 10), end=QPointF(70, 70)
        )
        second = Rectangle(
            colour=BLUE, stroke_width=6, start=QPointF(10, 10), end=QPointF(70, 70)
        )
        selection = QRectF(0, 0, 100, 100)

        result = render_selection(frame, [first, second], selection)

        assert result.pixelColor(10, 40) == BLUE
