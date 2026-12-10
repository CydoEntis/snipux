"""What the overlay paints, and how much of it."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSizeF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from snipux.capture import Frame
from snipux.design import color as design_color
from snipux.design import tokens
from snipux.shapes import (
    Blackout,
    Blur,
    Line,
    ObscuringShape,
    Pen,
    Pixelate,
    Rectangle,
    Spotlight,
    StepMarker,
)
from snipux.overlay import OverlayWindow

from overlay_support import (
    _blend,
    _close_stray_toplevel_windows,
    make_frame,
    pixel,
    qapp,
)


def make_gradient_frame(size=(200, 200)) -> Frame:
    # A flat make_frame() fill would look identical blurred or not -- an
    # obscuring effect needs real per-pixel variation to be provably
    # visible on screen. Mirrors test_shapes.py's own make_gradient_image,
    # just wrapped in a Frame for OverlayWindow's sake.
    width, height = size
    image = QImage(width, height, QImage.Format.Format_RGB32)
    for x in range(width):
        red = round(255 * x / (width - 1))
        for y in range(height):
            image.setPixelColor(x, y, QColor(red, 0, 0))
    return Frame(image=image, logical_origin=QPointF(0, 0), logical_size=QSizeF(*size))


class TestOverlayWindow:
    """The redesign's shell (SNX-31): a single window over the whole
    virtual desktop, not one per monitor.
    """

    def test_frameless_always_on_top_and_covers_the_virtual_desktop(self):
        frame = make_frame(
            image_size=(300, 200), logical_size=(300, 200), logical_origin=(50, 20)
        )

        overlay = OverlayWindow(frame)

        flags = overlay.windowFlags()
        assert flags & Qt.WindowType.FramelessWindowHint
        assert flags & Qt.WindowType.WindowStaysOnTopHint
        assert overlay.geometry() == QRect(50, 20, 300, 200)

    def test_paints_the_captured_frame_as_the_background(self):
        frame = make_frame()
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(50, 50, 50, 50))

        rendered = overlay.grab().toImage()

        assert pixel(rendered, 70, 70) == QColor(10, 20, 30)

    def test_selection_is_undimmed_at_1_to_1(self):
        # image_size == logical_size (no scaling), so the undimmed hole
        # should show exactly the base colour, pixel for pixel. Sampled
        # away from the corners/edges (since SNX-32's frame chrome now
        # legitimately paints over those, per the "frame stroke, handles"
        # layer in the spec's layer list) -- this test is about the
        # interior, not the frame, which TestCornerBrackets/TestEdgeHandles
        # cover.
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(50, 50, 50, 50))

        rendered = overlay.grab().toImage()

        for x, y in [(60, 60), (75, 75), (90, 90)]:
            assert pixel(rendered, x, y) == QColor(10, 20, 30)

    def test_scrim_outside_selection_uses_the_dim_token_colour_and_alpha(self):
        frame = make_frame()
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(50, 50, 50, 50))

        rendered = overlay.grab().toImage()
        expected = _blend(QColor(10, 20, 30), design_color("DIM"))
        sampled = pixel(rendered, 10, 10)

        # Small tolerance for Qt's own (premultiplied-alpha) rounding vs.
        # the plain-float blend computed in _blend above.
        assert sampled.red() == pytest.approx(expected.red(), abs=2)
        assert sampled.green() == pytest.approx(expected.green(), abs=2)
        assert sampled.blue() == pytest.approx(expected.blue(), abs=2)

    def test_no_selection_dims_the_whole_window(self):
        frame = make_frame()
        overlay = OverlayWindow(frame)

        rendered = overlay.grab().toImage()
        base_color = QColor(10, 20, 30)

        for x, y in [(10, 10), (100, 100), (190, 190)]:
            assert pixel(rendered, x, y) != base_color

    def test_selection_is_held_in_window_not_absolute_coordinates(self):
        # logical_origin != (0, 0) simulates a monitor away from the
        # virtual desktop's own top-left. If the selection were (mis)read
        # as an absolute virtual-desktop rect, this window-local selection
        # would land nowhere near (0, 0) inside this widget and the corner
        # would stay dimmed.
        frame = make_frame(
            image_size=(200, 200), logical_size=(200, 200), logical_origin=(500, 300)
        )
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 50, 50))

        rendered = overlay.grab().toImage()

        assert pixel(rendered, 10, 10) == QColor(10, 20, 30)

    def test_scrim_is_painted_by_the_widget_itself_not_a_child_widget(self):
        # Per the spec: a translucent child stacked over the *whole window*
        # would sit above the ink layer and eat its mouse events, so no
        # child widget's geometry may cover the full window rect -- unlike
        # SNX-31, when this assertion was last "no children at all," SNX-40
        # gives this window a legitimate child (the floating bar), which is
        # exactly why the check now has to be about coverage, not count.
        frame = make_frame()
        overlay = OverlayWindow(frame)
        window_rect = QRect(overlay.rect())

        # Visible children only: chrome that is currently hidden (the
        # pre-snip chooser and its own labels, before it has been shown and
        # laid out) carries default geometry and paints nothing, so its
        # size says nothing about what covers the scrim.
        for child in overlay.findChildren(QWidget):
            if not child.isVisibleTo(overlay):
                continue
            assert not child.geometry().contains(window_rect), child


class TestOverlayWindowMarks:
    """SNX-34: marks live in this window's own coordinates and are clipped
    to the selection at paint time -- never made selection-relative, and
    never deleted just because a re-frame currently hides them.
    """

    RED = QColor(255, 0, 0)

    def _mark(self, start, end, colour=None):
        return Rectangle(
            colour=colour or self.RED, stroke_width=6, start=QPointF(*start), end=QPointF(*end)
        )

    def test_add_mark_stores_it_unmodified_in_window_coordinates(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        mark = self._mark((30, 30), (50, 50))

        overlay.ink.add(mark)

        # Same object, same points -- add_mark never rewrites them relative
        # to the selection, which is the whole point of this coordinate
        # convention per the class/module docstrings.
        assert overlay.ink.marks == (mark,)
        assert overlay.ink.marks[0].start == QPointF(30, 30)

    def test_marks_is_a_snapshot_not_a_view_of_the_live_list(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.ink.add(self._mark((0, 0), (10, 10)))

        snapshot = overlay.ink.marks
        overlay.ink.add(self._mark((20, 20), (30, 30)))

        assert len(snapshot) == 1  # unaffected by the add_mark() call after it
        assert len(overlay.ink.marks) == 2

    def test_paints_a_mark_inside_the_selection(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.ink.add(self._mark((20, 20), (80, 80)))

        rendered = overlay.grab().toImage()

        assert pixel(rendered, 20, 50) == self.RED  # left border

    def test_mark_outside_the_selection_is_clipped_not_painted(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(100, 100, 50, 50))
        overlay.ink.add(self._mark((10, 10), (30, 30)))

        rendered = overlay.grab().toImage()

        assert pixel(rendered, 20, 20) != self.RED

    def test_mark_reappears_once_the_selection_grows_back_over_it(self):
        # The mark was never deleted by the clip above -- it was only
        # hidden -- so widening the selection back over it must show it
        # again with no further calls into the ink layer.
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(100, 100, 50, 50))
        # Below the band the chips take inside a selection that starts at
        # the top of its monitor, which this one grows into.
        overlay.ink.add(self._mark((10, 50), (30, 70)))
        overlay.grab()  # one paint pass while hidden by the narrow selection

        overlay.set_selection(QRect(0, 0, 200, 200))
        rendered = overlay.grab().toImage()

        assert pixel(rendered, 10, 60) == self.RED  # left border

    def test_reframing_leaves_a_mark_over_the_same_content(self):
        # A mark drawn inside the selection must stay over the same pixels
        # after the selection is re-framed -- the whole reason ink moved out
        # of selection-relative coordinates. Growing the selection (same
        # top-left) must not shift where the mark's own left border paints.
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 100, 100))
        # Below the chips, which sit inside a selection at the monitor's top.
        overlay.ink.add(self._mark((20, 50), (40, 70)))

        before = pixel(overlay.grab().toImage(), 20, 60)

        overlay.set_selection(QRect(0, 0, 150, 150))
        after = pixel(overlay.grab().toImage(), 20, 60)

        assert before == self.RED
        assert after == self.RED

    def test_rendered_image_positions_marks_by_the_selection_origin(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(50, 50, 100, 100))
        overlay.ink.add(self._mark((60, 60), (90, 90)))

        result = overlay.delivery.rendered_image()

        assert result.width() == 100
        assert result.height() == 100
        # (60, 60) in window coordinates is (10, 10) inside the crop.
        assert pixel(result, 10, 20) == self.RED

    def test_rendered_image_contains_a_restored_shape_tools_mark(self):
        # SNX-64: same export path as the test above, but drawn through the
        # real press/move/release tool -- ellipse here -- rather than a
        # hand-built Shape, and reading the ellipse's own leftmost point
        # (vertically centred in its bounding box) rather than a
        # rectangle's flat left border. Press/release land at least 20px
        # inside every selection edge (unlike the (60, 60) corner the
        # Rectangle test above adds its mark at directly, bypassing mouse
        # events entirely) so the press isn't mistaken for a resize handle.
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(50, 50, 100, 100))
        overlay.bar.select_tool("ellipse")
        overlay.tools.styles.update("ellipse", colour="#ff0000", size=6)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 80))
        QTest.mouseMove(overlay, QPoint(120, 120))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(120, 120))

        result = overlay.delivery.rendered_image()

        # (80, 100) in window coordinates -- the ellipse's own leftmost
        # point, vertically centred -- is (30, 50) inside the crop.
        assert pixel(result, 30, 50) == self.RED


class TestExportedStrokeWidth:
    """#72: a mark exports as thick as the overlay painted it.

    Runs at whatever scale the suite does -- it is kept green at
    QT_SCALE_FACTOR=1 and 1.5 -- over a frame the size a real capture at
    that scale would be: the screen's physical pixels, not its logical
    ones. Every width is read straight across the stroke in each image's
    own physical pixels, the overlay's through its grab and the export's
    off the image it produces.
    """

    RED = QColor(255, 0, 0)
    LOGICAL = (400, 300)
    SELECTION = QRect(40, 60, 320, 200)

    def _overlay(self):
        ratio = QGuiApplication.primaryScreen().devicePixelRatio()
        width, height = self.LOGICAL
        frame = make_frame(
            image_size=(round(width * ratio), round(height * ratio)),
            logical_size=self.LOGICAL,
        )
        overlay = OverlayWindow(frame)
        overlay.set_selection(self.SELECTION)
        return overlay, ratio

    @staticmethod
    def _red_width(image, y, x_from, x_to):
        """How many pixels along row `y` are redder than halfway between the
        frame's own colour and the ink: a stroke's width, wherever its
        antialiased edges fall. Arguments are `image`'s own pixels."""
        reds = [image.pixelColor(x, y).red() for x in range(x_from, x_to)]
        half = (max(reds) + min(reds)) / 2
        return sum(1 for red in reds if red > half)

    @pytest.mark.parametrize("stroke_width", [3, 6, 12])
    @pytest.mark.parametrize("kind", [Line, Rectangle])
    def test_a_mark_exports_as_thick_as_the_overlay_painted_it(self, kind, stroke_width):
        overlay, ratio = self._overlay()
        # An upright stroke at logical x=120 either way: the line itself, or
        # the rectangle's left side.
        end = QPointF(120, 220) if kind is Line else QPointF(280, 220)
        overlay.ink.add(
            kind(colour=self.RED, stroke_width=stroke_width, start=QPointF(120, 100), end=end)
        )

        on_screen = overlay.grab().toImage()
        exported = overlay.delivery.rendered_image()

        # Logical row y=160, from x=100 to x=140: in the window's physical
        # pixels for the grab, and the crop's -- shifted by the selection's
        # origin first -- for the export.
        seen = self._red_width(
            on_screen, round(160 * ratio), round(100 * ratio), round(140 * ratio)
        )
        left, top = self.SELECTION.x(), self.SELECTION.y()
        saved = self._red_width(
            exported,
            round((160 - top) * ratio),
            round((100 - left) * ratio),
            round((140 - left) * ratio),
        )

        assert on_screen.devicePixelRatio() == ratio  # the grab really is physical
        assert abs(seen - stroke_width * ratio) <= 1
        assert abs(saved - seen) <= 1


