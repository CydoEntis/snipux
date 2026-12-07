"""The selection: its frame, its handles and the drags that make it."""

import pytest
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

import snipux.output as output_module
from snipux.design import color as design_color
from snipux.design import tokens
from snipux.overlay import OverlayWindow, selectionframe
from snipux.overlay.selectionframe import Handle, HANDLE_CURSORS

from conftest import skip_on_windows
from overlay_support import (
    BASE_COLOR,
    _close_stray_toplevel_windows,
    _send_move,
    make_frame,
    pixel,
    qapp,
)


class TestSelectionStroke:
    """SNX-32: the two coincident 1px strokes -- solid white under an
    animated dashed dark one -- that make the marching ants.
    """

    def test_uses_the_dash_pattern_and_colours_from_tokens(self):
        frame = make_frame()
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(10, 10, 50, 50))

        solid, dashed = overlay.selection_painter.stroke_pens()

        assert solid.color() == design_color("SEL_STROKE")
        assert solid.widthF() == tokens.Metric.SEL_STROKE_W
        assert dashed.color() == design_color("SEL_ANTS")
        assert dashed.dashPattern() == list(tokens.Metric.ANTS_DASH)
        assert dashed.dashOffset() == 0.0

    def test_renders_both_the_solid_and_dashed_layers(self):
        # Sampled in the gap between the corner bracket and the edge handle
        # (computed from their own geometry, not a hardcoded pixel), so this
        # is reading pure stroke -- not the opaque white chrome painted over
        # it elsewhere on the same edge.
        frame = make_frame(image_size=(300, 300), logical_size=(300, 300))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(50, 50, 100, 80))

        bracket_right = round(overlay.selection.bracket_path(Handle.TOP_LEFT).boundingRect().right())
        handle_left = round(overlay.selection.edge_handle_rect(Handle.TOP).left())
        assert bracket_right < handle_left  # otherwise there's no gap to sample

        rendered = overlay.grab().toImage()
        row = [
            pixel(rendered, x, 50).getRgb()[:3]
            for x in range(bracket_right, handle_left)
        ]

        white = design_color("SEL_STROKE")
        dark = design_color("SEL_ANTS")
        # Not exact-equality: the white layer blends with the frozen frame
        # underneath at 92% alpha (SEL_STROKE_ALPHA), so only the dark,
        # fully-opaque dash colour survives compositing unchanged.
        assert any(c[0] > white.red() - 40 for c in row), row  # a light/white sample
        assert any(abs(c[0] - dark.red()) < 5 for c in row), row  # a dark sample

    def test_ants_offset_advances_each_tick_and_wraps_at_the_dash_cycle(self):
        frame = make_frame()
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(10, 10, 50, 50))
        cycle = sum(tokens.Metric.ANTS_DASH)

        offsets = [overlay.selection_painter.dash_offset]
        for _ in range(cycle * 3):
            overlay.selection_painter.advance_ants()
            offsets.append(overlay.selection_painter.dash_offset)

        assert offsets[1] != offsets[0]
        assert all(0 <= o < cycle for o in offsets)
        # The pen actually used for painting picks up the new offset too --
        # advancing state that nothing reads would be a silent no-op.
        assert overlay.selection_painter.stroke_pens()[1].dashOffset() == overlay.selection_painter.dash_offset

    def test_ants_timer_runs_only_while_the_overlay_is_visible(self):
        frame = make_frame()
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(10, 10, 50, 50))

        assert not overlay.selection_painter.ants_timer.isActive()

        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        assert overlay.selection_painter.ants_timer.isActive()

        overlay.hide()
        assert not overlay.selection_painter.ants_timer.isActive()


