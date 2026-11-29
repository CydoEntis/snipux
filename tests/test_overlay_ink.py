"""Drawing on the overlay, and taking it back."""

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QSizeF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from snipux.capture import Frame
from snipux.shapes import (
    Arrow,
    Blur,
    Callout,
    Ellipse,
    Highlighter,
    Line,
    Pen,
    Pixelate,
    Rectangle,
    StepMarker,
    Text,
)
from snipux.marks import ToolStyles
from snipux.overlay import OverlayWindow
from snipux.overlay.selectionframe import Handle
from snipux.popovers import StylePopover

from overlay_support import _send_mouse, make_frame, pixel, qapp


class TestEraserTool:
    """SNX-38: per-shape hit-testing itself lives on `Shape` (shapes.py --
    see TestShapeHitTest in test_shapes.py); this class covers how
    OverlayWindow wires that into a click. SNX-70 folds erase_at's own
    undo into the general undo/redo stack (TestUndoRedoClear below covers
    that fold in full); the erase_at-specific mechanics -- which mark a
    click removes, a miss being a safe no-op -- stay here.
    """

    RED = QColor(255, 0, 0)
    BLUE = QColor(0, 0, 255)

    def _mark(self, start, end, colour=None):
        return Rectangle(
            colour=colour or self.RED, stroke_width=6, start=QPointF(*start), end=QPointF(*end)
        )

    def _overlay(self, selection=QRect(0, 0, 200, 200)):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(selection)
        return overlay

    def test_click_with_eraser_active_removes_the_topmost_hit_mark(self):
        overlay = self._overlay()
        bottom = self._mark((20, 20), (80, 80), colour=self.RED)
        top = self._mark((20, 20), (80, 80), colour=self.BLUE)  # coincides with `bottom`
        overlay.ink.add(bottom)
        overlay.ink.add(top)
        overlay.tools.set_eraser_active(True)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 50))

        # Both marks sit under the click; only the last-drawn (topmost) one
        # is gone -- draw order, per the ticket, not add order coincidence.
        assert overlay.ink.marks == (bottom,)

    def test_click_with_eraser_inactive_removes_nothing(self):
        overlay = self._overlay()
        mark = self._mark((20, 20), (80, 80))
        overlay.ink.add(mark)
        # set_eraser_active is never called: default state is inactive.

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 50))

        assert overlay.ink.marks == (mark,)

    def test_click_on_empty_space_with_eraser_active_removes_nothing_and_does_not_raise(self):
        overlay = self._overlay()
        mark = self._mark((20, 20), (80, 80))
        overlay.ink.add(mark)
        overlay.tools.set_eraser_active(True)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(150, 150))

        assert overlay.ink.marks == (mark,)

    def test_erase_at_returns_none_on_a_miss(self):
        overlay = self._overlay()
        overlay.ink.add(self._mark((20, 20), (80, 80)))

        assert overlay.ink.erase_at(QPointF(150, 150)) is None
        assert len(overlay.ink.marks) == 1

    def test_erase_at_leaves_undo_available(self):
        # SNX-70: erasing used to land in its own private slot
        # (`undo_erase`) that neither Ctrl+Z nor the bar's Undo button ever
        # reached -- can_undo staying False right after an erase was the
        # bug. See TestUndoRedoClear for the full undo/redo round trip.
        overlay = self._overlay()
        overlay.ink.add(self._mark((20, 20), (80, 80)))

        overlay.ink.erase_at(QPointF(20, 50))

        assert overlay.ink.can_undo

    @pytest.mark.parametrize(
        "mark, hit_point",
        [
            # Ellipse: the bounding box's own left border, vertically
            # centred -- same probe Rectangle's own hit-testing already
            # relies on elsewhere in this file.
            (
                Ellipse(colour=RED, stroke_width=6, start=QPointF(20, 20), end=QPointF(80, 80)),
                QPoint(20, 50),
            ),
            # Line has no left border to speak of -- its own diagonal is
            # the only place a click can land on it.
            (
                Line(colour=RED, stroke_width=6, start=QPointF(20, 20), end=QPointF(80, 80)),
                QPoint(50, 50),
            ),
        ],
    )
    def test_click_with_eraser_active_removes_a_restored_tools_mark(self, mark, hit_point):
        # SNX-64 restored Ellipse and Line: the eraser reaches their marks
        # through the overlay, not only through shapes.py's own hit tests.
        overlay = self._overlay()
        overlay.ink.add(mark)
        overlay.tools.set_eraser_active(True)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=hit_point)

        assert overlay.ink.marks == ()

    def test_cursor_is_a_pointer_over_the_selection_while_the_eraser_is_active(self):
        overlay = self._overlay(selection=QRect(50, 50, 100, 80))
        overlay.tools.set_eraser_active(True)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        QTest.mouseMove(overlay, QPoint(100, 90))  # deep inside the selection

        assert overlay.cursor().shape() == Qt.CursorShape.PointingHandCursor