class TestOverlayWindowObscuringMarks:
    """SNX-63: a committed Blur/Pixelate mark used to be invisible until
    export -- `_paint_marks` skipped every `ObscuringShape` outright, with
    a "later ticket" comment nothing ever picked up. `ink_painter.base_layer`
    now bakes every committed obscuring mark into Layer 1 itself, so the
    ink layer stops lying about what release does.
    """

    def test_committed_blur_shows_blurred_pixels_immediately_after_release(self):
        frame = make_gradient_frame()
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.bar.select_tool("blur")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(120, 120))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(120, 120))

        # No export call anywhere in this test -- this is what release
        # itself paints, deep inside the mark's own rect so a marquee
        # outline (the in-progress preview's own look) could never account
        # for the difference.
        raw = frame.image.pixelColor(70, 70)
        rendered = pixel(overlay.grab().toImage(), 70, 70)
        assert rendered != raw

    def test_committed_spotlight_dims_the_frame_immediately_after_release(self):
        frame = make_gradient_frame()
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.bar.select_tool("spotlight")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(120, 120))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(120, 120))

        # Outside the dragged rect, deep enough that neither the selection
        # frame nor a corner bracket (painted over the ink layer) could
        # account for the difference.
        raw = frame.image.pixelColor(170, 170)
        rendered = pixel(overlay.grab().toImage(), 170, 170)
        assert rendered != raw

    def test_two_committed_spotlights_both_stay_lit_on_screen(self):
        # The live-preview twin of test_shapes.py's
        # TestSpotlight.test_two_spotlights_both_stay_lit: `ink_painter.base_layer`
        # has to make the same "combine, don't stack" call `render()` does,
        # or a second spotlight redims the first one's hole the moment it
        # is committed.
        frame = make_gradient_frame(size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.ink.add(
            Spotlight(colour=QColor("#ff0000"), stroke_width=4,
                      start=QPointF(10, 10), end=QPointF(50, 50))
        )
        overlay.ink.add(
            Spotlight(colour=QColor("#ff0000"), stroke_width=4,
                      start=QPointF(120, 120), end=QPointF(160, 160))
        )

        rendered = overlay.grab().toImage()

        # y=45: inside the first hole, and below the chips, which sit inside
        # a selection that starts at the top of its monitor.
        assert pixel(rendered, 30, 45) == pixel(frame.image, 30, 45)
        assert pixel(rendered, 140, 140) == pixel(frame.image, 140, 140)
        assert pixel(rendered, 90, 90) != pixel(frame.image, 90, 90)

    def test_committed_pixelate_shows_its_blocks_on_screen(self):
        # Same probe technique test_shapes.py's TestPixelateBlocky uses:
        # a coarser (higher-strength) downsample spans a wider block, so
        # two probes that straddle the fine block's edge still read equal
        # once pixelated -- proof this is genuinely blocky, not just
        # blurred. The mark's own rect is inset from the selection's edges
        # (kept at the window's own full size) so the probes below don't
        # land on the selection frame's corner brackets/edge handles,
        # which are painted after -- and on top of -- the ink layer.
        patch = 80
        offset = 20
        strength = tokens.Metric.BLUR_DEFAULT
        frame = make_gradient_frame(size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.ink.add(
            Pixelate(
                colour=QColor("#ff0000"),
                stroke_width=4,
                start=QPointF(offset, offset),
                end=QPointF(offset + patch, offset + patch),
                strength=strength,
            )
        )

        rendered = overlay.grab().toImage()

        block_width = patch // (patch // strength)
        row = offset + 40
        probe_a, probe_b = offset + 1, offset + block_width + 1
        assert pixel(rendered, probe_a, row) == pixel(rendered, offset + 3, row)
        assert pixel(rendered, probe_a, row) != pixel(rendered, probe_b, row)

    def test_on_screen_result_matches_the_exported_image_for_the_same_mark(self):
        frame = make_gradient_frame()
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.ink.add(
            Blur(colour=QColor("#ff0000"), stroke_width=4, start=QPointF(20, 20), end=QPointF(120, 120))
        )

        on_screen = overlay.grab().toImage()
        exported = overlay.delivery.rendered_image()

        # The selection spans the whole window at its own (0, 0) origin,
        # so window coordinates and the exported crop's coordinates are
        # the same pixels here -- a direct probe comparison is valid.
        assert pixel(on_screen, 70, 70) == pixel(exported, 70, 70)

    def test_changing_strength_on_an_already_committed_mark_updates_its_look(self):
        # Inset from the selection's own edges for the same reason as
        # test_committed_pixelate_shows_its_blocks_on_screen above -- kept
        # clear of the corner brackets/edge handles painted over the ink
        # layer.
        patch = 80
        offset = 20
        frame = make_gradient_frame(size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.ink.add(
            Pixelate(
                colour=QColor("#ff0000"),
                stroke_width=4,
                start=QPointF(offset, offset),
                end=QPointF(offset + patch, offset + patch),
                strength=tokens.Metric.BLUR_MIN,
            )
        )
        mark = overlay.ink.marks[0]
        low_block_width = patch // (patch // tokens.Metric.BLUR_MIN)
        row = offset + 40
        probe_a, probe_b = offset + 1, offset + low_block_width + 1

        low_strength = overlay.grab().toImage()
        # A pixel just past the low-strength block boundary already read
        # differently from the block before it...
        assert pixel(low_strength, probe_a, row) != pixel(low_strength, probe_b, row)

        # ...simulates the settings tray's strength slider retuning the
        # mark just drawn, still committed, still the same object.
        mark.strength = tokens.Metric.BLUR_MAX

        high_strength = overlay.grab().toImage()
        # The coarser block now spans both probes, so they read equal --
        # proof the already-committed mark's look actually changed.
        assert pixel(high_strength, probe_a, row) == pixel(high_strength, probe_b, row)

    def test_reframing_keeps_an_obscuring_mark_aligned_to_its_own_pixels(self):
        # Same property TestOverlayWindowMarks's own
        # test_reframing_leaves_a_mark_over_the_same_content pins for an
        # ordinary painted mark: a re-frame must never move where a
        # committed mark's own effect sits, obscuring marks included.
        frame = make_gradient_frame()
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 100, 100))
        overlay.ink.add(
            Blur(colour=QColor("#ff0000"), stroke_width=4, start=QPointF(20, 20), end=QPointF(60, 60))
        )

        before = pixel(overlay.grab().toImage(), 40, 40)

        overlay.set_selection(QRect(0, 0, 150, 150))
        after = pixel(overlay.grab().toImage(), 40, 40)

        assert before == after

    def test_repeated_repaints_do_not_recompute_obscuring_marks_each_time(self, monkeypatch):
        # Per this ticket's own performance acceptance criterion: a
        # repaint triggered by something unrelated -- an in-progress pen
        # stroke elsewhere on the canvas -- must not redo blur/pixelate's
        # scale-down/scale-up sampling on every single frame once nothing
        # about the obscuring marks themselves has changed.
        frame = make_gradient_frame()
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.ink.add(
            Blur(colour=QColor("#ff0000"), stroke_width=4, start=QPointF(10, 10), end=QPointF(60, 60))
        )
        overlay.ink.add(
            Pixelate(
                colour=QColor("#ff0000"), stroke_width=4, start=QPointF(80, 80), end=QPointF(130, 130)
            )
        )

        calls = []
        original_apply = ObscuringShape.apply

        def counting_apply(self, image):
            calls.append(self)
            return original_apply(self, image)

        monkeypatch.setattr(ObscuringShape, "apply", counting_apply)

        overlay.grab()  # first paint under the patch: bakes both marks once
        assert len(calls) == 2

        overlay.ink.in_progress = Pen(
            colour=QColor("#00ff00"), stroke_width=3, points=[QPointF(150, 150)]
        )
        for x in range(150, 160):
            overlay.ink.in_progress.points.append(QPointF(x, 150))
            overlay.grab()

        assert len(calls) == 2  # unchanged: the cached bake was reused every time


class TestPartialRepaint:
    """The overlay covers every monitor, so what a change asks to have
    repainted is most of what it costs. These watch the region each
    `paintEvent` is handed."""

    def _shown_overlay(self, monkeypatch, size=(1600, 1200)):
        overlay = OverlayWindow(make_frame(image_size=size, logical_size=size))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        QApplication.processEvents()
        painted = []

        def recording_paint(event):
            painted.append(event.region().boundingRect())
            OverlayWindow.paintEvent(overlay, event)

        # On this overlay, not its class: PySide6 holds on to the override
        # a widget has already been painted with, and one left open by an
        # earlier test can still be handed a late expose of its own.
        monkeypatch.setattr(overlay, "paintEvent", recording_paint)
        return overlay, painted

    def test_an_ants_tick_without_a_selection_repaints_nothing(self, monkeypatch):
        overlay, painted = self._shown_overlay(monkeypatch)

        overlay.selection_painter.advance_ants()
        QApplication.processEvents()

        assert painted == []

    def test_an_ants_tick_repaints_only_the_selection_outline(self, monkeypatch):
        overlay, painted = self._shown_overlay(monkeypatch)
        overlay.set_selection(QRect(300, 200, 100, 80))
        QApplication.processEvents()
        painted.clear()
        asked = []
        monkeypatch.setattr(overlay, "update", lambda *args: asked.append(args))

        overlay.selection_painter.advance_ants()

        (region,) = asked[0]
        outline = QRect(300, 200, 100, 80)
        assert region.contains(outline.topLeft())
        assert region.contains(outline.bottomRight())
        # The inside of the selection and the rest of the desktop are not
        # part of a tick.
        assert not region.contains(outline.center())
        assert not region.contains(QPoint(10, 10))

    def test_moving_a_selection_repaints_only_where_it_was_and_is(self, monkeypatch):
        overlay, painted = self._shown_overlay(monkeypatch)
        overlay.set_selection(QRect(300, 250, 100, 80))
        QApplication.processEvents()
        painted.clear()

        overlay.set_selection(QRect(320, 260, 100, 80))
        QApplication.processEvents()

        assert painted, "the move was never repainted"
        union = painted[0]
        for rect in painted[1:]:
            union = union.united(rect)
        assert union.contains(QRect(300, 250, 120, 90))
        # Both chips sit above the selection and move with it.
        assert union.contains(overlay.chips.dimension_rect().toAlignedRect())
        assert union.contains(overlay.chips.frozen_rect().toAlignedRect())
        # The bar and the hint under the selection move with it and are
        # repainted too, so this is a share of the window, not an exact rect.
        assert union.width() * union.height() < overlay.width() * overlay.height() / 4

    def test_the_eyedropper_repaints_only_around_the_loupe(self, monkeypatch):
        overlay, painted = self._shown_overlay(monkeypatch)
        overlay.set_selection(QRect(200, 200, 800, 600))
        overlay.eyedropper.set_active(True)
        # A tick of the marching ants repaints the whole outline, which is
        # as big as the selection; on a slow runner one lands mid-hover.
        overlay.selection_painter.ants_timer.stop()

        def hover(x, y):
            position = QPointF(x, y)
            QApplication.sendEvent(
                overlay,
                QMouseEvent(
                    QEvent.Type.MouseMove,
                    position,
                    position,
                    Qt.MouseButton.NoButton,
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                ),
            )
            QApplication.processEvents()

        hover(500, 500)
        painted.clear()
        hover(510, 505)

        assert painted, "the loupe never followed the pointer"
        union = painted[0]
        for rect in painted[1:]:
            union = union.united(rect)
        box, readout = overlay.eyedropper.rects(QPointF(510, 505))
        assert union.contains(box.toAlignedRect())
        assert union.contains(readout.toAlignedRect())
        assert union.width() * union.height() < overlay.width() * overlay.height() / 4

    def _line(self, y, colour=QColor(255, 0, 0)):
        return Line(colour, 6.0, start=QPointF(40, y), end=QPointF(160, y))

    def _count_line_draws(self, monkeypatch):
        drawn = []
        draw = Line.draw

        def counting_draw(shape, painter):
            drawn.append(shape)
            draw(shape, painter)

        monkeypatch.setattr(Line, "draw", counting_draw)
        return drawn

    @staticmethod
    def _ink_at(image, x, y):
        """The colour at a window-local point of a grabbed overlay, whose
        image has more pixels than that on a scaled display."""
        ratio = image.devicePixelRatio()
        return image.pixelColor(round(x * ratio), round(y * ratio))

    def test_ink_is_drawn_once_however_often_the_overlay_repaints(self, monkeypatch):
        overlay = OverlayWindow(make_frame())
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.ink.add(self._line(50))
        overlay.ink.add(self._line(100))
        drawn = self._count_line_draws(monkeypatch)

        first = overlay.grab().toImage()
        second = overlay.grab().toImage()

        assert len(drawn) == 2
        assert first == second
        assert self._ink_at(first, 100, 100) == QColor(255, 0, 0)

    def test_a_new_mark_is_the_only_one_drawn_again(self, monkeypatch):
        overlay = OverlayWindow(make_frame())
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.ink.add(self._line(50))
        overlay.grab()
        drawn = self._count_line_draws(monkeypatch)
        added = self._line(100)

        overlay.ink.add(added)
        image = overlay.grab().toImage()

        assert drawn == [added]
        assert self._ink_at(image, 100, 50) == QColor(255, 0, 0)
        assert self._ink_at(image, 100, 100) == QColor(255, 0, 0)

    def test_an_undone_mark_leaves_the_screen(self):
        overlay = OverlayWindow(make_frame())
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.ink.add(self._line(50))
        overlay.ink.add(self._line(100))
        assert self._ink_at(overlay.grab().toImage(), 100, 100) == QColor(255, 0, 0)

        overlay.ink.undo()
        image = overlay.grab().toImage()

        assert self._ink_at(image, 100, 100) != QColor(255, 0, 0)
        assert self._ink_at(image, 100, 50) == QColor(255, 0, 0)

    def test_the_first_selection_repaints_the_whole_window(self, monkeypatch):
        overlay, painted = self._shown_overlay(monkeypatch)

        overlay.set_selection(QRect(300, 250, 100, 80))
        QApplication.processEvents()

        assert painted and painted[-1] == overlay.rect()


class TestBlackoutBakesItsFill:
    def test_the_exported_pixels_are_the_blackout_fill(self):
        frame = make_gradient_frame()
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.bar.select_tool("blackout")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(40, 40))
        QTest.mouseMove(overlay, QPoint(140, 120))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(140, 120))

        rendered = overlay.delivery.rendered_image()

        fill = QColor(tokens.BLACKOUT_FILL)
        for point in (QPoint(41, 41), QPoint(90, 80), QPoint(139, 119)):
            assert pixel(rendered, point) == fill, point
        assert pixel(rendered, QPoint(150, 130)) != fill