class TestCornerBrackets:
    """SNX-32: the L-shaped corner brackets, which double as the corner
    handles' only visible chrome.
    """

    SEL = QRect(50, 50, 100, 80)

    def _overlay(self):
        frame = make_frame(image_size=(300, 300), logical_size=(300, 300))
        overlay = OverlayWindow(frame)
        overlay.set_selection(self.SEL)
        return overlay

    @pytest.mark.parametrize(
        "handle",
        [Handle.TOP_LEFT, Handle.TOP_RIGHT, Handle.BOTTOM_LEFT, Handle.BOTTOM_RIGHT],
    )
    def test_bracket_bounds_are_the_arm_length_straddling_the_corner(self, handle):
        overlay = self._overlay()
        sel = QRectF(self.SEL)
        offset = selectionframe.CORNER_BRACKET_OFFSET
        length = tokens.Metric.CORNER_LEN

        bounds = overlay.selection.bracket_path(handle).boundingRect()

        assert bounds.width() == pytest.approx(length)
        assert bounds.height() == pytest.approx(length)
        expected_left = sel.left() - offset if "left" in handle.value else sel.right() + offset - length
        expected_top = sel.top() - offset if "top" in handle.value else sel.bottom() + offset - length
        assert bounds.left() == pytest.approx(expected_left)
        assert bounds.top() == pytest.approx(expected_top)

    def test_bracket_arms_are_painted_at_the_token_thickness(self):
        # Along the top-left bracket's horizontal arm, a row inside the
        # bracket's box should be solid white for exactly CORNER_W pixels
        # before falling back to the (dimmed) background.
        overlay = self._overlay()
        rendered = overlay.grab().toImage()

        box_left = round(overlay.selection.bracket_path(Handle.TOP_LEFT).boundingRect().left())
        white_rows = 0
        for y in range(box_left, box_left + tokens.Metric.CORNER_LEN):
            # Sample a column comfortably inside the arm's length, away from
            # the rounded tip and the inner elbow.
            if pixel(rendered, self.SEL.left() + 15, y) == QColor(255, 255, 255):
                white_rows += 1
        assert white_rows == tokens.Metric.CORNER_W


class TestEdgeHandles:
    """SNX-32: the rounded bar handle centred on each edge."""

    SEL = QRect(50, 50, 100, 80)

    def _overlay(self):
        frame = make_frame(image_size=(300, 300), logical_size=(300, 300))
        overlay = OverlayWindow(frame)
        overlay.set_selection(self.SEL)
        return overlay

    def test_dimensions_match_tokens_and_are_centred_on_the_edge(self):
        overlay = self._overlay()
        sel = QRectF(self.SEL)
        long_, short = tokens.Metric.HANDLE_LONG, tokens.Metric.HANDLE_SHORT

        top = overlay.selection.edge_handle_rect(Handle.TOP)
        assert (top.width(), top.height()) == (long_, short)
        assert top.center().x() == pytest.approx(sel.center().x())

        left = overlay.selection.edge_handle_rect(Handle.LEFT)
        assert (left.width(), left.height()) == (short, long_)
        assert left.center().y() == pytest.approx(sel.center().y())

    def test_handle_is_painted_white_at_its_centre(self):
        overlay = self._overlay()
        rendered = overlay.grab().toImage()

        for handle in (Handle.TOP, Handle.BOTTOM, Handle.LEFT, Handle.RIGHT):
            center = overlay.selection.edge_handle_rect(handle).center()
            sampled = pixel(rendered, round(center.x()), round(center.y()))
            assert sampled == QColor(255, 255, 255), handle


