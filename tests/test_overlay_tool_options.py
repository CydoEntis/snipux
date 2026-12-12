"""The options of the tool in hand, in a panel attached to the overlay's rail:
which tools have one, that it stays out while marks are drawn, where it goes,
and that what it sets is what the next mark is drawn with."""

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from snipux import output as output_module
from snipux.config.colour import load_recent_colours
from snipux.design import tokens
from snipux.marks import session_styles
from snipux.popovers.options import ToolPopup
from snipux.rail import style
from snipux.rail.style import INK_COLOURS
from snipux.shapes import Ellipse

from overlay_support import _styled_overlay, pixel, qapp  # noqa: F401
from tests.overlay_support import click_tool, tray_open

BLUE = INK_COLOURS[2][0]


def _overlay(tool: str, selection=QRect(400, 200, 400, 300)):
    overlay = _styled_overlay(selection)
    overlay.bar.select_tool(tool)
    return overlay, overlay.tool_options.panel


def _draw(overlay, start=QPoint(450, 250), end=QPoint(600, 330)):
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(overlay, end)
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)
    return overlay.ink.marks[-1]


def _shown(panel) -> list[str]:
    rows = {
        "shape": panel.shape_row, "mode": panel.mode_row, "font": panel.font_row,
        "colour": panel.colour_rows, "size": panel.size_row,
    }
    return [name for name, row in rows.items() if not row.isHidden()]


class TestWhichToolsHaveOne:
    @pytest.mark.parametrize(
        "tool,rows",
        [
            ("pen", ["colour", "size"]),
            ("highlighter", ["mode", "colour", "size"]),
            ("rect", ["shape", "colour", "size"]),
            ("arrow", ["shape", "colour", "size"]),
            ("text", ["mode", "font", "colour", "size"]),
            ("blur", ["mode", "size"]),
            ("pixelate", ["mode", "size"]),
            ("stamp", ["colour"]),
        ],
    )
    def test_a_drawing_tool_shows_its_own_rows(self, tool, rows):
        overlay, panel = _overlay(tool)

        assert tray_open(overlay)
        assert _shown(panel) == rows

    # The eyedropper is never armed: it borrows one click from the tool in hand.
    @pytest.mark.parametrize(
        "tool", ["select", *(each for each in tokens.UNSTYLED_TOOLS if each != "eyedropper")]
    )
    def test_move_and_the_unstyled_tools_have_none(self, tool):
        overlay, _panel = _overlay(tool)

        assert not tray_open(overlay)

    def test_a_shape_offers_its_fill_and_line_but_not_the_family_row_again(self):
        _overlay_, panel = _overlay("rect")
        row = panel.shape_row

        assert not any(button.isVisibleTo(panel) for button in row.shapes.values())
        assert all(button.isVisibleTo(panel) for button in row.fills.values())
        assert all(button.isVisibleTo(panel) for button in row.dashes.values())

    def test_blur_offers_pixelate_and_a_strength(self):
        _overlay_, panel = _overlay("blur")

        assert list(panel.mode_row.buttons) == ["blur", "pixelate"]
        assert panel.state.size.kind == "strength"

    def test_it_is_the_image_editors_own_panel(self):
        from snipux.review.toolrail.styling import RailStyling

        overlay, panel = _overlay("pen")

        assert type(panel) is ToolPopup
        assert "ToolPopup" in RailStyling.__init__.__code__.co_names


class TestItStaysOut:
    def test_across_marks_drawn(self):
        overlay, panel = _overlay("rect")

        _draw(overlay)
        _draw(overlay, QPoint(420, 220), QPoint(500, 300))

        assert len(overlay.ink.marks) == 2
        assert panel.isVisible()

    def test_a_click_on_the_tool_in_hand_puts_it_away_and_another_brings_it_back(self):
        overlay, _panel = _overlay("pen")

        click_tool(overlay, "pen")
        assert not tray_open(overlay)
        click_tool(overlay, "pen")
        assert tray_open(overlay)

    def test_picking_another_tool_brings_it_back_with_that_tools_options(self):
        overlay, panel = _overlay("pen")
        click_tool(overlay, "pen")

        QTest.keyClick(overlay, Qt.Key.Key_R)

        assert tray_open(overlay)
        assert panel.state.tool == "rect"
        assert panel.state.dash is not None

    def test_a_tool_from_its_family_row_brings_it_too(self):
        overlay, panel = _overlay("pen")

        overlay.menus.toggle_family("shapes")
        overlay.menus.families["shapes"].picked.emit("ellipse")

        assert tray_open(overlay)
        assert panel.state.tool == "ellipse"

    def test_opening_a_family_row_leaves_it_out(self):
        overlay, panel = _overlay("rect")

        overlay.menus.toggle_family("shapes")

        assert overlay.menus.families["shapes"].isVisible()
        assert panel.isVisible()

    def test_it_goes_with_the_rail(self):
        overlay, panel = _overlay("pen")

        overlay.set_selection(None)

        assert not panel.isVisible()