class TestPaintingDoesNotRenumberSteps:
    """`shapes` says a StepMarker's number is assigned once, at creation,
    and never recomputed -- that is what makes "delete step 2, and 1 and 3
    keep their numbers" work. `_paint_marks` was reassigning every number by
    list order on each repaint, and `Shape` is a plain dataclass, so the
    write stuck and `rendered_image()` exported the renumbered badges.
    """

    def _overlay(self):
        frame = make_frame(image_size=(120, 90), logical_size=(120, 90))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 120, 90))
        return overlay

    def _step(self, number, x):
        return StepMarker(
            colour=QColor("#ff0000"), stroke_width=3.0,
            point=QPointF(x, 20), number=number,
        )

    def test_a_deleted_step_leaves_the_others_alone(self):
        overlay = self._overlay()
        overlay.ink.store.add_all(
            [self._step(1, 10), self._step(2, 40), self._step(3, 70)]
        )
        # Rub out the middle one, the way the eraser does.
        overlay.ink.store.erase(QPointF(40, 20))

        overlay.grab()   # a full paintEvent, offscreen

        assert [m.number for m in overlay.ink.marks] == [1, 3]

    def test_numbers_survive_repeated_painting(self):
        overlay = self._overlay()
        overlay.ink.store.add_all([self._step(4, 10), self._step(7, 40)])

        for _ in range(3):
            overlay.grab()

        assert [m.number for m in overlay.ink.marks] == [4, 7]


