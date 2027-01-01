"""The drawer of the tool in hand's options, out from behind the overlay's
rail: which tools have one and what is in it, that it stays out while marks
are drawn, where it goes, and that what it sets is what the next mark is
drawn with."""

import pytest
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtTest import QTest

from snipux.marks import session_styles
from snipux.rail.style import INK_COLOURS
from snipux.shapes import Arrow, Ellipse, Pen, Rectangle, StepMarker
from snipux.tooldrawer import HEIGHT, TUCK, WIDTH

from overlay_support import _styled_overlay, qapp  # noqa: F401
from tests.overlay_support import click_tool, tray_open

BLUE = INK_COLOURS[2][0]


def _overlay(tool: str, selection=QRect(400, 200, 400, 300)):
    overlay = _styled_overlay(selection)
    overlay.bar.select_tool(tool)
    return overlay, overlay.tool_options.drawer


def _draw(overlay, start=QPoint(450, 250), end=QPoint(600, 330)):
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(overlay, end)
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)
    return overlay.ink.marks[-1]


def _kinds(drawer) -> list[str]:
    return [type(view).__name__ for view in drawer.views]


def _group(drawer, key: str):
    return next(view for view in drawer.views if getattr(view, "key", None) == key)


class TestWhatIsInIt:
    @pytest.mark.parametrize(
        "tool,kinds",
        [
            ("rect", ["IconsGroup", "ColourChip", "WidthGroup", "IconsGroup", "IconsGroup"]),
            ("line", ["IconsGroup", "ColourChip", "WidthGroup", "IconsGroup"]),
            ("pen", ["IconsGroup", "ColourChip", "WidthGroup", "SliderGroup"]),
            ("highlighter", ["ColourChip", "WidthGroup", "SegmentsGroup"]),
            ("step", ["IconsGroup", "ColourChip", "WidthGroup", "StepperGroup"]),
            ("text", ["ColourChip", "SegmentsGroup", "StepperGroup", "TogglesGroup"]),
            ("blur", ["IconsGroup", "SliderGroup", "ButtonGroup"]),
            ("blackout", ["IconsGroup", "NoteGroup", "ButtonGroup"]),
            ("select", ["NoteGroup"]),
            ("eraser", ["NoteGroup", "ButtonGroup"]),
        ],
    )
    def test_each_tool_has_its_own_groups(self, tool, kinds):
        overlay, drawer = _overlay(tool)

        assert tray_open(overlay)
        assert _kinds(drawer) == kinds

    def test_a_shape_shows_its_family_and_lights_itself(self):
        _overlay_, drawer = _overlay("ellipse")
        family = _group(drawer, "tool")

        assert list(family.buttons) == ["rect", "ellipse", "arrow", "line", "callout"]
        assert family.buttons["ellipse"].lit

    def test_an_arrow_offers_its_heads_where_a_box_has_its_fill(self):
        overlay, drawer = _overlay("rect")
        assert list(_group(drawer, "fill").buttons) == ["outline", "filled"]

        overlay.bar.select_tool("arrow")

        assert list(_group(drawer, "both_heads").buttons) == ["one", "both"]

    def test_the_step_slot_offers_numbers_three_stamps_and_all_of_them(self):
        _overlay_, drawer = _overlay("step")

        assert list(_group(drawer, "marker").buttons) == ["step", "check", "cross", "star", "stamps"]

    def test_it_is_one_width_for_every_tool(self):
        overlay, drawer = _overlay("rect")
        sizes = set()
        for tool in ("pen", "text", "blur", "select", "eraser", "rect"):
            overlay.bar.select_tool(tool)
            sizes.add((drawer.width(), drawer.height()))

        assert sizes == {(WIDTH, HEIGHT)}

    def test_the_rectangles_row_fits_it(self):
        _overlay_, drawer = _overlay("rect")

        assert drawer.layout().totalSizeHint().width() <= WIDTH

    def test_a_group_the_next_tool_shares_is_kept_and_shows_it(self):
        overlay, drawer = _overlay("rect")
        family = _group(drawer, "tool")

        overlay.bar.select_tool("ellipse")

        assert _group(drawer, "tool") is family
        assert family.buttons["ellipse"].lit and not family.buttons["rect"].lit


