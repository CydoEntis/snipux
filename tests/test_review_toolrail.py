"""The image editor's tool rail and the pop-up over the tool in hand."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from review_support import _move, _press, _release, make_image, qapp  # noqa: F401

from snipux import shapes
from snipux.review import ReviewWindow
from snipux.review.toolrail import editor_styles


@pytest.fixture
def window():
    window = ReviewWindow(make_image(800, 600))
    window.resize(1100, 800)
    window.show()
    yield window
    window.discard_unsaved_work()
    window.close()


def _click_tool(window, slot: str) -> None:
    window._bar.buttons[slot].click()


def _drag(window, start=(100, 100), end=(300, 250)):
    canvas = window._canvas
    first, last = (canvas.to_widget(QPointF(*point)) for point in (start, end))
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=first.toPoint())
    canvas.mouseMoveEvent(_move(canvas, last.x(), last.y()))
    canvas.mouseReleaseEvent(_release(canvas, last.x(), last.y()))
    return window._store.marks[-1] if window._store.marks else None


class TestTheRail:
    def test_it_sits_at_the_foot_of_the_canvas_clear_of_the_picture(self, window):
        rail = window._bar.geometry()

        assert rail.bottom() < window._canvas.height()
        assert rail.top() > window._canvas.picture_rect().bottom()

    def test_it_opens_on_move_with_no_popup(self, window):
        assert window._bar.active_tool == "select"
        assert not window.styling.is_open()

    def test_it_keeps_its_width_whatever_is_in_hand(self, window):
        widths = set()
        for slot in ("pen", "shape", "hide", "eraser"):
            _click_tool(window, slot)
            widths.add(window._bar.width())

        assert len(widths) == 1


class TestThePopup:
    def test_picking_a_tool_opens_it_above_the_rail(self, window):
        _click_tool(window, "pen")

        assert window.styling.is_open()
        assert window.styling.popover.geometry().bottom() < window._bar.geometry().top()

    def test_clicking_the_tool_in_hand_toggles_it(self, window):
        _click_tool(window, "pen")
        _click_tool(window, "pen")
        assert not window.styling.is_open()

        _click_tool(window, "pen")

        assert window.styling.is_open()

    def test_drawing_closes_it(self, window):
        _click_tool(window, "pen")

        _drag(window)

        assert not window.styling.is_open()
        assert isinstance(window._store.marks[0], shapes.Pen)

    def test_escape_closes_it(self, window):
        _click_tool(window, "pen")

        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert not window.styling.is_open()
        assert window._bar.active_tool == "pen"

    @pytest.mark.parametrize("tool, shape, mode, colour, size", [
        ("pen", False, None, True, "Thickness"),
        ("highlighter", False, None, True, "Width"),
        ("arrow", True, None, True, "Thickness"),
        ("step", False, None, True, "Size"),
        ("text", False, "text", True, "Text size"),
        ("blur", False, "hide", False, "Strength"),
        ("blackout", False, "hide", False, None),
        ("spotlight", False, None, False, "Dim"),
    ])
    def test_it_has_only_the_rows_the_tool_needs(
        self, window, tool, shape, mode, colour, size
    ):
        window._on_tool_requested(tool, False)

        state = window.styling.popover.state
        assert (state.shape is not None) == shape
        assert state.mode == mode
        assert (state.colour is not None) == colour
        assert (state.size and state.size.label) == size

    def test_the_eraser_offers_to_clear_everything(self, window):
        _click_tool(window, "pen")
        _drag(window)
        _click_tool(window, "eraser")

        window.styling.popover.action_row.buttons["clear"].click()

        assert not window._store.marks


class TestStyles:
    def test_yellow_to_start_with(self, window):
        _click_tool(window, "pen")

        assert _drag(window).colour == QColor("#ffd84d")

    def test_one_colour_for_every_tool(self, window):
        _click_tool(window, "pen")
        window.styling.popover.colour_rows.swatches["#4aa8ff"].click()

        _click_tool(window, "shape")

        assert window.styling.popover.state.colour == "#4aa8ff"

    def test_each_tool_keeps_its_own_size(self, window):
        _click_tool(window, "pen")
        window.styling.popover.size_row.slider.setValue(20)
        _click_tool(window, "step")
        assert window.styling.popover.state.value == 30

        _click_tool(window, "pen")

        assert window.styling.popover.state.value == 20

    def test_the_highlighter_reads_the_width_it_paints(self, window):
        _click_tool(window, "highlighter")
        window.styling.set_value(28)

        assert window.styling.popover.state.value == 28
        assert editor_styles.of("highlighter").size == pytest.approx(8)

    def test_brackets_step_the_size_and_stop_at_its_ends(self, window):
        _click_tool(window, "pen")

        QTest.keyClick(window, Qt.Key.Key_BracketRight)
        assert editor_styles.of("pen").size == 5
        for _ in range(10):
            QTest.keyClick(window, Qt.Key.Key_BracketLeft)

        assert editor_styles.of("pen").size == 1

    def test_an_arrow_can_have_two_heads(self, window):
        window._on_tool_requested("arrow", False)
        window.styling.popover.shape_row.heads[True].click()

        assert _drag(window).both

    def test_a_filled_rectangle(self, window):
        window._on_tool_requested("rect", False)
        window.styling.popover.shape_row.fills["filled"].click()

        assert _drag(window).fill == "filled"

    def test_a_step_is_the_size_the_slider_says(self, window):
        _click_tool(window, "step")
        window.styling.set_value(48)

        assert _drag(window, (200, 200), (200, 200)).diameter == 48

    def test_a_spotlight_dims_by_the_percentage(self, window):
        window._on_tool_requested("spotlight", False)
        window.styling.set_value(80)

        assert _drag(window).dim == pytest.approx(0.8)

    def test_hide_switches_between_its_three_ways(self, window):
        _click_tool(window, "hide")
        window.styling.popover.mode_row.buttons["blackout"].click()

        assert isinstance(_drag(window), shapes.Blackout)
        assert window._bar.buttons["hide"].is_on


class TestKeys:
    @pytest.mark.parametrize("key, tool", [
        (Qt.Key.Key_P, "pen"), (Qt.Key.Key_H, "highlighter"),
        (Qt.Key.Key_R, "rect"), (Qt.Key.Key_O, "ellipse"),
        (Qt.Key.Key_A, "arrow"), (Qt.Key.Key_L, "line"),
        (Qt.Key.Key_N, "step"), (Qt.Key.Key_T, "text"), (Qt.Key.Key_B, "blur"),
        (Qt.Key.Key_S, "spotlight"), (Qt.Key.Key_E, "eraser"),
        (Qt.Key.Key_K, "stamp"), (Qt.Key.Key_I, "eyedropper"),
    ])
    def test_each_key_reaches_its_tool(self, window, key, tool):
        QTest.keyClick(window, key)

        assert window._bar.active_tool == tool

    @pytest.mark.parametrize("key", [Qt.Key.Key_V, Qt.Key.Key_M])
    def test_move_has_two(self, window, key):
        _click_tool(window, "pen")

        QTest.keyClick(window, key)

        assert window._bar.active_tool == "select"

    def test_c_crops(self, window):
        QTest.keyClick(window, Qt.Key.Key_C)

        assert window._canvas.crop.is_active()
        assert window._bar.isHidden() and not window.crop_bar.isHidden()


class TestMovingAMark:
    def _selected(self, window):
        window._on_tool_requested("rect", False)
        mark = _drag(window)
        _click_tool(window, "select")
        window._canvas.selection.select(mark)
        return mark

    def test_selecting_one_opens_the_popup_on_it(self, window):
        self._selected(window)

        assert window.styling.is_open()
        assert list(window.styling.popover.action_row.buttons) == ["duplicate", "delete"]

    def test_duplicate_puts_a_copy_beside_it_and_selects_that(self, window):
        mark = self._selected(window)

        window.styling.popover.action_row.buttons["duplicate"].click()

        copy = window._store.marks[-1]
        assert len(window._store.marks) == 2
        assert copy.start == mark.start + QPointF(16, 16)
        assert window._canvas.selected is copy

    def test_delete_removes_it_and_closes(self, window):
        self._selected(window)

        window.styling.popover.action_row.buttons["delete"].click()

        assert not window._store.marks and not window.styling.is_open()


class TestTheEyedropper:
    def test_the_next_click_takes_the_colour_and_goes_back(self, window):
        _click_tool(window, "pen")
        window._bar.eyedropper_button.click()

        _drag(window, (50, 50), (50, 50))

        assert window._bar.active_tool == "pen"
        assert editor_styles.of("pen").colour == "#336699"
        assert editor_styles.recent == ["#336699"]
        assert not window._store.marks


class TestTheMoreMenu:
    def _open(self, window):
        window._bar.more_button.click()
        return window.more

    def test_it_opens_above_the_rail_with_their_right_ends_in_line(self, window):
        menu = self._open(window)

        assert menu.geometry().bottom() < window._bar.geometry().top()
        assert menu.geometry().right() == window._bar.geometry().right()

    def test_spotlight_comes_onto_the_rail_while_in_hand(self, window):
        assert window._bar.buttons["extra"].isHidden()

        self._open(window).rows["spotlight"].click()
        assert not window._bar.buttons["extra"].isHidden()
        _click_tool(window, "pen")

        assert window._bar.buttons["extra"].isHidden()

    def test_redo(self, window):
        _click_tool(window, "pen")
        _drag(window)
        window._bar.undo_button.click()

        self._open(window).rows["redo"].click()

        assert len(window._store.marks) == 1

    def test_crop(self, window):
        self._open(window).rows["crop"].click()

        assert window._canvas.crop.is_active()

    def test_dashed_lines(self, window):
        self._open(window).rows["dashed"].click()
        window._on_tool_requested("rect", False)

        assert _drag(window).dash == "dashed"