class TestDrawingTools:
    """SNX-52: a press inside the selection starts a mark for whichever
    tool `_bar.active_tool` names; move extends it; release either commits
    it (via shapes.finalize_mark) or discards it if it never reached the
    spec's minimum size. A committed mark takes its colour, stroke,
    fill, line style and -- for a redaction -- strength from the active
    tool's own style (`tools.styles`), and its shape class from the tool, per
    docs/design/overlay-redesign.md's "Drawing".
    """

    def _overlay(self, selection=QRect(0, 0, 200, 200)):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(selection)
        return overlay

    def test_pen_press_move_release_commits_a_polyline(self):
        overlay = self._overlay()
        overlay.bar.select_tool("pen")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(40, 40))
        QTest.mouseMove(overlay, QPoint(60, 30))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(60, 30))

        assert len(overlay.ink.marks) == 1
        mark = overlay.ink.marks[0]
        assert isinstance(mark, Pen)
        assert mark.points == [QPointF(20, 20), QPointF(40, 40), QPointF(60, 30)]

    def test_highlighter_press_move_release_commits_a_polyline(self):
        overlay = self._overlay()
        overlay.bar.select_tool("highlighter")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(50, 50))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))

        assert len(overlay.ink.marks) == 1
        assert isinstance(overlay.ink.marks[0], Highlighter)

    def test_pen_stroke_with_only_a_press_and_release_is_discarded(self):
        # No mouseMoveEvent in between: the stroke never grows past its one
        # anchor point, below finalize_mark's freehand minimum.
        overlay = self._overlay()
        overlay.bar.select_tool("pen")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))

        assert overlay.ink.marks == ()

    def test_arrow_press_move_release_commits_from_press_to_release(self):
        overlay = self._overlay()
        overlay.bar.select_tool("arrow")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))

        assert len(overlay.ink.marks) == 1
        mark = overlay.ink.marks[0]
        assert isinstance(mark, Arrow)
        assert mark.start == QPointF(20, 20)
        assert mark.end == QPointF(80, 60)

    def test_rect_press_move_release_commits_from_press_to_release(self):
        overlay = self._overlay()
        overlay.bar.select_tool("rect")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))

        assert len(overlay.ink.marks) == 1
        mark = overlay.ink.marks[0]
        assert isinstance(mark, Rectangle)
        assert mark.start == QPointF(20, 20)
        assert mark.end == QPointF(80, 60)

    def test_in_progress_rect_is_visible_mid_drag(self):
        # Same stroke width/colour TestOverlayWindowMarks's own painted-mark
        # tests already rely on for a clean, fully-covered sample pixel.
        overlay = self._overlay()
        overlay.bar.select_tool("rect")
        # Solid: the rectangle's seed is dashed, and a dash gap could fall
        # on the pixel sampled.
        overlay.tools.styles.update("rect", colour="#ff0000", size=6, dash="solid", fill="outline")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))

        rendered = overlay.grab().toImage()
        assert pixel(rendered, 20, 40) == QColor("#ff0000")  # left edge of the live preview

        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))

    def test_ellipse_press_move_release_commits_from_press_to_release(self):
        # SNX-64: restored via `_TWO_POINT_MARK_CLASSES`, reached through
        # the shapes family -- see TestFamilyMenuOverlayIntegration -- but the
        # commit itself goes through the exact same press/move/release path
        # rect and arrow already use.
        overlay = self._overlay()
        overlay.bar.select_tool("ellipse")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))

        assert len(overlay.ink.marks) == 1
        mark = overlay.ink.marks[0]
        assert isinstance(mark, Ellipse)
        assert mark.start == QPointF(20, 20)
        assert mark.end == QPointF(80, 60)

    def test_line_press_move_release_commits_from_press_to_release(self):
        overlay = self._overlay()
        overlay.bar.select_tool("line")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))

        assert len(overlay.ink.marks) == 1
        mark = overlay.ink.marks[0]
        assert isinstance(mark, Line)
        assert mark.start == QPointF(20, 20)
        assert mark.end == QPointF(80, 60)

    @pytest.mark.parametrize("tool", ["ellipse", "line"])
    def test_restored_shape_tools_take_colour_and_stroke_from_their_own_style(self, tool):
        overlay = self._overlay()
        overlay.bar.select_tool(tool)
        overlay.tools.styles.update(tool, colour="#38bdf8", size=9)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))

        mark = overlay.ink.marks[0]
        assert mark.colour == QColor("#38bdf8")
        assert mark.stroke_width == 9

    def test_blur_press_move_release_commits_a_blur_shape(self):
        overlay = self._overlay()
        overlay.bar.select_tool("blur")
        overlay.tools.styles.update("blur", strength=12)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))

        assert len(overlay.ink.marks) == 1
        mark = overlay.ink.marks[0]
        assert isinstance(mark, Blur)
        assert not isinstance(mark, Pixelate)
        assert mark.start == QPointF(20, 20)
        assert mark.end == QPointF(80, 60)
        assert mark.strength == 12

    def test_the_pixelate_tool_commits_a_pixelate_shape(self):
        overlay = self._overlay()
        overlay.bar.select_tool("pixelate")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))

        assert isinstance(overlay.ink.marks[0], Pixelate)

    def test_the_blackout_tool_commits_a_blackout(self):
        overlay = self._overlay()
        overlay.bar.select_tool("blackout")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))

        assert type(overlay.ink.marks[0]).__name__ == "Blackout"

    def test_tiny_blur_drag_is_discarded_on_release(self):
        overlay = self._overlay()
        overlay.bar.select_tool("blur")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(21, 21))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(21, 21))

        assert overlay.ink.marks == ()

    def test_step_commits_on_a_click_alone_with_no_drag(self):
        overlay = self._overlay()
        overlay.bar.select_tool("step")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))

        # Committed on the press itself -- never arms a drag to release.
        assert overlay.ink.in_progress is None
        assert len(overlay.ink.marks) == 1
        mark = overlay.ink.marks[0]
        assert isinstance(mark, StepMarker)
        assert mark.point == QPointF(30, 30)
        assert mark.number == 1

        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))

        assert len(overlay.ink.marks) == 1  # release adds nothing further

    def test_text_click_opens_the_label_editor_with_no_mark_yet(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.bar.select_tool("text")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QApplication.processEvents()

        assert overlay.ink.marks == ()
        assert overlay.ink.text_editor.field is not None
        assert not overlay.ink.text_editor.field.isHidden()
        assert overlay.ink.text_editor.field.placeholderText() == "Label"

        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))

    def test_text_commits_once_typed_and_editing_finishes(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.bar.select_tool("text")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QApplication.processEvents()
        QTest.keyClicks(overlay.ink.text_editor.field, "hello")
        QTest.keyClick(overlay.ink.text_editor.field, Qt.Key.Key_Return)

        assert len(overlay.ink.marks) == 1
        mark = overlay.ink.marks[0]
        assert isinstance(mark, Text)
        assert mark.text == "hello"
        assert mark.point == QPointF(30, 30)
        assert overlay.ink.text_editor.field.isHidden()

    def test_text_editing_finished_with_nothing_typed_commits_no_mark(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.bar.select_tool("text")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QApplication.processEvents()
        QTest.keyClick(overlay.ink.text_editor.field, Qt.Key.Key_Return)

        assert overlay.ink.marks == ()

    def test_second_label_click_commits_the_first_instead_of_discarding_it(self):
        # SNX-77: clicking to place a second label used to clear() the
        # shared QLineEdit before editingFinished ever got a chance to
        # commit the first one -- nothing forced focus away from the field
        # on this path (unlike a toolbar click), so the first label's text
        # was simply wiped. Placing several labels in a row is the ordinary
        # way to annotate a screenshot, so both must survive.
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.bar.select_tool("text")
        overlay.tools.styles.update("text", colour="#123456", size=5)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QApplication.processEvents()
        QTest.keyClicks(overlay.ink.text_editor.field, "first")

        # Changed before the second click, so the assertions below can tell
        # apart "the first label kept its own colour/size" from "it silently
        # picked up whatever the text tool's style holds at commit time."
        overlay.tools.styles.update("text", colour="#abcdef", size=12)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 80))
        QApplication.processEvents()
        QTest.keyClicks(overlay.ink.text_editor.field, "second")
        QTest.keyClick(overlay.ink.text_editor.field, Qt.Key.Key_Return)

        assert len(overlay.ink.marks) == 2
        first, second = overlay.ink.marks
        assert isinstance(first, Text)
        assert isinstance(second, Text)
        assert first.text == "first"
        assert second.text == "second"
        # The first label keeps the position and styling it was typed at,
        # not the second click's.
        assert first.point == QPointF(30, 30)
        assert first.colour == QColor("#123456")
        assert first.stroke_width == 5
        assert second.point == QPointF(80, 80)
        assert second.colour == QColor("#abcdef")
        assert second.stroke_width == 12

    def test_text_label_focus_also_suppresses_shortcuts(self):
        # The other half of SNX-47's suppression AC (see
        # TestKeyboardShortcutSuppression), now against the real text-tool
        # editor this ticket wires up rather than a bare stand-in QLineEdit.
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.bar.select_tool("text")
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
        QApplication.processEvents()

        QTest.keyClick(overlay, Qt.Key.Key_P)

        assert overlay.bar.active_tool == "text"  # the "P" shortcut never fired

        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))

    def test_callout_drag_opens_the_label_editor_with_no_mark_yet(self):
        # Unlike Rectangle/Arrow, a callout's drag alone does not commit --
        # see Callout's own docstring for why body/tail/text have to land
        # in the store together, as one undo step.
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.bar.select_tool("callout")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))
        QApplication.processEvents()

        assert overlay.ink.marks == ()
        assert overlay.ink.text_editor.field is not None
        assert not overlay.ink.text_editor.field.isHidden()

    def test_callout_commits_once_typed_and_editing_finishes(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.bar.select_tool("callout")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))
        QApplication.processEvents()
        QTest.keyClicks(overlay.ink.text_editor.field, "Click here")
        QTest.keyClick(overlay.ink.text_editor.field, Qt.Key.Key_Return)

        assert len(overlay.ink.marks) == 1
        mark = overlay.ink.marks[0]
        assert isinstance(mark, Callout)
        assert mark.text == "Click here"
        assert mark.start == QPointF(20, 20)  # the drag's own start -- the tail's tip
        assert mark.end == QPointF(80, 60)
        assert overlay.ink.text_editor.field.isHidden()

    def test_callout_with_nothing_typed_still_commits_body_and_tail(self):
        # Unlike a bare Text label, an empty callout is still a real mark:
        # the drag already placed a visible body and tail, so committing it
        # is not conditioned on typing anything into it.
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.bar.select_tool("callout")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))
        QApplication.processEvents()
        QTest.keyClick(overlay.ink.text_editor.field, Qt.Key.Key_Return)

        assert len(overlay.ink.marks) == 1
        mark = overlay.ink.marks[0]
        assert isinstance(mark, Callout)
        assert mark.text == ""

    def test_callout_abandon_discards_the_half_typed_word_not_the_mark(self):
        # SNX-79's Escape-abandons-a-label rule, applied to Callout: the
        # word being typed is discarded, but the body and tail the drag
        # already placed are not -- see Callout's own docstring for why
        # this differs from a bare Text label, which never commits at all
        # without a click landing outside it first.
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.bar.select_tool("callout")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))
        QApplication.processEvents()
        QTest.keyClicks(overlay.ink.text_editor.field, "a draft nobody wants")

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert len(overlay.ink.marks) == 1
        assert overlay.ink.marks[0].text == ""

    def _draw_callout(self, overlay, start=QPoint(20, 20), end=QPoint(80, 60)):
        overlay.bar.select_tool("callout")
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(overlay, end)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)
        QApplication.processEvents()

    def test_escape_with_nothing_typed_keeps_the_callout(self):
        # Hiding the field says `editingFinished` only once something has
        # been typed, so an untouched one took the callout with it.
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        self._draw_callout(overlay)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        [mark] = overlay.ink.marks
        assert isinstance(mark, Callout)
        assert mark.text == ""
        assert overlay.ink.text_editor.field.isHidden()

    def test_a_callout_is_painted_while_its_text_is_typed(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        before = overlay.grab(QRect(20, 20, 60, 40)).toImage()
        painted = []
        self._draw_callout(overlay)
        pending = overlay.ink.pending_callout
        pending.draw = lambda painter: painted.append(Callout.draw(pending, painter))

        after = overlay.grab(QRect(20, 20, 60, 40)).toImage()

        assert painted
        assert after != before
        assert overlay.ink.marks == ()

    def test_a_second_callout_leaves_the_first_one_a_mark(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        self._draw_callout(overlay)
        first = overlay.ink.pending_callout

        self._draw_callout(overlay, QPoint(24, 90), QPoint(84, 130))

        [mark] = overlay.ink.marks
        assert mark.start == first.start
        assert overlay.ink.pending_callout is not None

    def test_one_undo_removes_the_whole_callout(self):
        # The whole reason a callout beats an arrow plus a separate label:
        # body, tail and text are one mark, so one undo takes all three.
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.bar.select_tool("callout")

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))
        QApplication.processEvents()
        QTest.keyClicks(overlay.ink.text_editor.field, "hello")
        QTest.keyClick(overlay.ink.text_editor.field, Qt.Key.Key_Return)
        assert len(overlay.ink.marks) == 1

        overlay.ink.undo()

        assert overlay.ink.marks == ()

    def test_press_on_a_handle_resizes_and_commits_no_mark(self):
        overlay = self._overlay(selection=QRect(0, 0, 100, 100))
        overlay.bar.select_tool("pen")
        handle_pos = overlay.selection.edge_handle_rect(Handle.RIGHT).center().toPoint()

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=handle_pos)
        QTest.mouseMove(overlay, handle_pos + QPoint(30, 0))
        QTest.mouseRelease(
            overlay, Qt.MouseButton.LeftButton, pos=handle_pos + QPoint(30, 0)
        )

        assert overlay.ink.marks == ()
        assert overlay.selection.rect.width() != 100  # the resize itself did happen

    def test_committed_mark_takes_the_tools_own_colour_and_stroke(self):
        overlay = self._overlay()
        overlay.bar.select_tool("pen")
        overlay.tools.styles.update("pen", colour="#123456", size=17)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(40, 40))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(40, 40))

        mark = overlay.ink.marks[0]
        assert mark.colour == QColor("#123456")
        assert mark.stroke_width == 17