class TestWhereItGoes:
    def test_under_a_rail_below_the_selection(self):
        overlay, panel = _overlay("pen")
        rail = overlay.bar.geometry()

        assert overlay.bar.side == "below"
        assert panel.side == "down"
        assert panel.y() > rail.bottom()

    def test_over_a_rail_above_the_selection(self):
        overlay, panel = _overlay("pen", QRect(400, 560, 400, 420))
        rail = overlay.bar.geometry()

        assert overlay.bar.side == "above"
        assert panel.side == "up"
        assert panel.geometry().bottom() < rail.top()

    def test_toward_the_selection_where_there_is_no_room_beyond(self):
        overlay, panel = _overlay("pen", QRect(400, 400, 400, 534))
        rail = overlay.bar.geometry()

        assert overlay.bar.side == "below"
        assert panel.side == "up"
        assert panel.geometry().bottom() < rail.top()

    def test_its_caret_is_on_the_tool(self):
        overlay, panel = _overlay("text")
        button = overlay.bar.button_for_tool("text")
        centre = button.mapTo(overlay, button.rect().center()).x()

        assert abs(panel.x() + panel._caret_x - centre) <= 1

    @pytest.mark.parametrize("selection", [QRect(400, 200, 400, 300), QRect(400, 400, 400, 534)])
    def test_a_family_row_never_lands_on_it(self, selection):
        overlay, panel = _overlay("rect", selection)

        overlay.menus.toggle_family("shapes")
        strip = overlay.menus.families["shapes"]

        assert strip.isVisible() and panel.isVisible()
        assert not strip.geometry().intersects(panel.geometry())
        assert overlay.rect().contains(strip.geometry())

    def test_it_is_kept_clear_of_by_the_eyedroppers_loupe(self):
        overlay, panel = _overlay("pen")

        assert panel.geometry() in [r.toRect() for r in overlay.fade.rects_to_keep_clear()]


class TestWhatItSets:
    def test_a_fill_and_line_reach_the_next_mark(self):
        overlay, panel = _overlay("ellipse")
        panel.shape_row.fills["filled"].click()
        panel.shape_row.dashes["dotted"].click()

        mark = _draw(overlay)

        assert isinstance(mark, Ellipse)
        assert (mark.fill, mark.dash) == ("filled", "dotted")
        assert panel.shape_row.dashes["dotted"].is_on

    def test_a_colour_and_size_reach_the_next_mark(self):
        overlay, panel = _overlay("rect")
        panel.colour_rows.swatches[BLUE].click()
        panel.size_row.slider.setValue(9)

        mark = _draw(overlay)

        assert mark.colour == QColor(BLUE)
        assert mark.stroke_width == 9
        assert panel.size_row.readout.text() == "9px"

    def test_a_strength_reaches_the_next_redaction(self):
        overlay, panel = _overlay("blur")
        panel.size_row.slider.setValue(17)

        assert _draw(overlay).strength == 17

    def test_pixelate_swaps_the_tool(self):
        overlay, panel = _overlay("blur")

        panel.mode_row.buttons["pixelate"].click()

        assert overlay.bar.active_tool == "pixelate"
        assert tray_open(overlay)
        assert panel.state.mode_value == "pixelate"

    def test_a_labels_face_and_box(self):
        overlay, panel = _overlay("text")

        panel.font_row.buttons["mono"].click()
        panel.mode_row.buttons["plain"].click()

        text = overlay.tools.styles.of("text")
        assert (text.font, text.box) == ("mono", False)
        assert panel.font_row.buttons["mono"].styleSheet() != panel.font_row.buttons["sans"].styleSheet()

    def test_a_highlighters_snap(self):
        overlay, panel = _overlay("highlighter")

        panel.mode_row.buttons["free"].click()

        assert overlay.tools.styles.of("highlighter").snap == "free"

    def test_a_selected_mark_is_restyled_and_cannot_become_another_tool(self):
        overlay, panel = _overlay("blur")
        mark = _draw(overlay)
        overlay.bar.select_tool("select")
        overlay.markpick.select(mark)

        assert tray_open(overlay)
        assert panel.state.mode is None
        panel.size_row.slider.setValue(15)
        assert overlay.ink.marks[-1].strength == 15

    def test_a_custom_colour_is_used_and_offered_again(self):
        overlay, panel = _overlay("pen")
        panel.colour_rows.more_button.click()
        custom = panel.colour_rows.extra.findChildren(type(panel.colour_rows.more_button))[-1]

        custom.click()
        dialog = overlay.tools.colour_dialog
        dialog.setCurrentColor(QColor("#123456"))
        dialog.accept()

        assert overlay.tools.styles.of("pen").colour == "#123456"
        assert load_recent_colours() == ["#123456"]
        assert panel.colour_rows.swatches["#123456"].is_selected
        assert tray_open(overlay)

    def test_its_eyedropper_picks_and_it_stays_out(self, monkeypatch):
        monkeypatch.setattr(output_module, "copy_text_to_clipboard", Mock())
        overlay, panel = _overlay("pen")

        panel.colour_rows.eyedropRequested.emit()
        assert overlay.eyedropper.active
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(450, 250))

        assert not overlay.eyedropper.active
        assert tray_open(overlay)
        assert overlay.bar.active_tool == "pen"