@skip_on_windows(
    "cursor-shape assertions depend on QTest.mouseMove synthesizing a hover "
    "onto the freshly-shown overlay as the OS-active window; Windows enforces "
    "real window activation even under the offscreen QPA platform, so a "
    "window left active by an earlier test in the same process (one shared "
    "QApplication per run) steals it. X11/Wayland's offscreen backend does "
    "not enforce this, which is why it only holds on the target platform."
)
class TestHandleCursors:
    """SNX-32: hovering a handle previews the direction it resizes in."""

    SEL = QRect(50, 50, 100, 80)

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        # These are hover-only moves, which the offscreen platform can route
        # to a stale same-rect window left open by an earlier test -- see
        # `_close_stray_toplevel_windows`. Measured: all ten failed when
        # test_app.py and test_flowbars.py ran first in the same process.
        _close_stray_toplevel_windows()

    def _shown_overlay(self):
        frame = make_frame(image_size=(300, 300), logical_size=(300, 300))
        overlay = OverlayWindow(frame)
        overlay.set_selection(self.SEL)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    @pytest.mark.parametrize(
        "point, handle",
        [
            (QPoint(50, 50), Handle.TOP_LEFT),
            (QPoint(150, 50), Handle.TOP_RIGHT),
            (QPoint(50, 130), Handle.BOTTOM_LEFT),
            (QPoint(150, 130), Handle.BOTTOM_RIGHT),
            (QPoint(100, 50), Handle.TOP),
            (QPoint(100, 130), Handle.BOTTOM),
            (QPoint(50, 90), Handle.LEFT),
            (QPoint(150, 90), Handle.RIGHT),
        ],
    )
    def test_cursor_matches_the_handles_resize_direction(self, point, handle):
        overlay = self._shown_overlay()

        QTest.mouseMove(overlay, point)

        assert overlay.cursor().shape() == HANDLE_CURSORS[handle]

    def test_cursor_resets_away_from_any_handle(self):
        overlay = self._shown_overlay()

        QTest.mouseMove(overlay, QPoint(50, 50))
        assert overlay.cursor().shape() == Qt.CursorShape.SizeFDiagCursor

        QTest.mouseMove(overlay, QPoint(100, 90))  # deep inside the selection
        # Not a handle, but still inside the selection: crosshair, per
        # docs/design/overlay-redesign.md's "Selection frame" cursor table
        # ("crosshair for every tool except the eraser") -- SNX-38 gives
        # this class its first non-handle cursor state.
        assert overlay.cursor().shape() == Qt.CursorShape.CrossCursor

    def test_cursor_resets_to_arrow_outside_the_selection(self):
        overlay = self._shown_overlay()

        QTest.mouseMove(overlay, QPoint(50, 50))
        assert overlay.cursor().shape() == Qt.CursorShape.SizeFDiagCursor

        # Outside the selection *and* clear of every other chrome widget --
        # (10, 10) used to qualify, but SNX-46's HintHUD spans the window's
        # full width for its own HUD_H=44px strip whenever hints are on
        # (SNX-65 turned that off by default, but this must hold for either
        # state), so a move there could land on that child widget instead of
        # reaching this one's own mouseMoveEvent at all (Qt delivers it to
        # whichever widget is actually under the point), leaving this cursor
        # stuck rather than unset. (280, 280) sits below the HUD, below the
        # floating bar, and outside the selection, so it actually exercises
        # this widget's own cursor-reset branch regardless of the HUD's
        # visibility.
        QTest.mouseMove(overlay, QPoint(280, 280))
        assert overlay.cursor().shape() == Qt.CursorShape.ArrowCursor