class TestUndoRedoClear:
    """SNX-39: the general undo/redo/clear stack over `ink.marks`. SNX-70 folds
    the eraser (TestEraserTool above) into this same stack -- `erase_at` no
    longer has a private single-slot undo of its own -- so an erase takes
    its turn in draw order alongside ordinary marks and rides the same
    Ctrl+Z / bar Undo button / redo / commit-clears-redo rules the tests
    below already cover for `add_mark`. SNX-72 folds `clear()` in the same
    way: a clear used to drop `ink.marks` and both stacks outright with no way
    back, and now takes its own turn in the same history instead.
    """

    RED = QColor(255, 0, 0)

    def _mark(self, start, end, colour=None):
        return Rectangle(
            colour=colour or self.RED, stroke_width=4, start=QPointF(*start), end=QPointF(*end)
        )

    def _overlay(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        return overlay

    def test_undo_moves_the_newest_mark_to_the_redo_stack(self):
        overlay = self._overlay()
        first = self._mark((0, 0), (10, 10))
        second = self._mark((20, 20), (30, 30))
        overlay.ink.add(first)
        overlay.ink.add(second)

        overlay.ink.undo()

        assert overlay.ink.marks == (first,)
        assert overlay.ink.can_redo

    def test_undo_and_redo_cover_a_restored_shape_tools_mark(self):
        # SNX-64: undo/redo have no per-shape-type dispatch of their own
        # (see this class's own docstring) -- proving it works for whatever
        # `add_mark` was actually handed, drawn through the real tool
        # rather than a hand-built shapes.Ellipse, is what closes the gap
        # the acceptance criterion asks for.
        overlay = self._overlay()
        overlay.bar.select_tool("ellipse")
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseMove(overlay, QPoint(80, 60))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))
        mark = overlay.ink.marks[0]

        overlay.ink.undo()

        assert overlay.ink.marks == ()
        assert overlay.ink.can_redo

        overlay.ink.redo()

        assert overlay.ink.marks == (mark,)

    def test_redo_returns_the_mark_to_the_same_position_in_draw_order(self):
        overlay = self._overlay()
        first = self._mark((0, 0), (10, 10))
        second = self._mark((20, 20), (30, 30))
        third = self._mark((40, 40), (50, 50))
        overlay.ink.add(first)
        overlay.ink.add(second)
        overlay.ink.add(third)

        overlay.ink.undo()  # third -> redo
        overlay.ink.undo()  # second -> redo
        overlay.ink.redo()  # second back, between first and (undone) third

        assert overlay.ink.marks == (first, second)

    def test_undo_with_nothing_to_undo_is_a_no_op(self):
        overlay = self._overlay()

        overlay.ink.undo()

        assert overlay.ink.marks == ()
        assert not overlay.ink.can_undo

    def test_redo_with_nothing_to_redo_is_a_no_op(self):
        overlay = self._overlay()
        mark = self._mark((0, 0), (10, 10))
        overlay.ink.add(mark)

        overlay.ink.redo()  # nothing has been undone

        assert overlay.ink.marks == (mark,)

    def test_committing_a_new_mark_empties_the_redo_stack(self):
        overlay = self._overlay()
        overlay.ink.add(self._mark((0, 0), (10, 10)))
        overlay.ink.undo()
        assert overlay.ink.can_redo  # one mark sitting on the redo stack

        overlay.ink.add(self._mark((50, 50), (60, 60)))

        assert not overlay.ink.can_redo
        marks_before = overlay.ink.marks
        overlay.ink.redo()  # no-op: the stack this would have popped is gone
        assert overlay.ink.marks == marks_before

    def test_clear_moves_every_mark_to_the_undo_stack(self):
        # SNX-72 AC: "the Undo button is enabled after a clear rather than
        # greyed out."
        overlay = self._overlay()
        overlay.ink.add(self._mark((0, 0), (10, 10)))
        overlay.ink.add(self._mark((20, 20), (30, 30)))

        overlay.ink.clear()

        assert overlay.ink.marks == ()
        assert overlay.ink.can_undo

    def test_clear_still_empties_a_pre_existing_redo_stack(self):
        overlay = self._overlay()
        overlay.ink.add(self._mark((0, 0), (10, 10)))
        overlay.ink.add(self._mark((20, 20), (30, 30)))
        overlay.ink.undo()  # one mark now sits on the redo stack
        assert overlay.ink.can_redo

        overlay.ink.clear()

        assert not overlay.ink.can_redo

    def test_undo_after_clear_restores_every_mark_in_original_order(self):
        # SNX-72 AC: "clearing all annotations can be undone, restoring
        # every mark in its original draw order."
        overlay = self._overlay()
        first = self._mark((0, 0), (10, 10))
        second = self._mark((20, 20), (30, 30))
        overlay.ink.add(first)
        overlay.ink.add(second)

        overlay.ink.clear()
        overlay.ink.undo()

        assert overlay.ink.marks == (first, second)

    def test_redo_re_clears(self):
        # SNX-72 AC: "redo re-clears, so the action round-trips like any
        # other action."
        overlay = self._overlay()
        overlay.ink.add(self._mark((0, 0), (10, 10)))
        overlay.ink.add(self._mark((20, 20), (30, 30)))
        overlay.ink.clear()
        overlay.ink.undo()
        assert overlay.ink.marks != ()

        overlay.ink.redo()

        assert overlay.ink.marks == ()
        assert overlay.ink.can_undo
        assert not overlay.ink.can_redo

    def test_committing_a_mark_after_undoing_a_clear_empties_the_redo_stack(self):
        # SNX-72 AC: "committing a new mark after undoing a clear clears the
        # redo stack, the same rule every other action follows."
        overlay = self._overlay()
        overlay.ink.add(self._mark((0, 0), (10, 10)))
        overlay.ink.clear()
        overlay.ink.undo()
        assert overlay.ink.can_redo  # the clear sitting on the redo stack

        overlay.ink.add(self._mark((50, 50), (60, 60)))

        assert not overlay.ink.can_redo

    def test_clear_with_nothing_to_clear_is_a_no_op(self):
        # SNX-72 AC: "clearing when there is nothing to clear is still a
        # no-op and does not push an empty step onto the stack."
        overlay = self._overlay()

        overlay.ink.clear()

        assert overlay.ink.marks == ()
        assert not overlay.ink.can_undo
        assert not overlay.ink.can_redo

    def test_undo_restores_an_erased_mark_to_its_original_position(self):
        # SNX-70 AC: "erasing a mark leaves undo available, and Ctrl+Z
        # restores it to its original position in draw order."
        overlay = self._overlay()
        first = self._mark((10, 10), (30, 30))
        second = self._mark((40, 40), (60, 60))
        third = self._mark((70, 70), (90, 90))
        overlay.ink.add(first)
        overlay.ink.add(second)
        overlay.ink.add(third)

        erased = overlay.ink.erase_at(QPointF(40, 50))  # `second`'s left border
        assert erased is second
        assert overlay.ink.marks == (first, third)

        overlay.ink.undo()

        # Restored between `first` and `third`, its original draw-order
        # position -- not appended to the end.
        assert overlay.ink.marks == (first, second, third)

    def test_redo_erases_the_mark_again(self):
        # SNX-70 AC: "redo removes it again, so an erase round-trips like
        # any other action."
        overlay = self._overlay()
        mark = self._mark((20, 20), (80, 80))
        overlay.ink.add(mark)
        overlay.ink.erase_at(QPointF(20, 50))
        overlay.ink.undo()
        assert overlay.ink.marks == (mark,)

        overlay.ink.redo()

        assert overlay.ink.marks == ()

    def test_undo_twice_after_draw_then_erase_leaves_neither(self):
        # SNX-70 AC: "an erase takes its turn in order alongside draws, so
        # undoing twice after draw-then-erase leaves neither."
        overlay = self._overlay()
        mark = self._mark((20, 20), (80, 80))
        overlay.ink.add(mark)
        overlay.ink.erase_at(QPointF(20, 50))
        assert overlay.ink.marks == ()

        overlay.ink.undo()  # undoes the erase: mark comes back
        assert overlay.ink.marks == (mark,)
        overlay.ink.undo()  # undoes the draw: mark is gone again

        assert overlay.ink.marks == ()
        assert not overlay.ink.can_undo

    def test_committing_a_mark_after_an_erase_empties_the_redo_stack(self):
        # SNX-70 AC: "committing a new mark after an erase clears the redo
        # stack, the same rule every other action follows."
        overlay = self._overlay()
        mark = self._mark((20, 20), (80, 80))
        overlay.ink.add(mark)
        overlay.ink.erase_at(QPointF(20, 50))
        overlay.ink.undo()
        assert overlay.ink.can_redo  # the erase sitting on the redo stack

        overlay.ink.add(self._mark((100, 100), (120, 120)))

        assert not overlay.ink.can_redo

    def test_no_separate_undo_erase_method_remains(self):
        # SNX-70 AC: "no separate per-tool undo slot remains for the
        # eraser" -- erase_at's own docstring used to point at a private
        # `undo_erase`; it must be gone entirely now that undo() covers it.
        assert not hasattr(OverlayWindow, "undo_erase")