class TestItStaysOut:
    def test_across_marks_drawn(self):
        overlay, _drawer = _overlay("rect")

        _draw(overlay)
        _draw(overlay, QPoint(460, 360), QPoint(560, 420))

        assert tray_open(overlay)

    def test_a_click_on_the_tool_in_hand_puts_it_away_and_again_brings_it_back(self):
        overlay, drawer = _overlay("pen")

        click_tool(overlay, "pen")
        assert not tray_open(overlay)
        assert drawer.isHidden()

        click_tool(overlay, "pen")
        assert tray_open(overlay)

    def test_c_puts_it_away_and_brings_it_back(self):
        overlay, _drawer = _overlay("pen")

        QTest.keyClick(overlay, Qt.Key.Key_C)
        assert not tray_open(overlay)

        QTest.keyClick(overlay, Qt.Key.Key_C)
        assert tray_open(overlay)

    def test_picking_another_tool_brings_it_back(self):
        overlay, _drawer = _overlay("pen")
        click_tool(overlay, "pen")

        click_tool(overlay, "text")

        assert tray_open(overlay)

    def test_a_family_slot_arms_its_tool_with_no_menu(self):
        overlay, drawer = _overlay("pen")

        overlay.bar.pick_slot("shapes")

        assert overlay.bar.active_tool == "rect"
        assert overlay.popups.current is None
        assert _group(drawer, "tool").buttons["rect"].lit

    def test_it_goes_with_the_rail(self):
        overlay, drawer = _overlay("pen")

        overlay.bar.hide()

        assert drawer.isHidden()


class TestWhereItGoes:
    def test_under_a_rail_below_the_selection_tucked_behind_it(self):
        overlay, drawer = _overlay("pen", QRect(400, 200, 400, 300))
        rail = overlay.bar.geometry()

        assert overlay.bar.side == "below"
        assert drawer.side == "down"
        assert drawer.y() == rail.bottom() + 1 - TUCK

    def test_over_a_rail_above_the_selection(self):
        overlay, drawer = _overlay("pen", QRect(400, 680, 400, 300))
        rail = overlay.bar.geometry()

        assert overlay.bar.side == "above"
        assert drawer.side == "up"
        assert drawer.geometry().bottom() == rail.top() - 1 + TUCK

    def test_centred_on_the_rail(self):
        overlay, drawer = _overlay("pen")

        assert abs(drawer.geometry().center().x() - overlay.bar.geometry().center().x()) <= 1

    def test_a_rail_at_the_right_edge_keeps_it_all_inside(self):
        _overlay_, drawer = _overlay("rect")
        bounds = QRectF(0, 0, 533, 430)

        left = drawer.open_position(QRect(100, 300, 425, 42), bounds).x()

        assert left + WIDTH == bounds.right()

    def test_under_the_rail_not_over_it(self):
        overlay, drawer = _overlay("pen")
        siblings = overlay.children()

        assert siblings.index(drawer) < siblings.index(overlay.bar)

    def test_its_square_side_is_the_one_against_the_rail(self):
        _overlay_, drawer = _overlay("pen")
        top_left = drawer.outline().boundingRect().topLeft()

        assert drawer.outline().contains(top_left + type(top_left)(1.5, 1.5))


