"""The floating bar over a document in a window: what it shows and says."""

from __future__ import annotations

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from review_support import (
    _move,
    _press,
    _release,
    make_image,
    qapp,  # noqa: F401 - a fixture
)

from snipux.design import tokens
from snipux.marks import session_styles
from snipux.review import ReviewWindow


class TestTheStylePopoverIsReachable:
    """The other half of the report: the tools were selectable but not
    configurable -- no pen size, no brush size, no colour -- because what
    set those lived on the overlay window, and the review window had none.
    It gets the overlay's own style popover (#68), from the same style dot,
    over the same per-tool style.
    """

    def _editing(self) -> ReviewWindow:
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._set_annotating(True)
        window._canvas.resize(1020, 600)
        return window

    @staticmethod
    def _drag(window: ReviewWindow, tool: str):
        window._bar.select_tool(tool)
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))
        return window._store.marks[-1]

    def _opened(self, tool: str) -> ReviewWindow:
        window = self._editing()
        window._bar.select_tool(tool)
        QTest.mouseClick(window._bar._style_dot, Qt.MouseButton.LeftButton)
        return window

    def test_it_stays_down_until_the_style_dot_opens_it(self):
        window = self._editing()

        window._bar.select_tool("pen")

        assert not window.styling.popover.isVisibleTo(window._canvas)

    def test_the_style_dot_opens_it_for_the_active_tool(self):
        window = self._opened("pen")

        assert window.styling.popover.isVisibleTo(window._canvas)
        assert window.styling.popover.sections() == ["color", "size"]
        assert window._bar._style_dot.is_open

    def test_for_a_redaction_it_offers_the_strength_alone(self):
        window = self._opened("blur")

        assert window.styling.popover.sections() == ["strength"]

    def test_the_eraser_does_not_open_it(self):
        window = self._opened("eraser")

        assert not window.styling.popover.isVisibleTo(window._canvas)

    def test_it_opens_above_the_bar(self):
        window = ReviewWindow(make_image(900, 600))
        window.resize(1020, 700)
        window.show()
        window._set_annotating(True)
        window._bar.select_tool("rect")

        window._toggle_style()

        assert window.styling.popover.isVisible()
        assert window.styling.popover.geometry().bottom() < window._bar.geometry().top()

    def test_it_stays_open_across_picks_and_keys(self):
        window = self._opened("rect")
        popover = window.styling.popover

        QTest.mouseClick(popover._swatch_buttons[tokens.INK_SWATCHES[2][1]], Qt.MouseButton.LeftButton)
        QTest.mouseClick(popover._fill_button, Qt.MouseButton.LeftButton)
        QTest.keyClick(window, Qt.Key.Key_D)

        assert popover.isVisibleTo(window._canvas)

    def test_the_stroke_slider_sets_the_next_marks_stroke(self):
        window = self._opened("pen")

        window.styling.popover._size_slider.setValue(22)

        assert self._drag(window, "pen").stroke_width == 22

    def test_a_swatch_sets_the_next_marks_colour(self):
        window = self._opened("rect")
        _name, hex_colour = tokens.INK_SWATCHES[5]

        QTest.mouseClick(window.styling.popover._swatch_buttons[hex_colour], Qt.MouseButton.LeftButton)

        assert self._drag(window, "rect").colour == QColor(hex_colour)

    def test_a_fill_and_line_pick_reach_the_next_mark(self):
        window = self._opened("ellipse")

        QTest.mouseClick(window.styling.popover._fill_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(window.styling.popover._dash_button, Qt.MouseButton.LeftButton)

        mark = self._drag(window, "ellipse")
        assert (mark.fill, mark.dash) == ("filled", "dashed")

    def test_a_strength_reaches_the_next_redaction(self):
        window = self._opened("pixelate")

        window.styling.popover._strength_slider.setValue(14)

        assert self._drag(window, "pixelate").strength == 14

    def test_the_style_dot_previews_what_it_set(self):
        window = self._opened("pen")
        _name, red = tokens.INK_SWATCHES[1]

        QTest.mouseClick(window.styling.popover._swatch_buttons[red], Qt.MouseButton.LeftButton)
        window.styling.popover._size_slider.setValue(11)

        assert (window._bar._style_dot.style.colour, window._bar._style_dot.style.size) == (red, 11)

    def test_the_style_keys_work_while_editing(self):
        window = self._editing()
        window._bar.select_tool("arrow")
        seed = window.styling.styles.of("arrow")

        QTest.keyClick(window, Qt.Key.Key_2)
        QTest.keyClick(window, Qt.Key.Key_BracketRight)
        QTest.keyClick(window, Qt.Key.Key_D)

        style = window.styling.styles.of("arrow")
        assert (style.colour, style.size, style.dash) == (
            tokens.INK_SWATCHES[1][1], seed.size + 1, "dashed"
        )

    def test_the_style_keys_do_nothing_while_not_editing(self):
        window = ReviewWindow(make_image())
        window._bar.select_tool("pen")
        before = window.styling.styles.of("pen")

        QTest.keyClick(window, Qt.Key.Key_2)

        assert window.styling.styles.of("pen") == before

    def test_it_draws_with_the_style_the_overlay_left_for_the_session(self):
        session_styles.update("pen", colour="#123456", size=9)
        window = self._editing()

        mark = self._drag(window, "pen")

        assert (mark.colour, mark.stroke_width) == (QColor("#123456"), 9)

    def test_leaving_edit_mode_puts_it_away(self):
        window = self._opened("pen")

        window._set_annotating(False)

        assert not window.styling.popover.isVisibleTo(window._canvas)
        assert not window._bar._style_dot.is_open


class TestThePopoverFollowsTheTool:
    def test_it_styles_whichever_tool_is_armed(self):
        # Left untold it would style whichever tool it last showed.
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        window._bar.select_tool("pen")
        window._toggle_style()

        QTest.keyClick(window, Qt.Key.Key_T)

        assert window.styling.popover.tool == "text"
        assert window.styling.popover.isVisibleTo(window._canvas)
        assert window.styling.popover._size_slider.toolTip() == "Text size — [ ]"


class TestEveryToolIsNamedOnScreen:
    """The eraser had no on-screen name anywhere: the old settings tray
    named every other tool, but only appeared for tools with colour and
    stroke to set. Its glyph is not self-explanatory at 16px, so the one tool
    with nothing to configure was the one tool you could not identify.
    """

    def _editing(self) -> ReviewWindow:
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        return window

    def test_the_eraser_is_named(self):
        window = self._editing()

        window._bar.select_tool("eraser")
        window.hint.sync()

        assert window.hint.strip.isVisibleTo(window._canvas)
        assert window.hint.strip._pill._text_label.text() == "Eraser"

    def test_the_eraser_says_what_it_does(self):
        window = self._editing()

        window._bar.select_tool("eraser")
        window.hint.sync()

        assert window.hint.strip._hint.text() == tokens.TOOL_HINTS["eraser"]

    def test_a_draw_tool_is_named_too_until_the_style_popover_opens(self):
        # The strip names every tool, and gives way to the popover rather
        # than landing on it.
        window = self._editing()
        window._bar.select_tool("pen")

        assert window.hint.strip.isVisibleTo(window._canvas)
        assert window.hint.strip._pill._text_label.text() == "Pen"

        window._toggle_style()

        assert not window.hint.strip.isVisibleTo(window._canvas)
        assert window.styling.popover.isVisibleTo(window._canvas)

        window._toggle_style()

        assert window.hint.strip.isVisibleTo(window._canvas)

    def test_leaving_edit_mode_puts_the_strip_away(self):
        window = self._editing()
        window._bar.select_tool("eraser")
        window.hint.sync()

        window._set_annotating(False)

        assert not window.hint.strip.isVisibleTo(window._canvas)


class TestToolButtonsCarryTooltips:
    def test_every_tool_button_has_one(self):
        window = ReviewWindow(make_image())

        for tool, button in window._bar._tool_buttons.items():
            assert button.toolTip(), f"{tool} has no tooltip"

    def test_the_tooltip_names_the_tool_and_its_key(self):
        window = ReviewWindow(make_image())

        assert window._bar._tool_buttons["eraser"].toolTip() == "Eraser — E"

    def test_buttons_track_the_mouse_so_the_tooltip_timer_fires(self):
        # Qt's wake-up timer is driven by moves over the widget, not by the
        # enter event alone.
        window = ReviewWindow(make_image())

        assert window._bar._tool_buttons["eraser"].hasMouseTracking()


class TestFamilySlots:
    """The review window's bar is the overlay's, families and all. Picking a
    tool uses it: a click arms the sibling the slot shows, a click on the
    armed slot opens or closes its menu, and neither ever cycles.
    """

    def _editing(self) -> ReviewWindow:
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        return window

    def test_the_first_click_arms_the_current_shape(self):
        window = self._editing()

        QTest.mouseClick(window._bar._tool_buttons["shapes"], Qt.MouseButton.LeftButton)

        assert window._bar.active_tool == "rect"

    def test_clicking_the_armed_slot_opens_its_menu_and_keeps_the_shape(self):
        window = self._editing()
        button = window._bar._tool_buttons["shapes"]

        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)

        assert window.bar_menus.families["shapes"].isVisibleTo(window._canvas)
        assert window._bar.active_tool == "rect"

    def test_clicking_it_once_more_closes_the_menu(self):
        window = self._editing()
        button = window._bar._tool_buttons["shapes"]

        for _ in range(3):
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)

        assert not window.bar_menus.families["shapes"].isVisibleTo(window._canvas)
        assert window._bar.active_tool == "rect"

    def test_the_notch_opens_the_family_menu(self):
        window = self._editing()
        notch = window._bar._tool_buttons["redact"].notch

        QTest.mouseClick(notch, Qt.MouseButton.LeftButton)

        assert window._bar.active_tool == "blur", "the first click arms, wherever it lands"
        assert not window.bar_menus.families["redact"].isVisibleTo(window._canvas)

        QTest.mouseClick(notch, Qt.MouseButton.LeftButton)

        assert window.bar_menus.families["redact"].isVisibleTo(window._canvas)

    def test_a_row_arms_its_sibling_and_the_slot_shows_it(self):
        window = self._editing()
        window._bar.select_tool("rect")
        QTest.mouseClick(window._bar._tool_buttons["shapes"].notch, Qt.MouseButton.LeftButton)
        menu = window.bar_menus.families["shapes"]

        QTest.mouseClick(menu._rows["ellipse"], Qt.MouseButton.LeftButton)

        assert window._bar.active_tool == "ellipse"
        assert window._canvas._tool == "ellipse"
        assert window._bar._tool_buttons["shapes"]._icon_name == "ellipse"
        assert not menu.isVisibleTo(window._canvas)

    def test_choosing_from_the_menu_also_moves_the_glyph(self):
        window = ReviewWindow(make_image())

        window._bar.select_tool("line")

        assert window._bar._tool_buttons["shapes"]._icon_name == "line"

    def test_a_press_on_the_image_closes_the_menu_and_draws(self):
        window = self._editing()
        window._bar.select_tool("rect")
        QTest.mouseClick(window._bar._tool_buttons["shapes"].notch, Qt.MouseButton.LeftButton)
        canvas = window._canvas
        canvas.resize(1020, 600)

        QApplication.sendEvent(canvas, _press(canvas, 400, 300))

        assert not window.bar_menus.families["shapes"].isVisibleTo(canvas)
        assert canvas.drawing.stroke is not None

    @pytest.mark.parametrize(
        "key,tool",
        [
            (Qt.Key.Key_R, "rect"),
            (Qt.Key.Key_O, "ellipse"),
            (Qt.Key.Key_L, "line"),
            (Qt.Key.Key_A, "arrow"),
            (Qt.Key.Key_E, "eraser"),
        ],
    )
    def test_each_key_reaches_its_tool_while_editing(self, key, tool):
        window = self._editing()

        QTest.keyClick(window, key)

        assert window._bar.active_tool == tool

    def test_b_cycles_the_redaction_family(self):
        window = self._editing()

        seen = []
        for _ in range(5):
            QTest.keyClick(window, Qt.Key.Key_B)
            seen.append(window._bar.active_tool)

        assert seen == ["blur", "pixelate", "blackout", "spotlight", "blur"]

    def test_the_keys_do_nothing_while_not_editing(self):
        window = ReviewWindow(make_image())

        QTest.keyClick(window, Qt.Key.Key_R)

        assert window._bar.active_tool is None


class TestHoverNamesTheTool:
    def test_hovering_names_the_tool_without_arming_it(self):
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        window._bar.select_tool("pen")
        window.hint.sync()

        window._bar._tool_buttons["eraser"].hovered.emit("eraser")

        assert window.hint.strip._pill._text_label.text() == "Eraser"
        assert window._bar.active_tool == "pen", "hovering must not arm anything"

    def test_hovering_leaves_an_open_style_popover_alone(self):
        # The strip would land on the popover, which is what is being used.
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        window._bar.select_tool("pen")
        window._toggle_style()

        window._bar._tool_buttons["eraser"].hovered.emit("eraser")
        on_hover = window.hint.strip.isVisibleTo(window._canvas)
        window._bar._tool_buttons["eraser"].unhovered.emit()

        assert not on_hover
        assert window.styling.popover.isVisibleTo(window._canvas)