class TestADragEndsWithoutItsRelease:
    """A lost release never leaves a mark stretching. A drag ends on its
    release, on a move with no button held, on a new press and on focus
    leaving the window -- and it ends as it stood at its last move, not as
    it was when its press began.
    """

    LEFT = Qt.MouseButton.LeftButton
    NONE = Qt.MouseButton.NoButton

    def _overlay(self, tool: str | None = "rect") -> OverlayWindow:
        frame = make_frame(image_size=(400, 400), logical_size=(400, 400))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 400, 400))
        if tool is not None:
            overlay.bar.select_tool(tool)
        return overlay

    def _dragged(self) -> OverlayWindow:
        overlay = self._overlay()
        _send_mouse(overlay, "press", QPoint(50, 50), self.LEFT)
        _send_mouse(overlay, "move", QPoint(150, 120), self.LEFT)
        assert overlay.ink.in_progress is not None
        return overlay

    def test_a_move_with_no_button_held_commits_the_mark(self):
        overlay = self._dragged()

        _send_mouse(overlay, "move", QPoint(300, 300), self.NONE)

        assert overlay.ink.in_progress is None
        assert len(overlay.ink.marks) == 1
        # As the drag stood at its last move, not where the pointer went on to.
        assert overlay.ink.marks[0].end == QPointF(150, 120)

    def test_later_movement_no_longer_stretches_it(self):
        overlay = self._dragged()
        _send_mouse(overlay, "move", QPoint(300, 300), self.NONE)

        _send_mouse(overlay, "move", QPoint(380, 380), self.LEFT)

        assert overlay.ink.marks[0].end == QPointF(150, 120)

    def test_a_new_press_ends_the_open_drag_before_starting_its_own(self):
        overlay = self._dragged()

        _send_mouse(overlay, "press", QPoint(250, 250), self.LEFT)

        assert len(overlay.ink.marks) == 1
        assert overlay.ink.marks[0].end == QPointF(150, 120)
        assert overlay.ink.in_progress.start == QPointF(250, 250)

    def test_focus_leaving_the_window_commits_it(self):
        from PyQt6.QtCore import QEvent

        overlay = self._dragged()

        QApplication.sendEvent(overlay, QEvent(QEvent.Type.WindowDeactivate))

        assert overlay.ink.in_progress is None
        assert len(overlay.ink.marks) == 1

    def test_a_lost_release_stops_an_eraser_sweep(self):
        overlay = self._overlay(tool="eraser")
        _send_mouse(overlay, "press", QPoint(200, 200), self.LEFT)
        assert overlay.ink.erasing

        _send_mouse(overlay, "move", QPoint(210, 210), self.NONE)

        assert not overlay.ink.erasing

    def test_a_lost_release_stops_a_reframe(self):
        overlay = self._overlay(tool=None)
        overlay.set_selection(QRect(100, 100, 200, 200))
        _send_mouse(overlay, "press", QPoint(300, 300), self.LEFT)
        assert overlay.reframing.handle is not None
        _send_mouse(overlay, "move", QPoint(320, 320), self.LEFT)
        reframed = QRect(overlay.selection.rect)

        _send_mouse(overlay, "move", QPoint(380, 380), self.NONE)

        assert overlay.reframing.handle is None
        assert overlay.selection.rect == reframed

    def test_a_lost_release_keeps_the_region_its_last_move_drew(self):
        frame = make_frame(image_size=(400, 400), logical_size=(400, 400))
        overlay = OverlayWindow(frame)
        _send_mouse(overlay, "press", QPoint(100, 100), self.LEFT)
        _send_mouse(overlay, "move", QPoint(300, 250), self.LEFT)

        _send_mouse(overlay, "move", QPoint(390, 390), self.NONE)

        assert overlay.region_drag.anchor is None
        assert overlay.selection.rect == QRect(100, 100, 200, 150)


