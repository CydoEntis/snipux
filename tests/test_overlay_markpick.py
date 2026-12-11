"""Selecting, moving, resizing and deleting marks on the overlay, and typing a
label with the text bar over it."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import markedit
from snipux.overlay import OverlayWindow, markzones
from snipux.rail import motion
from snipux.shapes import (
    Arrow,
    Blur,
    Pen,
    Rectangle,
    Redact,
    StepMarker,
    Text,
)
from tests.overlay_support import _send_mouse, make_frame, qapp  # noqa: F401

INK = QColor("#ef4444")
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def overlay(monkeypatch):
    monkeypatch.setattr(motion, "ENABLED", False)
    window = OverlayWindow(make_frame(image_size=(800, 600), logical_size=(800, 600)))
    window.resize(800, 600)
    window.show()
    window.set_selection(QRect(20, 100, 760, 480))
    window.tools.styles.reset()
    yield window
    window.ink.text_editor.abandon()
    window.tools.styles.reset()
    window.close()


def rectangle(**changes) -> Rectangle:
    mark = Rectangle(colour=INK, stroke_width=4, start=QPointF(200, 200), end=QPointF(400, 340))
    return replace(mark, **changes)


def label(**changes) -> Text:
    mark = Text(colour=INK, stroke_width=4, point=QPointF(200, 300), text="hello", text_size=22)
    return replace(mark, **changes)


def drag(window, start: QPoint, end: QPoint) -> None:
    QTest.mousePress(window, LEFT, pos=start)
    _send_mouse(window, "move", end, LEFT)
    QTest.mouseRelease(window, LEFT, pos=end)


def click(window, at: QPoint) -> None:
    QTest.mouseClick(window, LEFT, pos=at)


def field(window):
    return window.ink.text_editor.field


class TestGrabZones:
    def test_an_outline_is_held_by_its_edge_and_not_its_inside(self):
        assert markzones.grabs(rectangle(), QPointF(203, 270))
        assert not markzones.grabs(rectangle(), QPointF(300, 270))

    @pytest.mark.parametrize("fill", ["filled", "both"])
    def test_a_filled_shape_is_held_anywhere_in_it(self, fill):
        assert markzones.grabs(rectangle(fill=fill), QPointF(300, 270))

    def test_a_blur_is_held_by_its_edge(self):
        blur = Blur(colour=INK, stroke_width=4, start=QPointF(200, 200), end=QPointF(400, 340))

        assert markzones.grabs(blur, QPointF(396, 270))
        assert not markzones.grabs(blur, QPointF(300, 270))

    def test_a_blackout_is_held_anywhere_in_it(self):
        box = Redact(colour=INK, stroke_width=4, start=QPointF(200, 200), end=QPointF(400, 340))

        assert markzones.grabs(box, QPointF(300, 270))

    def test_a_line_is_held_near_its_stroke_only(self):
        arrow = Arrow(colour=INK, stroke_width=2, start=QPointF(200, 200), end=QPointF(400, 400))

        assert markzones.grabs(arrow, QPointF(304, 297))
        assert not markzones.grabs(arrow, QPointF(380, 220))

    def test_a_number_is_held_by_its_circle(self):
        step = StepMarker(colour=INK, stroke_width=4, point=QPointF(200, 200), number=1)

        assert markzones.grabs(step, QPointF(208, 200))
        assert not markzones.grabs(step, QPointF(240, 200))

    def test_the_topmost_mark_is_the_one_taken(self):
        below, above = rectangle(), rectangle()

        assert markzones.grab_at([below, above], QPointF(200, 270)) is above

    def test_a_box_has_corner_handles_and_a_line_one_at_each_end(self):
        arrow = Arrow(colour=INK, stroke_width=2, start=QPointF(0, 0), end=QPointF(9, 9))

        assert set(markzones.handles(rectangle())) == {"nw", "ne", "sw", "se"}
        assert set(markzones.handles(arrow)) == {"start", "end"}
        assert markzones.handles(label()) == {}


class TestSelectingAndMoving:
    def test_a_press_on_an_edge_with_a_drawing_tool_draws_and_leaves_the_mark(self, overlay):
        original = rectangle()
        overlay.ink.add(original)
        overlay.bar.select_tool("pen")

        drag(overlay, QPoint(200, 270), QPoint(230, 290))

        assert overlay.ink.marks[0] is original
        assert original.start == QPointF(200, 200)
        assert [type(mark) for mark in overlay.ink.marks] == [Rectangle, Pen]

    def test_a_press_inside_an_outline_draws(self, overlay):
        overlay.ink.add(rectangle())
        overlay.bar.select_tool("pen")

        drag(overlay, QPoint(260, 260), QPoint(300, 290))

        assert [type(mark) for mark in overlay.ink.marks] == [Rectangle, Pen]

    def test_move_takes_a_mark_by_its_inside_and_lets_go_on_empty_space(self, overlay):
        overlay.ink.add(rectangle())
        overlay.bar.select_tool("select")

        click(overlay, QPoint(300, 270))
        assert overlay.markpick.selected is overlay.ink.marks[0]

        click(overlay, QPoint(600, 450))
        assert overlay.markpick.selected is None

    def test_a_whole_drag_is_one_undo_and_keeps_the_mark_selected(self, overlay):
        original = rectangle()
        overlay.ink.add(original)
        overlay.bar.select_tool("select")
        QTest.mousePress(overlay, LEFT, pos=QPoint(300, 270))
        for x in (310, 330, 360):
            _send_mouse(overlay, "move", QPoint(x, 270), LEFT)
        QTest.mouseRelease(overlay, LEFT, pos=QPoint(360, 270))

        overlay.ink.undo()

        assert overlay.ink.marks == (original,)
        assert overlay.markpick.selected is original

    def test_a_corner_handle_resizes(self, overlay):
        overlay.ink.add(rectangle())
        overlay.bar.select_tool("select")
        click(overlay, QPoint(300, 270))

        drag(overlay, QPoint(400, 340), QPoint(450, 380))

        [mark] = overlay.ink.marks
        assert markedit.bounds(mark).bottomRight() == QPointF(450, 380)

    def test_the_eraser_takes_the_mark_rather_than_moving_it(self, overlay):
        overlay.ink.add(rectangle())
        overlay.bar.select_tool("eraser")

        click(overlay, QPoint(200, 270))

        assert overlay.ink.marks == ()

    @pytest.mark.parametrize("key", [Qt.Key.Key_Delete, Qt.Key.Key_Backspace])
    def test_delete_removes_the_selected_mark(self, overlay, key):
        overlay.ink.add(rectangle())
        overlay.markpick.select(overlay.ink.marks[0])

        QTest.keyClick(overlay, key)

        assert overlay.ink.marks == ()
        assert overlay.markpick.selected is None

    def test_escape_deselects_before_anything_else(self, overlay):
        overlay.ink.add(rectangle())
        overlay.markpick.select(overlay.ink.marks[0])

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.markpick.selected is None
        assert len(overlay.ink.marks) == 1


class TestAfterDrawing:
    @pytest.mark.parametrize("tool", ["rect", "ellipse", "arrow", "line"])
    def test_a_shape_stays_selected(self, overlay, tool):
        overlay.bar.select_tool(tool)

        drag(overlay, QPoint(200, 200), QPoint(320, 300))

        assert overlay.markpick.selected is overlay.ink.marks[-1]

    def test_a_number_stays_selected(self, overlay):
        overlay.bar.select_tool("step")

        click(overlay, QPoint(200, 200))

        assert overlay.markpick.selected is overlay.ink.marks[-1]

    @pytest.mark.parametrize("tool", ["pen", "highlighter"])
    def test_a_freehand_stroke_does_not(self, overlay, tool):
        overlay.bar.select_tool(tool)

        drag(overlay, QPoint(200, 200), QPoint(320, 300))

        assert overlay.markpick.selected is None

    def test_picking_another_tool_deselects_and_move_does_not(self, overlay):
        overlay.bar.select_tool("rect")
        drag(overlay, QPoint(200, 200), QPoint(320, 300))

        overlay.bar.select_tool("select")
        assert overlay.markpick.selected is not None

        overlay.bar.select_tool("pen")
        assert overlay.markpick.selected is None


class TestStyling:
    def test_it_changes_the_selected_mark_and_the_tools_default(self, overlay):
        overlay.ink.add(rectangle())
        overlay.markpick.select(overlay.ink.marks[0])

        overlay.markpick.set_style(colour="#38bdf8")

        assert overlay.ink.marks[0].colour == QColor("#38bdf8")
        assert overlay.tools.styles.of("rect").colour == "#38bdf8"

    def test_a_slider_drag_is_one_undo(self, overlay):
        overlay.ink.add(rectangle())
        overlay.markpick.select(overlay.ink.marks[0])
        for size in (5, 6, 7):
            overlay.markpick.set_style(merging="size", size=size)

        overlay.ink.undo()

        assert overlay.ink.marks[0].stroke_width == 4

    def test_a_moved_automatic_box_is_still_automatic(self, overlay):
        box = Redact(colour=INK, stroke_width=4, start=QPointF(200, 200), end=QPointF(300, 240))
        overlay.ink.auto_boxes.append(box)
        overlay.ink.add(box)
        overlay.bar.select_tool("select")

        drag(overlay, QPoint(250, 220), QPoint(270, 220))

        assert overlay.ink.drawn_in_selection() == []


class TestLabels:
    def type_label(self, overlay, words="hello", at=QPoint(200, 300)):
        overlay.bar.select_tool("text")
        click(overlay, at)
        QTest.keyClicks(field(overlay), words)

    def test_a_new_one_is_bold_boxed_and_22_pixels(self, overlay):
        self.type_label(overlay)
        QTest.keyClick(field(overlay), Qt.Key.Key_Return)

        [mark] = overlay.ink.marks
        assert (mark.font_size(), mark.bold, mark.box, mark.font) == (22, True, True, "sans")
        assert overlay.markpick.selected is mark

    def test_escape_finishes_it_and_keeps_the_words(self, overlay):
        self.type_label(overlay)

        QTest.keyClick(field(overlay), Qt.Key.Key_Escape)

        assert [mark.text for mark in overlay.ink.marks] == ["hello"]
        assert field(overlay).isHidden()
        assert overlay.isVisible()

    def test_a_click_with_text_types_it_again_as_one_undo(self, overlay):
        original = label()
        overlay.ink.add(original)
        overlay.bar.select_tool("text")

        click(overlay, QPoint(215, 312))
        field(overlay).setText("changed")
        overlay.markpick.set_style(font="mono")
        QTest.keyClick(field(overlay), Qt.Key.Key_Return)

        assert [(m.text, m.font) for m in overlay.ink.marks] == [("changed", "mono")]
        overlay.ink.undo()
        assert overlay.ink.marks == (original,)

    def test_with_move_one_click_selects_and_a_second_types(self, overlay):
        overlay.ink.add(label())
        overlay.bar.select_tool("select")

        click(overlay, QPoint(215, 312))
        assert not overlay.ink.text_editor.is_active()

        click(overlay, QPoint(215, 312))
        assert field(overlay).text() == "hello"

    def test_a_double_click_with_move_types_it(self, overlay):
        overlay.ink.add(label())
        overlay.bar.select_tool("select")

        QTest.mouseDClick(overlay, LEFT, pos=QPoint(215, 312))

        assert overlay.ink.text_editor.is_active()

    def test_emptied_it_is_removed(self, overlay):
        overlay.ink.add(label())
        overlay.ink.retype(overlay.ink.marks[0])

        field(overlay).clear()
        QTest.keyClick(field(overlay), Qt.Key.Key_Return)

        assert overlay.ink.marks == ()

    def test_ctrl_b_while_typing_turns_bold_off(self, overlay):
        self.type_label(overlay)

        QTest.keyClick(field(overlay), Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(field(overlay), Qt.Key.Key_Return)

        assert overlay.ink.marks[0].bold is False

    def test_the_field_is_as_wide_as_the_label_it_becomes(self, overlay):
        self.type_label(overlay, "a fairly long label")
        width = field(overlay).width()

        QTest.keyClick(field(overlay), Qt.Key.Key_Return)

        assert width == pytest.approx(overlay.ink.marks[0].chip_rect().width(), abs=8)


class TestTextBar:
    def bar(self, overlay):
        return overlay.markpick.text_bar.bar

    def shown(self, overlay) -> bool:
        bar = self.bar(overlay)
        return bar is not None and not bar.isHidden()

    def test_it_is_above_the_selected_label(self, overlay):
        overlay.ink.add(label())

        overlay.markpick.select(overlay.ink.marks[0])

        assert self.shown(overlay)
        assert self.bar(overlay).geometry().bottom() < 300

    def test_it_goes_below_a_label_at_the_top_of_the_screen(self, overlay):
        overlay.set_selection(QRect(0, 0, 800, 600))
        overlay.ink.add(label(point=QPointF(100, 10)))

        overlay.markpick.select(overlay.ink.marks[0])

        assert self.bar(overlay).geometry().top() > 30

    def test_it_is_not_up_for_another_kind_of_mark(self, overlay):
        overlay.ink.add(rectangle())

        overlay.markpick.select(overlay.ink.marks[0])

        assert not self.shown(overlay)

    def test_it_goes_with_the_selection(self, overlay):
        overlay.ink.add(label())
        overlay.markpick.select(overlay.ink.marks[0])

        overlay.markpick.deselect()

        assert not self.shown(overlay)

    def test_clicking_in_it_leaves_the_label_being_typed(self, overlay):
        overlay.activateWindow()
        overlay.bar.select_tool("text")
        click(overlay, QPoint(200, 300))
        QTest.keyClicks(field(overlay), "hello")
        bar = self.bar(overlay)

        for button in (bar.bigger, bar.bold, bar.box, bar.dots[2], bar.font_button):
            QTest.mouseClick(button, LEFT)
        QApplication.processEvents()
        rows = [bar.font_menu.row.itemAt(i).widget() for i in range(bar.font_menu.row.count())]
        QTest.mouseClick(rows[1], LEFT)

        assert overlay.ink.text_editor.is_active()
        assert overlay.ink.marks == ()
        draft = overlay.ink.text_editor.draft
        assert (draft.font_size(), draft.bold, draft.box, draft.font, draft.colour) == (
            24, False, False, "serif", QColor("#38bdf8")
        )

    def test_its_changes_apply_to_the_selected_label(self, overlay):
        overlay.ink.add(label())
        overlay.markpick.select(overlay.ink.marks[0])

        QTest.mouseClick(self.bar(overlay).smaller, LEFT)

        assert overlay.ink.marks[0].font_size() == 20