class TestReframing:
    """SNX-33: dragging a handle re-frames the live selection, per
    docs/design/overlay-redesign.md's "Re-framing" section -- with the
    ticket's one deliberate deviation from that spec: the minimum size is
    16x16 (`tokens.Metric.SEL_MIN_W/H`), not the spec's 200x140.
    """

    def _overlay(self, size=(400, 400)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        return overlay

    def _drag(self, overlay, press_pos, move_pos):
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=press_pos)
        QTest.mouseMove(overlay, move_pos)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=move_pos)

    def test_dragging_an_edge_handle_moves_only_that_edge(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(100, 100, 150, 100))
        press = overlay.selection.edge_handle_rect(Handle.TOP).center().toPoint()

        self._drag(overlay, press, QPoint(175, 60))

        sel = overlay.selection.rect
        # Top moved to the drag target; every other edge -- in particular
        # the opposite (bottom) edge -- is exactly where it started.
        assert (sel.x(), sel.y()) == (100, 60)
        assert (sel.width(), sel.height()) == (150, 140)

    def test_dragging_a_corner_moves_both_its_edges_opposite_corner_fixed(self):
        # A generous window, so the floating-bar clamp (covered on its own
        # below) doesn't also kick in here and muddy what this test is
        # checking.
        overlay = self._overlay(size=(500, 500))
        overlay.set_selection(QRect(100, 100, 150, 100))
        press = overlay.selection.corner_hit_rect(Handle.BOTTOM_RIGHT).center().toPoint()

        self._drag(overlay, press, QPoint(320, 280))

        sel = overlay.selection.rect
        # Top-left corner (the anchor for a bottom-right drag) is untouched.
        assert (sel.x(), sel.y()) == (100, 100)
        assert (sel.width(), sel.height()) == (220, 180)

    def test_drag_cannot_shrink_below_the_minimum_size_in_tokens(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(100, 100, 150, 100))
        press = overlay.selection.edge_handle_rect(Handle.RIGHT).center().toPoint()

        # Dragged well past the left (anchor) edge, which would invert the
        # rect if nothing stopped it.
        self._drag(overlay, press, QPoint(50, 150))

        sel = overlay.selection.rect
        assert sel.x() == 100  # anchor edge never moved
        assert sel.width() == tokens.Metric.SEL_MIN_W == 16

    def test_drag_keeps_the_selection_clear_of_the_left_edge(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(100, 100, 150, 100))
        press = overlay.selection.corner_hit_rect(Handle.TOP_LEFT).center().toPoint()

        self._drag(overlay, press, QPoint(-50, -50))

        sel = overlay.selection.rect
        assert sel.x() == 0  # x >= 0
        # y >= 52 (clear of the hint HUD) only applies while hints are on;
        # this overlay's default is now off (SNX-65), so the top edge is
        # free to reach 0 -- see TestReframingClearsTheShownHUD for the
        # hints_enabled=True case that still clamps to _TOP_CLEARANCE.
        assert sel.y() == 0

    def test_drag_keeps_the_selection_inside_the_window(self):
        overlay = self._overlay(size=(400, 400))
        overlay.set_selection(QRect(100, 100, 150, 100))
        press = overlay.selection.corner_hit_rect(Handle.BOTTOM_RIGHT).center().toPoint()

        self._drag(overlay, press, QPoint(900, 900))

        sel = overlay.selection.rect
        assert sel.x() + sel.width() <= overlay.width()
        assert sel.y() + sel.height() <= overlay.height()

    def test_the_bottom_edge_reaches_the_bottom_of_the_window(self):
        # It used to stop 130px short, holding room for the floating bar
        # below -- so a snip could never reach the bottom of the screen.
        # The bar now moves inside or above the selection instead.
        overlay = self._overlay(size=(400, 400))
        overlay.set_selection(QRect(100, 100, 150, 100))
        press = overlay.selection.edge_handle_rect(Handle.BOTTOM).center().toPoint()

        self._drag(overlay, press, QPoint(175, 399))

        sel = overlay.selection.rect
        assert sel.y() + sel.height() >= overlay.height() - 1


class TestHandlePressDoesNotStartAStroke:
    """SNX-33: "Handle presses must not start a stroke -- stop event
    propagation at the handle." OverlayWindow has no drawing/ink of its own
    yet (a later ticket), so this asserts the boundary the spec calls for:
    a handle hit is consumed as a resize and nothing else, while a miss
    leaves no resize state behind for a future stroke-start to trip over.
    """

    def _overlay(self):
        frame = make_frame(image_size=(300, 300), logical_size=(300, 300))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(50, 50, 100, 80))
        return overlay

    def test_press_on_a_handle_starts_a_resize_not_a_stroke(self):
        overlay = self._overlay()
        press = overlay.selection.corner_hit_rect(Handle.TOP_LEFT).center().toPoint()

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=press)

        assert overlay.reframing.handle is Handle.TOP_LEFT

        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=press)
        assert overlay.reframing.handle is None

    def test_press_away_from_every_handle_starts_no_resize(self):
        overlay = self._overlay()
        original = QRect(overlay.selection.rect)

        QTest.mousePress(
            overlay, Qt.MouseButton.LeftButton, pos=QPoint(100, 90)
        )  # deep inside the selection, nowhere near a handle

        assert overlay.reframing.handle is None
        assert overlay.selection.rect == original