class TestTheHighlighterSnapsToText:
    """A highlighter sweep over text commits as bands fitted to the lines
    (`snipux.textsnap`), read off the frozen frame itself; the style popover's
    snap button switches the tool back to freehand."""

    @staticmethod
    def _text_overlay(scale: int = 1) -> OverlayWindow:
        image = QImage(400 * scale, 120 * scale, QImage.Format.Format_RGB32)
        image.fill(QColor("#ffffff"))
        painter = QPainter(image)
        painter.scale(scale, scale)
        font = QFont()
        font.setPixelSize(18)
        painter.setFont(font)
        painter.setPen(QColor("#202020"))
        painter.drawText(QPointF(20, 40), "several words of text")
        painter.end()
        frame = Frame(image=image, logical_origin=QPointF(0, 0), logical_size=QSizeF(400, 120))
        overlay = OverlayWindow(frame)
        overlay.setGeometry(0, 0, 400, 120)
        overlay.set_selection(QRect(0, 0, 400, 120))
        overlay.bar.select_tool("highlighter")
        return overlay

    @staticmethod
    def _sweep(overlay: OverlayWindow) -> None:
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(40, 38))
        QTest.mouseMove(overlay, QPoint(90, 31))
        QTest.mouseMove(overlay, QPoint(140, 37))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(140, 37))

    def test_a_sweep_over_text_commits_as_a_band_on_the_line(self):
        overlay = self._text_overlay()

        self._sweep(overlay)

        (mark,) = overlay.ink.marks
        assert isinstance(mark, Highlighter)
        (band,) = mark.bands
        # On the line of text, which sits between y=26 and y=45 or so --
        # not wherever the wandering sweep happened to go.
        assert 20 <= band.top() <= 30 and 40 <= band.bottom() <= 50
        assert band.left() <= 22

    def test_the_band_is_in_window_coordinates_on_a_scaled_frame(self):
        # The frame carries twice the pixels; the mark must still be where
        # the text is on screen, not twice as far along.
        at_one = self._text_overlay()
        at_two = self._text_overlay(scale=2)

        self._sweep(at_one)
        self._sweep(at_two)

        (one,) = at_one.ink.marks[0].bands
        (two,) = at_two.ink.marks[0].bands
        assert abs(one.left() - two.left()) <= 2 and abs(one.top() - two.top()) <= 2
        assert abs(one.right() - two.right()) <= 2 and abs(one.bottom() - two.bottom()) <= 2

    def test_freehand_keeps_the_sweep_as_drawn(self):
        overlay = self._text_overlay()
        overlay.tools.styles.update("highlighter", snap="free")

        self._sweep(overlay)

        (mark,) = overlay.ink.marks
        assert mark.bands == []
        assert len(mark.points) >= 3

    def test_the_popover_snap_button_switches_the_tool_to_freehand_and_back(self):
        styles = ToolStyles()
        popover = StylePopover(styles)
        popover.set_tool("highlighter")

        QTest.mouseClick(popover._snap_button, Qt.MouseButton.LeftButton)
        freehand = styles.of("highlighter").snap
        QTest.mouseClick(popover._snap_button, Qt.MouseButton.LeftButton)

        assert (freehand, styles.of("highlighter").snap) == ("free", "text")
        assert popover._snap_button.toolTip() == "Snap to text → click for Freehand"

    def test_only_the_highlighter_offers_the_snap_button(self):
        popover = StylePopover(ToolStyles())

        popover.set_tool("pen")

        assert "snap" not in popover.sections()