class TestMarksPaintInTheOrderDrawn:
    """What is on screen is what is exported: marks apply in the order they
    were drawn. A blackout or blur drawn over earlier ink used to show that
    ink on top of it on screen, while the copy had it covered."""

    RED = QColor(255, 0, 0)

    def _overlay(self, selection=QRect(0, 0, 200, 200)):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(selection)
        return overlay

    def _ink(self):
        # A box whose left border runs down x=20.
        return Rectangle(
            colour=self.RED, stroke_width=6, start=QPointF(20, 20), end=QPointF(180, 180)
        )

    def _blackout(self):
        return Blackout(
            colour=QColor("#000000"), stroke_width=4, start=QPointF(5, 40), end=QPointF(60, 80)
        )

    def test_a_blackout_drawn_later_covers_earlier_ink_on_screen(self):
        overlay = self._overlay()
        overlay.ink.add(self._ink())
        overlay.ink.add(self._blackout())

        on_screen = overlay.grab().toImage()

        assert pixel(on_screen, 20, 60) == QColor(tokens.BLACKOUT_FILL)
        # The same border, clear of the blackout, is still there.
        assert pixel(on_screen, 20, 120) == self.RED

    def test_the_screen_and_the_export_agree_under_a_blur_over_ink(self):
        overlay = self._overlay()
        overlay.ink.add(self._ink())
        overlay.ink.add(
            Blur(colour=self.RED, stroke_width=4, start=QPointF(5, 40), end=QPointF(60, 80))
        )

        on_screen = overlay.grab().toImage()
        exported = overlay.delivery.rendered_image()

        for point in (QPoint(20, 60), QPoint(30, 50), QPoint(20, 120)):
            assert pixel(on_screen, point) == pixel(exported, point), point

    def test_ink_drawn_after_a_blackout_still_shows_over_it(self):
        overlay = self._overlay()
        overlay.ink.add(self._blackout())
        overlay.ink.add(self._ink())

        on_screen = overlay.grab().toImage()

        assert pixel(on_screen, 20, 60) == self.RED

    def test_covered_ink_outside_the_selection_stays_clipped(self):
        overlay = self._overlay(selection=QRect(100, 0, 100, 200))
        overlay.ink.add(self._ink())
        overlay.ink.add(self._blackout())

        on_screen = overlay.grab().toImage()

        assert pixel(on_screen, 20, 120) != self.RED

    def test_undoing_the_blackout_brings_the_ink_back(self):
        overlay = self._overlay()
        overlay.ink.add(self._ink())
        overlay.ink.add(self._blackout())
        overlay.grab()

        overlay.ink.undo()

        assert pixel(overlay.grab().toImage(), 20, 60) == self.RED