class TestRegionDragToCreate:
    """SNX-57: Region -- the default mode, and the only one with no picking
    flag of its own -- gets the same "drag on an empty overlay" starting
    point Window and Full screen each already have. Before this,
    `mousePressEvent` treated a press with no selection yet as a no-op for
    every tool, per its own comment, so Region -- the mode the whole tool
    is for -- had no way to ever produce a first selection at all.
    """

    def _overlay(self, size=(400, 400)):
        frame = make_frame(image_size=size, logical_size=size)
        return OverlayWindow(frame)

    def _drag(self, overlay, press_pos, move_pos):
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=press_pos)
        QTest.mouseMove(overlay, move_pos)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=move_pos)

    def test_drag_on_a_fresh_overlay_creates_a_selection_that_follows_the_cursor(self):
        overlay = self._overlay()
        assert overlay.selection.rect is None

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))
        QTest.mouseMove(overlay, QPoint(150, 120))

        # Still mid-drag, not yet released, but already visible and
        # tracking the cursor, per "follows the cursor... during the drag."
        assert overlay.selection.rect == QRect(50, 50, 100, 70)

        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(150, 120))

        assert overlay.selection.rect == QRect(50, 50, 100, 70)

    def test_release_commits_the_selection_and_shows_bar_chips_and_handles(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        self._drag(overlay, QPoint(50, 50), QPoint(150, 120))

        assert overlay.selection.rect == QRect(50, 50, 100, 70)
        assert overlay.bar.isVisible()
        # The dimension chip reads live off `selection.rect` -- confirming it
        # reports this selection's own size is what "chips appear" reduces
        # to, since the chip itself is painted, not a separately-gated
        # child widget.
        size_text, _marks_text = overlay.chips.dimension_texts()
        assert size_text == "100 × 70"
        # A handle now hit-tests against the freshly-created selection, the
        # same corner-bracket geometry every other mode's selection gets.
        corner = overlay.selection.corner_hit_rect(Handle.BOTTOM_RIGHT).center()
        assert overlay.selection.handle_at(corner) is Handle.BOTTOM_RIGHT

    def test_selection_created_by_a_drag_can_then_be_reframed_by_its_handles(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(100, 100, 150, 100))
        press = overlay.selection.corner_hit_rect(Handle.TOP_LEFT).center().toPoint()

        self._drag(overlay, press, QPoint(60, 60))

        sel = overlay.selection.rect
        # Bottom-right corner (the anchor for a top-left drag) is untouched
        # -- exactly `TestReframing`'s own re-framing assertions, run here
        # against a selection this ticket's own drag produced rather than
        # one seeded directly via `set_selection`.
        assert (sel.x(), sel.y()) == (60, 60)
        assert (sel.width(), sel.height()) == (190, 140)

    def test_drag_below_the_minimum_size_leaves_no_selection(self):
        overlay = self._overlay()

        # 5x4: under both tokens.Metric.SEL_MIN_W and SEL_MIN_H (16x16).
        self._drag(overlay, QPoint(50, 50), QPoint(55, 54))

        assert overlay.selection.rect is None

    def test_plain_click_with_no_movement_leaves_no_selection(self):
        overlay = self._overlay()

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))

        assert overlay.selection.rect is None

    def test_press_on_an_existing_selections_handle_resizes_it_not_a_new_drag(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(50, 50, 100, 80))
        press = overlay.selection.corner_hit_rect(Handle.TOP_LEFT).center().toPoint()

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=press)

        # A handle hit is a resize, never a Region drag-to-create -- the
        # press-time state proves which of the two `mousePressEvent` chose.
        assert overlay.reframing.handle is Handle.TOP_LEFT
        assert overlay.region_drag.anchor is None

        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=press)

        # The original selection survives (aside from the resize itself),
        # rather than being replaced by a fresh drag-created rect.
        assert overlay.selection.rect is not None