class TestWhatItSets:
    def test_a_shapes_fill_line_and_width_reach_the_next_mark(self):
        overlay, drawer = _overlay("rect")

        _group(drawer, "fill").buttons["filled"].click()
        _group(drawer, "dash").buttons["dashed"].click()
        _group(drawer, "size").track.set_value(9, quietly=False)
        mark = _draw(overlay)

        assert isinstance(mark, Rectangle)
        assert (mark.fill, mark.dash, mark.stroke_width) == ("filled", "dashed", 9)

    def test_a_shape_from_the_family_is_armed(self):
        overlay, drawer = _overlay("rect")

        _group(drawer, "tool").buttons["ellipse"].click()

        assert overlay.bar.active_tool == "ellipse"
        assert isinstance(_draw(overlay), Ellipse)

    def test_both_heads_reach_the_next_arrow(self):
        overlay, drawer = _overlay("arrow")

        _group(drawer, "both_heads").buttons["both"].click()

        mark = _draw(overlay)
        assert isinstance(mark, Arrow) and mark.both

    @pytest.mark.parametrize("kind,opacity", [("pen", 100), ("pencil", 85), ("marker", 60)])
    def test_a_kind_of_pen_sets_its_opacity_and_the_rail_shows_it(self, kind, opacity):
        overlay, drawer = _overlay("pen")

        _group(drawer, "pen").buttons[kind].click()
        mark = _draw(overlay)

        assert isinstance(mark, Pen)
        assert (mark.kind, round(mark.opacity * 100)) == (kind, opacity)
        assert overlay.bar.button_for_tool("pen").icon_name == kind
        assert _group(drawer, "opacity").readout.text() == f"{opacity}%"

    def test_the_numbers_start_where_they_are_told(self):
        overlay, drawer = _overlay("step")
        stepper = _group(drawer, "step_start")

        stepper.more.click()
        stepper.more.click()
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(500, 300))

        mark = overlay.ink.marks[-1]
        assert isinstance(mark, StepMarker) and mark.number == 3

    def test_a_steps_size_is_its_diameter(self):
        overlay, drawer = _overlay("step")

        _group(drawer, "step_size").track.set_value(40, quietly=False)
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(500, 300))

        assert overlay.ink.marks[-1].diameter == 40

    def test_a_quick_stamp_arms_the_stamp_tool_with_it(self):
        overlay, drawer = _overlay("step")

        _group(drawer, "marker").buttons["star"].click()

        assert overlay.bar.active_tool == "stamp"
        assert overlay.tools.styles.of("stamp").stamp == "star"
        assert _group(drawer, "marker").buttons["star"].lit

    def test_all_stamps_opens_their_menu(self):
        overlay, drawer = _overlay("step")

        _group(drawer, "marker").buttons["stamps"].click()

        assert overlay.bar.active_tool == "stamp"
        assert overlay.popups.current is overlay.menus.stamps

    def test_a_labels_face_size_bold_and_box(self):
        overlay, drawer = _overlay("text")
        before = overlay.tools.styles.of("text")

        _group(drawer, "font").buttons["serif"].click()
        _group(drawer, "text_size").more.click()
        toggles = next(v for v in drawer.views if type(v).__name__ == "TogglesGroup")
        toggles.buttons["bold"].click()

        style = overlay.tools.styles.of("text")
        assert style.font == "serif"
        assert style.text_size == before.text_size + 2
        assert style.bold is not before.bold

    def test_a_highlighters_snap(self):
        overlay, drawer = _overlay("highlighter")

        _group(drawer, "snap").buttons["free"].click()

        assert overlay.tools.styles.of("highlighter").snap == "free"

    def test_a_redaction_family_pick_swaps_the_tool(self):
        overlay, drawer = _overlay("blur")

        _group(drawer, "tool").buttons["spotlight"].click()

        assert overlay.bar.active_tool == "spotlight"
        assert _group(drawer, "dim").readout.text().endswith("%")

    def test_hide_sensitive_is_the_rails_own_switch(self):
        overlay, drawer = _overlay("blur")
        heard = []
        overlay.bar.hideSensitiveToggled.connect(heard.append)

        _group(drawer, "sensitive").button.click()

        assert heard == [True]