class TestInkOutsideTheSelectionIsNotCounted:
    """Marks stay where they were drawn when the selection is redrawn
    somewhere else, on purpose: selecting the old area again brings them
    back. But ink nobody can see was still counted in the size chip, and
    still cost an Escape press to "discard" before Escape would step back.
    """

    RED = QColor(255, 0, 0)

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay_with_ink_at_the_top_left(self):
        frame = make_frame(image_size=(800, 600), logical_size=(800, 600))
        overlay = OverlayWindow(frame)
        overlay.setGeometry(0, 0, 800, 600)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(0, 100, 300, 200))
        overlay.ink.add(
            Rectangle(
                colour=self.RED, stroke_width=4, start=QPointF(40, 140), end=QPointF(120, 200)
            )
        )
        return overlay

    def test_the_chip_counts_ink_inside_the_selection(self):
        overlay = self._overlay_with_ink_at_the_top_left()

        assert overlay.chips.dimension_texts()[1] == "1 mark"

    def test_the_chip_does_not_count_ink_the_new_selection_left_behind(self):
        overlay = self._overlay_with_ink_at_the_top_left()

        overlay.set_selection(QRect(500, 350, 200, 150))

        assert overlay.chips.dimension_texts()[1] == "0 marks"

    def test_ink_only_partly_inside_still_counts(self):
        overlay = self._overlay_with_ink_at_the_top_left()

        overlay.set_selection(QRect(100, 150, 300, 200))

        assert overlay.chips.dimension_texts()[1] == "1 mark"

    def test_escape_steps_back_without_stopping_for_ink_nobody_can_see(self):
        overlay = self._overlay_with_ink_at_the_top_left()
        overlay.set_selection(QRect(500, 350, 200, 150))

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.selection.rect is None
        assert not overlay.notices.toast.isVisible()

    def test_the_ink_left_behind_comes_back_with_its_area(self):
        overlay = self._overlay_with_ink_at_the_top_left()
        overlay.set_selection(QRect(500, 350, 200, 150))
        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        overlay.set_selection(QRect(0, 100, 300, 200))

        assert overlay.chips.dimension_texts()[1] == "1 mark"

    def test_escape_still_discards_ink_that_is_showing(self):
        overlay = self._overlay_with_ink_at_the_top_left()

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.ink.marks == ()
        assert overlay.selection.rect == QRect(0, 100, 300, 200)