class TestItFollowsTheKeys:
    def test_a_colour_key_rings_its_swatch(self):
        overlay, panel = _overlay("pen")

        QTest.keyClick(overlay, Qt.Key.Key_3)

        assert panel.colour_rows.swatches[BLUE].is_selected

    def test_the_brackets_move_its_slider(self):
        overlay, panel = _overlay("pen")

        QTest.keyClick(overlay, Qt.Key.Key_BracketRight)

        size = overlay.tools.styles.of("pen").size
        assert panel.size_row.slider.value() == size
        assert panel.size_row.readout.text() == f"{size}px"

    def test_d_lights_the_next_line(self):
        overlay, panel = _overlay("arrow")

        QTest.keyClick(overlay, Qt.Key.Key_D)

        assert panel.shape_row.dashes["dashed"].is_on

    def test_a_click_on_its_slider_leaves_the_keys_with_the_window(self):
        overlay, panel = _overlay("pen")
        slider = panel.size_row.slider

        QTest.mouseClick(
            slider, Qt.MouseButton.LeftButton,
            pos=QPoint(slider.width() - 3, slider.height() // 2),
        )
        QTest.keyClick(overlay, Qt.Key.Key_6)

        assert overlay.focusWidget() is not slider
        assert overlay.tools.styles.of("pen").colour == INK_COLOURS[5][0]

    def test_the_style_is_there_on_the_next_snip(self):
        first, _panel = _overlay("pen")
        QTest.keyClick(first, Qt.Key.Key_3)
        first.close()

        second, panel = _overlay("pen")

        assert second.tools.styles is session_styles
        assert panel.colour_rows.swatches[BLUE].is_selected


class TestItsLook:
    def test_it_is_drawn_on_the_rails_ground(self):
        overlay, panel = _overlay("pen")
        rail = overlay.bar.geometry()

        image = overlay.grab().toImage()
        # Bare ground of each, in their padding, over the same scrim.
        panels = pixel(image, panel.x() + 5, panel.y() + panel.height() // 2)
        rails = pixel(image, rail.left() + 2, rail.center().y())

        assert panel.radius == style.Metric.BAR_RADIUS
        assert all(abs(a - b) <= 2 for a, b in zip(panels.getRgb(), rails.getRgb()))

    def test_its_chosen_swatch_is_painted_in_its_colour(self):
        overlay, panel = _overlay("pen")
        QTest.keyClick(overlay, Qt.Key.Key_2)
        swatch = panel.colour_rows.swatches[INK_COLOURS[1][0]]

        image = swatch.grab().toImage()

        middle = pixel(image, swatch.width() // 2, swatch.height() // 2)
        assert middle == QColor(INK_COLOURS[1][0])

    @pytest.mark.parametrize("tool", ["text", "blur", "highlighter", "rect", "pen"])
    def test_each_row_it_shows_gets_its_whole_height(self, tool):
        _overlay_, panel = _overlay(tool)

        rows = [row for row in panel._rows if not row.isHidden()]

        assert rows
        for row in rows:
            assert row.height() == row.sizeHint().height() >= 20, type(row).__name__
            assert all(child.isVisibleTo(panel) for child in getattr(row, "buttons", {}).values())