class TestKeyboardNudge:
    """#88 AC: arrows move the selection one logical pixel (Shift: ten);
    Alt+arrow resizes it instead, from the bottom-right corner, stopping at
    the same minimum a drag stops at; movement clamps to the desktop edge
    exactly as a drag does; nothing moves while a text mark is being typed
    into.

    Every assertion here reads `overlay.selection.rect`, a plain `QRect` in
    this window's own logical coordinate space (the class docstring's
    "window coordinates") -- nothing in `reframing.nudge` ever touches an
    image or a physical pixel, so a press moving it by exactly one unit
    here is already one *logical* pixel at any display scale. This file's
    `QT_SCALE_FACTOR=1.5` run (CONTRIBUTING.md) exercises these same
    assertions unchanged, which is what "at 1.0 and 1.5" comes down to for
    a path with no scale factor anywhere in it to get wrong.
    """

    def _overlay(self, size=(400, 400), selection=QRect(100, 100, 150, 100)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.set_selection(selection)
        return overlay

    def test_right_moves_one_logical_pixel(self):
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_Right)

        sel = overlay.selection.rect
        assert (sel.x(), sel.y()) == (101, 100)
        assert (sel.width(), sel.height()) == (150, 100)

    def test_all_four_arrows_move_one_pixel_each(self):
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_Left)
        QTest.keyClick(overlay, Qt.Key.Key_Down)
        QTest.keyClick(overlay, Qt.Key.Key_Left)
        QTest.keyClick(overlay, Qt.Key.Key_Up)

        sel = overlay.selection.rect
        assert (sel.x(), sel.y()) == (98, 100)
        assert (sel.width(), sel.height()) == (150, 100)

    def test_shift_arrow_moves_ten(self):
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)

        sel = overlay.selection.rect
        assert (sel.x(), sel.y()) == (100, 110)

    def test_alt_right_grows_from_the_bottom_right_corner(self):
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)

        sel = overlay.selection.rect
        assert (sel.x(), sel.y()) == (100, 100)  # top-left anchor unmoved
        assert (sel.width(), sel.height()) == (151, 100)

    def test_alt_left_shrinks_from_the_bottom_right_corner(self):
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)

        sel = overlay.selection.rect
        assert (sel.x(), sel.y()) == (100, 100)
        assert (sel.width(), sel.height()) == (149, 100)

    def test_alt_shift_resizes_by_ten(self):
        overlay = self._overlay()

        QTest.keyClick(
            overlay,
            Qt.Key.Key_Down,
            Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier,
        )

        sel = overlay.selection.rect
        assert (sel.width(), sel.height()) == (150, 110)

    def test_alt_arrow_stops_at_the_same_minimum_a_drag_stops_at(self):
        overlay = self._overlay(selection=QRect(100, 100, 18, 100))

        for _ in range(3):
            QTest.keyClick(overlay, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)

        sel = overlay.selection.rect
        assert sel.x() == 100  # top-left anchor never moves for this handle
        assert sel.width() == tokens.Metric.SEL_MIN_W == 16

    def test_move_is_clamped_at_the_top_left_edge(self):
        overlay = self._overlay(selection=QRect(5, 5, 150, 100))

        for _ in range(20):
            QTest.keyClick(overlay, Qt.Key.Key_Left)
        for _ in range(20):
            QTest.keyClick(overlay, Qt.Key.Key_Up)

        sel = overlay.selection.rect
        assert (sel.x(), sel.y()) == (0, 0)
        assert (sel.width(), sel.height()) == (150, 100)  # size untouched by a plain move

    def test_move_is_clamped_at_the_bottom_right_edge(self):
        overlay = self._overlay(size=(200, 200), selection=QRect(150, 150, 40, 40))

        for _ in range(20):
            QTest.keyClick(overlay, Qt.Key.Key_Right)
        for _ in range(20):
            QTest.keyClick(overlay, Qt.Key.Key_Down)

        sel = overlay.selection.rect
        assert sel.x() == overlay.width() - sel.width() == 160
        assert sel.y() == overlay.height() - sel.height() == 160

    def test_a_selection_cannot_be_walked_off_the_desk(self):
        # A whole desktop's worth of presses in one direction: whatever the
        # window's size, this must still land exactly on the far edge, not
        # past it.
        overlay = self._overlay(size=(150, 150), selection=QRect(0, 0, 50, 50))

        for _ in range(50):
            QTest.keyClick(overlay, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)

        sel = overlay.selection.rect
        assert sel.x() + sel.width() == overlay.width()

    def test_the_size_chip_updates_from_a_nudge_without_a_mouse_release(self):
        overlay = self._overlay()
        before, _ = overlay.chips.dimension_texts()
        assert before == "150 × 100"

        QTest.keyClick(overlay, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)

        after, _ = overlay.chips.dimension_texts()
        assert after == "151 × 100"

    def test_nothing_moves_while_typing_into_a_text_mark(self):
        # Mirrors TestKeyboardToolShortcuts's/`?`'s own suppression cases:
        # a QLineEdit given focus via setFocus() is enough for
        # _shortcuts_suppressed() to see, without the window ever being
        # shown.
        overlay = self._overlay()
        before = QRect(overlay.selection.rect)
        label = QLineEdit(overlay)
        label.setFocus()

        QTest.keyClick(overlay, Qt.Key.Key_Right)
        QTest.keyClick(overlay, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
        QTest.keyClick(overlay, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)

        assert overlay.selection.rect == before


class TestPressOutsideStartsANewSelection:
    """A press on the dimmed area outside the current selection begins a
    fresh region drag.

    It used to be a no-op, which left Esc as the only way out of a
    selection placed slightly wrong -- and Esc cancels the whole snip,
    frozen frame included, so a misplaced drag cost the entire capture.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay(self) -> OverlayWindow:
        frame = make_frame(image_size=(800, 600), logical_size=(800, 600))
        overlay = OverlayWindow(frame)
        overlay.setGeometry(0, 0, 800, 600)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def _drag(self, overlay, start: QPoint, end: QPoint) -> None:
        QTest.mousePress(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start
        )
        for step in (0.5, 1.0):
            QTest.mouseMove(
                overlay,
                QPoint(
                    round(start.x() + (end.x() - start.x()) * step),
                    round(start.y() + (end.y() - start.y()) * step),
                ),
            )
        QTest.mouseRelease(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end
        )

    def test_a_second_drag_outside_the_first_replaces_the_selection(self):
        overlay = self._overlay()
        self._drag(overlay, QPoint(80, 80), QPoint(280, 230))
        assert overlay.selection.rect == QRect(80, 80, 200, 150)

        self._drag(overlay, QPoint(450, 350), QPoint(650, 500))

        assert overlay.selection.rect == QRect(450, 350, 200, 150)

    def test_the_new_selection_can_be_dragged_back_over_the_old_one(self):
        overlay = self._overlay()
        self._drag(overlay, QPoint(400, 300), QPoint(600, 450))

        # Starts outside the existing selection, finishes across it.
        self._drag(overlay, QPoint(100, 100), QPoint(500, 380))

        assert overlay.selection.rect == QRect(100, 100, 400, 280)

    def test_a_press_inside_the_selection_still_draws_rather_than_restarting(self):
        overlay = self._overlay()
        self._drag(overlay, QPoint(100, 100), QPoint(500, 400))
        before = QRect(overlay.selection.rect)
        overlay.bar.select_tool("arrow")

        self._drag(overlay, QPoint(200, 200), QPoint(300, 300))

        assert overlay.selection.rect == before, "a stroke must not restart the selection"
        assert overlay.ink.marks, "the stroke should have been committed"

    def test_marks_survive_starting_a_new_selection(self):
        # Marks are in window coordinates, so a new selection must not
        # destroy them -- Ctrl+Z could not bring them back.
        overlay = self._overlay()
        self._drag(overlay, QPoint(100, 100), QPoint(500, 400))
        overlay.bar.select_tool("arrow")
        self._drag(overlay, QPoint(200, 200), QPoint(300, 300))
        marks_before = len(overlay.ink.marks)
        assert marks_before

        self._drag(overlay, QPoint(600, 450), QPoint(700, 550))

        assert len(overlay.ink.marks) == marks_before

    def test_dragging_a_handle_still_resizes_instead_of_restarting(self):
        overlay = self._overlay()
        self._drag(overlay, QPoint(100, 100), QPoint(400, 300))
        handle = overlay.selection.corner_hit_rect(Handle.BOTTOM_RIGHT).center().toPoint()

        self._drag(overlay, handle, QPoint(500, 400))

        assert overlay.selection.rect.topLeft() == QPoint(100, 100), "resize, not restart"
        assert overlay.selection.rect.width() > 300


class TestTheCursorInvitesTheDrag:
    """With nothing selected the frozen frame takes a drag whatever mode is
    showing. Picking a mode no longer arms it (#66), so the crosshair is up
    from the moment the overlay opens, and the row keeps its own arrow.
    """

    def _overlay(self, size=(1200, 800)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.setGeometry(0, 0, *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_an_overlay_opens_on_a_crosshair(self):
        overlay = self._overlay()

        assert overlay.chooser.phase == "choosing"
        assert overlay.cursor().shape() == Qt.CursorShape.CrossCursor

    def test_the_row_keeps_an_ordinary_arrow(self):
        # The row is a thing to click, not an area to drag across.
        overlay = self._overlay()

        assert overlay.chooser.row.cursor().shape() == Qt.CursorShape.ArrowCursor

    def test_picking_region_keeps_the_crosshair_and_the_row(self):
        overlay = self._overlay()

        overlay.chooser.set_mode("Region")

        assert overlay.chooser.phase == "choosing"
        assert overlay.cursor().shape() == Qt.CursorShape.CrossCursor

    def test_a_selection_takes_the_cursor_back_over(self):
        # Once there is a rectangle, the handle and inside-the-selection
        # rules own the pointer; the idle crosshair must not override them.
        overlay = self._overlay()
        overlay.chooser.set_mode("Region")

        overlay.set_selection(QRect(100, 100, 300, 200))
        overlay.apply_idle_cursor()

        assert overlay.cursor().shape() == Qt.CursorShape.ArrowCursor


class TestASelectionStaysOnThePicture:
    """A drag carried past the edge of the screen kept growing: the snip
    came out larger than what was photographed, padded with black."""

    def _overlay(self, qapp):
        overlay = OverlayWindow(make_frame(image_size=(200, 200), logical_size=(200, 200)))
        overlay.resize(200, 200)
        return overlay

    def test_a_rectangle_past_the_edge_is_cut_back_to_it(self, qapp):
        overlay = self._overlay(qapp)

        overlay.set_selection(QRect(150, 120, 400, 300))

        assert QRect(overlay.selection.rect) == QRect(150, 120, 50, 80)

    def test_one_that_starts_before_the_corner_is_cut_back_too(self, qapp):
        overlay = self._overlay(qapp)

        overlay.set_selection(QRect(-40, -30, 100, 100))

        assert QRect(overlay.selection.rect) == QRect(0, 0, 60, 70)

    def test_the_exported_image_is_only_what_was_pictured(self, qapp):
        overlay = self._overlay(qapp)
        overlay.set_selection(QRect(150, 120, 400, 300))

        image = overlay.delivery.rendered_image()

        assert (image.width(), image.height()) == (50, 80)
        assert image.pixelColor(49, 79) == QColor(BASE_COLOR)

    def test_a_rectangle_inside_is_left_exactly_alone(self, qapp):
        overlay = self._overlay(qapp)

        overlay.set_selection(QRect(20, 30, 100, 90))

        assert overlay.selection.rect == QRect(20, 30, 100, 90)


class TestARegionDragCanBeCancelled:
    """Right-click and Escape both call a region drag off. A right-click
    used to commit the box as it stood -- with Instant, capturing it and
    closing -- and Escape cleared a box the next mouse move drew again."""

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _dragging_overlay(self, outcome="edit"):
        frame = make_frame(image_size=(800, 600), logical_size=(800, 600))
        overlay = OverlayWindow(frame)
        overlay.setGeometry(0, 0, 800, 600)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.chooser.set_after(outcome)
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
        _send_move(overlay, QPoint(400, 350), Qt.MouseButton.LeftButton)
        assert overlay.selection.rect == QRect(100, 100, 300, 250)
        return overlay

    def test_a_right_click_drops_the_box(self):
        overlay = self._dragging_overlay()

        QTest.mousePress(overlay, Qt.MouseButton.RightButton, pos=QPoint(400, 350))

        assert overlay.selection.rect is None
        assert not overlay.bar.isVisible()
        assert overlay.chooser.phase == "choosing"

    def test_a_right_click_with_instant_captures_nothing(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay = self._dragging_overlay(outcome="instant")

        QTest.mousePress(overlay, Qt.MouseButton.RightButton, pos=QPoint(400, 350))

        assert copied == []
        assert overlay.isVisible()

    def test_the_box_stays_gone_after_a_right_click(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay = self._dragging_overlay(outcome="instant")
        QTest.mousePress(overlay, Qt.MouseButton.RightButton, pos=QPoint(400, 350))

        _send_move(overlay, QPoint(450, 400), Qt.MouseButton.LeftButton)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(450, 400))

        assert overlay.selection.rect is None
        assert copied == []

    def test_escape_drops_the_box_and_a_move_does_not_bring_it_back(self):
        overlay = self._dragging_overlay()

        QTest.keyClick(overlay, Qt.Key.Key_Escape)
        _send_move(overlay, QPoint(450, 400), Qt.MouseButton.LeftButton)

        assert overlay.selection.rect is None
        assert overlay.isVisible()

    def test_a_new_drag_works_after_a_cancelled_one(self):
        overlay = self._dragging_overlay()
        QTest.keyClick(overlay, Qt.Key.Key_Escape)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(400, 350))

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(200, 300))
        _send_move(overlay, QPoint(300, 420), Qt.MouseButton.LeftButton)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(300, 420))

        assert overlay.selection.rect == QRect(200, 300, 100, 120)