class TestMoveAndTheEraser:
    def _selected(self):
        overlay, drawer = _overlay("rect")
        first = _draw(overlay)
        second = _draw(overlay, QPoint(470, 270), QPoint(620, 350))
        overlay.bar.select_tool("select")
        overlay.markpick.select(first)
        return overlay, drawer, first, second

    def test_with_nothing_selected_it_says_what_to_do(self):
        _overlay_, drawer = _overlay("select")

        assert _kinds(drawer) == ["NoteGroup"]

    def test_with_a_mark_selected_it_offers_what_to_do_to_it(self):
        _overlay_, drawer, _first, _second = self._selected()

        assert list(_group(drawer, "act").buttons) == ["duplicate", "front", "back", "delete"]

    def test_bring_to_front_and_back_again_and_undo(self):
        overlay, drawer, first, second = self._selected()
        actions = _group(drawer, "act").buttons

        actions["front"].click()
        assert list(overlay.ink.marks) == [second, first]

        overlay.ink.store.undo()
        assert list(overlay.ink.marks) == [first, second]

    def test_duplicate_and_delete(self):
        overlay, drawer, first, _second = self._selected()
        actions = _group(drawer, "act").buttons

        actions["duplicate"].click()
        assert len(overlay.ink.marks) == 3
        copy = overlay.markpick.selected
        assert copy is not first

        _group(drawer, "act").buttons["delete"].click()
        assert len(overlay.ink.marks) == 2

    def test_erase_all_is_one_step_to_undo(self):
        overlay, _drawer = _overlay("rect")
        _draw(overlay)
        _draw(overlay, QPoint(470, 270), QPoint(620, 350))
        overlay.bar.select_tool("eraser")
        drawer = overlay.tool_options.drawer

        _group(drawer, "erase_all").button.click()
        assert len(overlay.ink.marks) == 0

        overlay.ink.store.undo()
        assert len(overlay.ink.marks) == 2


class TestTheColourPicker:
    def test_the_colour_button_opens_it_and_again_closes_it(self):
        overlay, drawer = _overlay("pen")

        drawer.chip.button.click()
        assert overlay.popups.current is overlay.tool_options.picker
        assert drawer.chip.button.lit

        drawer.chip.button.click()
        assert overlay.popups.current is None

    def test_a_hex_colour_reaches_the_next_mark_and_is_offered_again(self):
        overlay, drawer = _overlay("pen")
        drawer.chip.button.click()
        picker = overlay.tool_options.picker

        picker.hex.selectAll()
        QTest.keyClicks(picker.hex, "12ab34")
        mark = _draw(overlay)

        assert mark.colour.name() == "#12ab34"
        assert "#12ab34" in overlay.tool_options.recent()

    def test_a_drag_through_its_shades_is_one_step_to_undo(self):
        overlay, drawer = _overlay("rect")
        mark = _draw(overlay)
        overlay.bar.select_tool("select")
        overlay.markpick.select(mark)
        overlay.tool_options.drawer.chip.button.click()
        square = overlay.tool_options.picker.square

        QTest.mousePress(square, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
        QTest.mouseMove(square, QPoint(100, 40))
        QTest.mouseRelease(square, Qt.MouseButton.LeftButton, pos=QPoint(150, 50))
        overlay.ink.store.undo()

        assert overlay.ink.marks[-1].colour == mark.colour

    def test_it_follows_a_colour_key(self):
        overlay, drawer = _overlay("pen")
        drawer.chip.button.click()

        QTest.keyClick(overlay, Qt.Key.Key_3)

        assert overlay.tool_options.picker.colour == BLUE

    def test_the_style_is_there_on_the_next_snip(self):
        first, _drawer = _overlay("pen")
        QTest.keyClick(first, Qt.Key.Key_3)
        first.close()

        second, drawer = _overlay("pen")

        assert second.tools.styles is session_styles
        assert drawer.chip.group.colour == BLUE
