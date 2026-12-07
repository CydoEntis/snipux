"""The bar's menus."""

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from snipux import setup_desktop
from snipux.design import font_families
from snipux.design import tokens
from snipux.shapes import Pen, Rectangle
from snipux.overlay import OverlayWindow, watermarking, placement
from snipux.popovers import (
    CaptureModePopover,
    FamilyMenu,
    _CaptureModeRow,
    _DelayRow,
    _MenuSeparator,
)
from snipux.toolbar import _Divider

from overlay_support import (
    _FakeWindowProvider,
    _close_stray_toplevel_windows,
    _send_move,
    make_frame,
    qapp,
)


class TestCaptureModePopoverComposition:
    """SNX-44: the popover carries one row per `tokens.CAPTURE_MODES` entry,
    a separator, then the delay row -- per docs/design/overlay-redesign.md's
    "Capture-mode popover" section.
    """

    def test_contains_one_row_per_capture_mode_token_in_order(self):
        popover = CaptureModePopover()

        expected = [label for label, _icon, _note in tokens.CAPTURE_MODES]
        assert list(popover._rows.keys()) == expected

    def test_contains_the_separator_and_delay_row(self):
        popover = CaptureModePopover()

        assert len(popover.findChildren(_MenuSeparator)) == 1
        assert isinstance(popover._delay_row, _DelayRow)

    def test_default_delay_is_the_first_delay_token(self):
        popover = CaptureModePopover()

        assert popover.delay == tokens.DELAYS[0]
        assert popover._delay_row._value.text() == tokens.DELAYS[0]

    def test_row_label_and_note_match_their_capture_mode_token(self):
        popover = CaptureModePopover()
        label, _icon, note = tokens.CAPTURE_MODES[1]

        row = popover._rows[label]

        assert row._label.text() == label
        assert note in [child.text() for child in row.findChildren(QLabel)]


class TestCaptureModePopoverSelection:
    """SNX-44: 'the selected row is marked with a check and picking a row
    records that mode and closes the popover.'
    """

    def test_first_capture_mode_is_selected_by_default(self):
        popover = CaptureModePopover()

        default_label = tokens.CAPTURE_MODES[0][0]
        assert popover.mode == default_label
        assert popover._rows[default_label].is_selected
        assert all(
            not row.is_selected
            for label, row in popover._rows.items()
            if label != default_label
        )

    def test_clicking_a_row_selects_it_and_deselects_the_rest(self):
        popover = CaptureModePopover()
        target_label = tokens.CAPTURE_MODES[2][0]

        QTest.mouseClick(popover._rows[target_label], Qt.MouseButton.LeftButton)

        assert popover.mode == target_label
        assert popover._rows[target_label].is_selected
        assert all(
            not row.is_selected
            for label, row in popover._rows.items()
            if label != target_label
        )

    def test_clicking_a_row_emits_mode_selected(self):
        popover = CaptureModePopover()
        received = Mock()
        popover.modeSelected.connect(received)
        target_label = tokens.CAPTURE_MODES[1][0]

        QTest.mouseClick(popover._rows[target_label], Qt.MouseButton.LeftButton)

        received.assert_called_once_with(target_label)

    def test_clicking_a_row_closes_the_popover(self):
        popover = CaptureModePopover()
        popover.show()
        target_label = tokens.CAPTURE_MODES[3][0]

        QTest.mouseClick(popover._rows[target_label], Qt.MouseButton.LeftButton)

        assert not popover.isVisible()

    def test_unselected_row_shows_no_check(self):
        # isHidden(), not isVisible(): this popover is never shown here, and
        # isVisible() always reads False for a child of an unshown top-level
        # widget regardless of its own setVisible() call -- isHidden()
        # reflects the widget's own explicit show/hide state instead.
        popover = CaptureModePopover()

        other_label = tokens.CAPTURE_MODES[1][0]

        assert popover._rows[other_label]._check.isHidden()

    def test_selected_row_shows_the_check(self):
        popover = CaptureModePopover()

        default_label = tokens.CAPTURE_MODES[0][0]
        assert not popover._rows[default_label]._check.isHidden()


class TestCaptureModePopoverDelay:
    """SNX-44: 'the delay row cycles through tokens.DELAYS in order and
    wraps back to the first value.'
    """

    def test_clicking_the_delay_row_cycles_through_every_token_in_order(self):
        popover = CaptureModePopover()

        for expected in tokens.DELAYS[1:]:
            QTest.mouseClick(popover._delay_row, Qt.MouseButton.LeftButton)
            assert popover.delay == expected
            assert popover._delay_row._value.text() == expected

    def test_cycling_past_the_last_delay_wraps_to_the_first(self):
        popover = CaptureModePopover()
        for _ in range(len(tokens.DELAYS) - 1):
            QTest.mouseClick(popover._delay_row, Qt.MouseButton.LeftButton)
        assert popover.delay == tokens.DELAYS[-1]

        QTest.mouseClick(popover._delay_row, Qt.MouseButton.LeftButton)

        assert popover.delay == tokens.DELAYS[0]

    def test_clicking_the_delay_row_emits_delay_changed(self):
        popover = CaptureModePopover()
        received = Mock()
        popover.delayChanged.connect(received)

        QTest.mouseClick(popover._delay_row, Qt.MouseButton.LeftButton)

        received.assert_called_once_with(tokens.DELAYS[1])

    def test_clicking_the_delay_row_does_not_close_the_popover(self):
        popover = CaptureModePopover()
        popover.show()

        QTest.mouseClick(popover._delay_row, Qt.MouseButton.LeftButton)

        assert popover.isVisible()

    def test_clicking_the_delay_row_does_not_change_the_capture_mode(self):
        popover = CaptureModePopover()

        QTest.mouseClick(popover._delay_row, Qt.MouseButton.LeftButton)

        assert popover.mode == tokens.CAPTURE_MODES[0][0]


class TestCaptureModePopoverPositioning:
    """SNX-44: 'the popover opens above the bar when there is room above it
    and below the bar when there is not,' per the spec's rule: "if bar top
    > 300px, place the popover at bar_top - popover_height - 8; otherwise
    place it below the bar."
    """

    def test_opens_above_the_bar_when_bar_top_is_past_the_threshold(self):
        popover = CaptureModePopover()
        bar_geometry = QRect(200, 400, 600, 48)
        assert bar_geometry.top() > CaptureModePopover._UP_THRESHOLD

        popover.reposition(bar_geometry, QRectF(0, 0, 1600, 1000))

        expected_top = (
            bar_geometry.top() - popover.geometry().height() - tokens.Metric.MENU_OFFSET
        )
        assert popover.geometry().top() == expected_top
        assert popover.geometry().bottom() < bar_geometry.top()

    def test_opens_below_the_bar_when_bar_top_is_at_or_under_the_threshold(self):
        popover = CaptureModePopover()
        bar_geometry = QRect(200, 250, 600, 48)
        assert bar_geometry.top() <= CaptureModePopover._UP_THRESHOLD

        popover.reposition(bar_geometry, QRectF(0, 0, 1600, 1000))

        expected_top = bar_geometry.bottom() + tokens.Metric.MENU_OFFSET
        assert popover.geometry().top() == expected_top
        assert popover.geometry().top() > bar_geometry.bottom() - 1

    def test_width_matches_the_menu_width_token(self):
        popover = CaptureModePopover()

        popover.reposition(QRect(200, 250, 600, 48), QRectF(0, 0, 1600, 1000))

        assert popover.geometry().width() == tokens.Metric.MENU_W

    def test_horizontal_position_clamps_inside_the_window(self):
        popover = CaptureModePopover()
        bar_geometry = QRect(0, 250, 50, 48)  # far left, narrow bar

        popover.reposition(bar_geometry, QRectF(0, 0, 1600, 1000))

        assert popover.geometry().left() >= 0
        assert popover.geometry().right() <= 1600


class TestCaptureModePopoverOverlayIntegration:
    """SNX-44: the popover wired into `OverlayWindow` -- opened from the
    bar's capture chip and closed either by picking a row or by clicking
    outside it, mirroring how SNX-40/41/42 wired `FloatingBar`/the trays in.
    """

    def _overlay(self, size=(1600, 1000)):
        frame = make_frame(image_size=size, logical_size=size)
        return OverlayWindow(frame)

    def test_clicking_the_chip_opens_the_popover(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 200, 150))

        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)

        assert overlay.menus.capture.isVisible()

    def test_clicking_the_chip_again_closes_the_popover(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 200, 150))
        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        assert overlay.menus.capture.isVisible()

        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)

        assert not overlay.menus.capture.isVisible()

    def test_popover_opens_above_the_bar_when_the_selection_sits_low(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        # A low selection pushes the bar well past the 300px threshold.
        overlay.set_selection(QRect(400, 700, 200, 150))
        assert overlay.bar.geometry().top() > CaptureModePopover._UP_THRESHOLD

        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)

        assert overlay.menus.capture.geometry().bottom() < overlay.bar.geometry().top()

    def test_popover_opens_below_the_bar_when_the_selection_sits_high(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        # A high selection keeps the bar's top at or under the threshold.
        overlay.set_selection(QRect(400, 50, 200, 150))
        assert overlay.bar.geometry().top() <= CaptureModePopover._UP_THRESHOLD

        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)

        assert overlay.menus.capture.geometry().top() > overlay.bar.geometry().bottom() - 1

    def test_picking_a_mode_records_it_and_updates_the_chip_label(self):
        overlay = self._overlay()
        # Window arms only where a provider can answer; without one it falls
        # back to Region before the label is ever checked.
        overlay.picking.provider = _FakeWindowProvider(QRectF(0, 0, 100, 100))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 200, 150))
        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        # Window, because it arms rather than capturing -- this test is only
        # about the generic "picking a row records the label and updates the
        # chip" mechanism every row shares, and Full screen or Browser would
        # finish the snip underneath it.
        target_label = "Window"

        QTest.mouseClick(overlay.menus.capture._rows[target_label], Qt.MouseButton.LeftButton)

        assert overlay.picking.mode == target_label
        assert overlay.bar._chip._text_label.text() == target_label
        assert not overlay.menus.capture.isVisible()

    def test_switching_back_to_region_shrinks_and_recentres_the_bar(self):
        """SNX-68: Region's own label is short enough to fit at the bar's
        construction-time width, which is exactly why the underlying bug
        stayed invisible until a wider mode was picked -- and,
        symmetrically, why switching *back* to Region is where a bar left
        sized for that wider label would show up. Full screen (unlike
        Region) also changes `selection.rect`, which already forced a
        reposition through `set_selection` before this ticket; picking
        Region again changes only the label, so this is the case that
        isolates `set_capture_mode` itself needing to reposition.
        """
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 200, 150))
        # The popover is opened directly rather than through the bar: the
        # overlay's bar carries no mode chip any more (the handoff's
        # post-selection bars have no mode control), so there is nothing on
        # it to click. What this test is actually about -- that picking a
        # mode leaves the bar centred on the selection -- is unchanged.
        overlay.menus.toggle_capture()
        full_screen_label = tokens.CAPTURE_MODES[2][0]
        QTest.mouseClick(overlay.menus.capture._rows[full_screen_label], Qt.MouseButton.LeftButton)
        expected_center = round(overlay.selection.rect.center().x())
        assert abs(overlay.bar.geometry().center().x() - expected_center) <= 1

        overlay.menus.toggle_capture()
        region_label = tokens.CAPTURE_MODES[0][0]
        QTest.mouseClick(overlay.menus.capture._rows[region_label], Qt.MouseButton.LeftButton)

        # Region never touches `selection.rect` on its own, so the selection
        # -- and therefore where the bar ought to be centred -- is
        # unchanged from the Full screen pick above.
        assert round(overlay.selection.rect.center().x()) == expected_center
        assert abs(overlay.bar.geometry().center().x() - expected_center) <= 1

    def test_cycling_the_delay_row_updates_the_overlays_delay(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 200, 150))
        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)

        QTest.mouseClick(overlay.menus.capture._delay_row, Qt.MouseButton.LeftButton)

        assert overlay.delayed.delay == tokens.DELAYS[1]

    def test_clicking_outside_the_popover_closes_it_without_changing_the_mode(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 200, 150))
        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        assert overlay.menus.capture.isVisible()
        original_mode = overlay.picking.mode

        # A point on the frozen desktop, far from both the popover and any
        # other chrome -- the top-left corner is always clear of both.
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))

        assert not overlay.menus.capture.isVisible()
        assert overlay.picking.mode == original_mode

    def test_popover_hides_when_the_overlay_is_hidden(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 200, 150))
        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        assert overlay.menus.capture.isVisible()

        overlay.hide()

        assert not overlay.menus.capture.isVisible()

    def test_popover_hides_when_the_selection_is_cleared(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 200, 150))
        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        assert overlay.menus.capture.isVisible()

        overlay.set_selection(None)

        assert not overlay.menus.capture.isVisible()


class TestFamilyMenuComposition:
    """A family's menu carries every sibling, in the family's own order."""

    def test_the_shapes_menu_lists_the_handoffs_shapes_and_no_crop(self):
        # #78: Crop was a fifth row, and it drew a dashed box that cropped
        # nothing. Callout joined afterwards, named as a shape sibling by
        # docs/design/bars/README.md:78.
        menu = FamilyMenu("shapes")

        assert list(menu._rows) == ["rect", "ellipse", "line", "arrow", "callout"]
        assert "crop" not in tokens.TOOLS
        assert menu.width() == tokens.BarMetric.MENU_W_SHAPES

    def test_each_shape_row_carries_its_key(self):
        menu = FamilyMenu("shapes")

        keys = {tool: row._shortcut for tool, row in menu._rows.items()}

        assert keys == {
            "rect": "R", "ellipse": "O", "line": "L", "arrow": "A", "callout": "C",
        }

    def test_the_redaction_menu_says_what_each_one_guarantees(self):
        menu = FamilyMenu("redact")

        assert list(menu._rows) == ["blur", "pixelate", "blackout", "spotlight"]
        assert menu.width() == tokens.BarMetric.MENU_W_REDACT
        assert [row._note for row in menu._rows.values()] == [
            "Softens it — shapes still readable",
            "Blocky, obviously deliberate",
            "Solid bar. Nothing to reconstruct",
            "Dims everything else, not this",
        ]

    @pytest.mark.parametrize(
        "family,width",
        [
            ("shapes", tokens.BarMetric.MENU_W_SHAPES),
            ("redact", tokens.BarMetric.MENU_W_REDACT),
        ],
    )
    def test_its_width_is_the_whole_menu_border_included(self, family, width):
        # The handoff's own warning: its style popover, authored at 216px,
        # rendered 238px once padding and border were added outside it.
        menu = FamilyMenu(family)
        menu.resize(menu.sizeHint())

        assert menu.grab().deviceIndependentSize().width() == width


class TestFamilyMenuSelection:
    def test_the_first_sibling_is_ticked_by_default(self):
        menu = FamilyMenu("shapes")

        assert menu.current == "rect"
        assert menu._rows["rect"].is_selected
        assert not any(row.is_selected for tool, row in menu._rows.items() if tool != "rect")

    def test_clicking_a_row_ticks_it_names_it_and_closes(self):
        menu = FamilyMenu("redact")
        menu.show()
        received = Mock()
        menu.siblingPicked.connect(received)

        QTest.mouseClick(menu._rows["blackout"], Qt.MouseButton.LeftButton)

        received.assert_called_once_with("blackout")
        assert menu.current == "blackout"
        assert not menu.isVisible()


class TestFamilyMenuOverlayIntegration:
    """Each notched slot's menu, wired into `OverlayWindow`."""

    def _overlay(self, selection=QRect(400, 200, 400, 300)):
        frame = make_frame(image_size=(1600, 1000), logical_size=(1600, 1000))
        overlay = OverlayWindow(frame)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(selection)
        return overlay

    @staticmethod
    def _notch(overlay, family: str) -> FamilyMenu:
        slot = overlay.bar._tool_buttons[family]
        if not slot.is_active:
            # The first click anywhere on a slot arms it; the menu is next.
            QTest.mouseClick(slot, Qt.MouseButton.LeftButton)
        QTest.mouseClick(slot.notch, Qt.MouseButton.LeftButton)
        return overlay.menus.families[family]

    @pytest.mark.parametrize("family", ["shapes", "redact"])
    def test_a_notch_opens_its_menu(self, family):
        overlay = self._overlay()

        menu = self._notch(overlay, family)

        assert menu.isVisible()

    def test_the_notch_again_closes_it(self):
        overlay = self._overlay()
        self._notch(overlay, "shapes")

        menu = self._notch(overlay, "shapes")

        assert not menu.isVisible()

    def test_a_right_click_on_the_slot_opens_it_too(self):
        overlay = self._overlay()

        overlay.bar._tool_buttons["redact"].rightClicked.emit()

        assert overlay.menus.families["redact"].isVisible()

    def test_one_menu_is_open_at_a_time(self):
        overlay = self._overlay()
        self._notch(overlay, "shapes")

        self._notch(overlay, "redact")

        assert overlay.menus.families["redact"].isVisible()
        assert not overlay.menus.families["shapes"].isVisible()

    def test_picking_a_sibling_arms_it_and_the_slot_shows_it(self):
        overlay = self._overlay()
        menu = self._notch(overlay, "shapes")

        QTest.mouseClick(menu._rows["arrow"], Qt.MouseButton.LeftButton)

        assert overlay.bar.active_tool == "arrow"
        assert not menu.isVisible()
        slot = overlay.bar._tool_buttons["shapes"]
        assert slot._icon_name == "arrow"
        assert slot.is_active

    def test_callout_is_a_shapes_sibling_picked_like_the_others(self):
        overlay = self._overlay()
        menu = self._notch(overlay, "shapes")
        assert "callout" in menu._rows

        QTest.mouseClick(menu._rows["callout"], Qt.MouseButton.LeftButton)

        assert overlay.bar.active_tool == "callout"
        assert not menu.isVisible()
        slot = overlay.bar._tool_buttons["shapes"]
        assert slot._icon_name == "callout"
        assert slot.is_active

    def test_the_slot_arms_whichever_sibling_was_used_last(self):
        overlay = self._overlay()
        QTest.mouseClick(
            self._notch(overlay, "shapes")._rows["ellipse"], Qt.MouseButton.LeftButton
        )
        QTest.mouseClick(overlay.bar._tool_buttons["pen"], Qt.MouseButton.LeftButton)
        assert overlay.bar._tool_buttons["shapes"]._icon_name == "ellipse"

        QTest.mouseClick(overlay.bar._tool_buttons["shapes"], Qt.MouseButton.LeftButton)

        assert overlay.bar.active_tool == "ellipse"
        assert not overlay.menus.families["shapes"].isVisible(), "a click uses the slot"

    def test_reopening_ticks_the_sibling_the_slot_shows(self):
        overlay = self._overlay()
        overlay.bar.select_tool("line")

        menu = self._notch(overlay, "shapes")

        assert menu._rows["line"].is_selected

    def test_clicking_a_tool_closes_an_open_menu(self):
        overlay = self._overlay()
        menu = self._notch(overlay, "redact")

        QTest.mouseClick(overlay.bar._tool_buttons["text"], Qt.MouseButton.LeftButton)

        assert not menu.isVisible()
        assert overlay.bar.active_tool == "text"

    def test_clicking_outside_closes_it_and_does_nothing_else(self):
        overlay = self._overlay()
        menu = self._notch(overlay, "shapes")
        original = overlay.bar.active_tool

        # On the dimmed frame, where a press would otherwise start a new
        # selection.
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))

        assert not menu.isVisible()
        assert overlay.bar.active_tool == original
        assert overlay.selection.rect == QRect(400, 200, 400, 300)

    def test_esc_closes_an_open_menu_and_nothing_else(self):
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(
                colour=QColor(255, 0, 0), stroke_width=4,
                start=QPointF(450, 250), end=QPointF(500, 300),
            )
        )
        menu = self._notch(overlay, "redact")

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert not menu.isVisible()
        assert len(overlay.ink.marks) == 1
        assert overlay.selection.rect == QRect(400, 200, 400, 300)

    def test_it_opens_above_the_bar_centred_on_its_slot(self):
        overlay = self._overlay()

        menu = self._notch(overlay, "shapes")

        bar = QRectF(overlay.bar.geometry())
        slot = QRectF(overlay.bar.slot_rect("shapes", overlay))
        geometry = QRectF(menu.geometry())
        assert geometry.bottom() == bar.top() - tokens.BarMetric.MENU_OFFSET
        assert geometry.center().x() == pytest.approx(slot.center().x(), abs=1)

    def test_it_opens_below_the_bar_when_there_is_no_room_above(self):
        overlay = self._overlay(selection=QRect(400, 10, 400, 40))

        menu = self._notch(overlay, "shapes")

        bar = QRectF(overlay.bar.geometry())
        geometry = QRectF(menu.geometry())
        assert geometry.top() == bar.bottom() + tokens.BarMetric.MENU_OFFSET
        assert overlay.placement.bounds().contains(geometry)

    def test_it_hides_when_the_overlay_is_hidden(self):
        overlay = self._overlay()
        menu = self._notch(overlay, "shapes")

        overlay.hide()

        assert not menu.isVisible()

    def test_it_hides_when_the_selection_is_cleared(self):
        overlay = self._overlay()
        menu = self._notch(overlay, "redact")

        overlay.set_selection(None)

        assert not menu.isVisible()


class TestFamilyMenuRowsStayClickable:
    """The tool hint strip gives way to an open family menu.

    Hovering a slot shows the strip just under the bar. With the bar above
    the selection a family menu opens below the bar as well, and the strip
    sat on top of its first row: a click on Rectangle landed on the strip,
    the menu stayed open and the shape stayed what it was -- reported as not
    being able to switch shape until another tool had been picked first.
    Driven through the window, hover first, the way a pointer arrives.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay(self, placement):
        # The whole offscreen screen, so every point is on a real widget at
        # any scale factor.
        screen = QGuiApplication.primaryScreen().geometry()
        width, height = screen.width(), screen.height()
        overlay = OverlayWindow(make_frame(image_size=(width, height), logical_size=(width, height)))
        overlay.setGeometry(0, 0, width, height)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        margin = height // 10
        if placement == "below":
            overlay.set_selection(QRect(margin, margin, width - 2 * margin, height // 3))
        else:
            # A short strip at the bottom: a tall selection there now gets
            # the bar inside its foot rather than above it.
            overlay.set_selection(QRect(margin, height - 104, width - 2 * margin, 100))
        QApplication.processEvents()
        bar, selection = overlay.bar.geometry(), overlay.selection.rect
        if placement == "below":
            assert bar.top() > selection.bottom()
        else:
            assert bar.bottom() < selection.top()
        return overlay

    @staticmethod
    def _move_to(overlay, widget):
        point = widget.mapTo(overlay, widget.rect().center())
        QTest.mouseMove(overlay.windowHandle(), point)
        QApplication.processEvents()
        return point

    def _click(self, overlay, widget):
        point = self._move_to(overlay, widget)
        QTest.mouseClick(
            overlay.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point
        )
        QApplication.processEvents()

    @pytest.mark.parametrize("placement", ["below", "above"])
    def test_every_shape_row_can_be_picked_after_hovering_the_slot(self, placement):
        overlay = self._overlay(placement)
        bar = overlay.bar
        slot = bar._tool_buttons["shapes"]
        menu = overlay.menus.families["shapes"]

        for tool in ("ellipse", "rect", "line", "arrow", "rect"):
            self._move_to(overlay, slot)
            if not slot.is_active:
                self._click(overlay, slot)
            self._click(overlay, slot._notch)
            assert not menu.isHidden()
            assert overlay.tool_hint.strip.isHidden()
            row = menu._rows[tool]
            hit = overlay.childAt(row.mapTo(overlay, row.rect().center()))
            assert hit is row or row.isAncestorOf(hit), f"{tool} row is under {type(hit).__name__}"

            self._click(overlay, row)

            assert bar.active_tool == tool
            assert menu.isHidden()
            assert overlay.tool_hint.strip.isVisible()

    def test_hovering_the_slots_with_a_menu_open_keeps_the_hint_away(self):
        overlay = self._overlay("above")
        bar = overlay.bar
        bar.select_tool("blur")
        self._click(overlay, bar._tool_buttons["redact"]._notch)
        assert not overlay.menus.families["redact"].isHidden()

        for slot in bar._tool_buttons.values():
            self._move_to(overlay, slot)
            assert overlay.tool_hint.strip.isHidden()

    def test_closing_the_menu_brings_the_hint_back(self):
        overlay = self._overlay("above")
        notch = overlay.bar._tool_buttons["shapes"]._notch
        overlay.bar.select_tool("rect")
        self._click(overlay, notch)
        assert overlay.tool_hint.strip.isHidden()

        self._click(overlay, notch)

        assert overlay.menus.families["shapes"].isHidden()
        assert overlay.tool_hint.strip.isVisible()


class TestAnArmedFamilySlotOpensItsMenu:
    """A click on a shape or redaction slot that is already armed opens its
    menu, and the next one closes it (#77).

    Reported as having to click in one exact place for anything to open:
    the menu answered only to a 9px triangle in the slot's corner, and a
    click anywhere else armed the shape the slot already had. Driven through
    the window, hover first, the way a pointer arrives.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay(self):
        # The whole offscreen screen, so every point is on a real widget at
        # any scale factor.
        screen = QGuiApplication.primaryScreen().geometry()
        width, height = screen.width(), screen.height()
        overlay = OverlayWindow(make_frame(image_size=(width, height), logical_size=(width, height)))
        overlay.setGeometry(0, 0, width, height)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        margin = height // 10
        overlay.set_selection(QRect(margin, margin, width - 2 * margin, height // 3))
        QApplication.processEvents()
        return overlay

    @staticmethod
    def _click(overlay, widget, local=None):
        point = widget.mapTo(overlay, widget.rect().center() if local is None else local)
        QTest.mouseMove(overlay.windowHandle(), point)
        QApplication.processEvents()
        QTest.mouseClick(
            overlay.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point
        )
        QApplication.processEvents()

    def test_rectangle_then_ellipse_from_the_menu_then_the_menu_again(self):
        overlay = self._overlay()
        bar = overlay.bar
        slot = bar._tool_buttons["shapes"]
        menu = overlay.menus.families["shapes"]
        self._click(overlay, slot)
        assert bar.active_tool == "rect"
        assert menu.isHidden(), "the first click arms the shape the slot shows"
        self._click(overlay, slot)
        assert not menu.isHidden()
        self._click(overlay, menu._rows["ellipse"])
        assert bar.active_tool == "ellipse"
        assert menu.isHidden()

        self._click(overlay, slot)

        assert not menu.isHidden()
        assert bar.active_tool == "ellipse"

    @pytest.mark.parametrize("family", ["shapes", "redact"])
    def test_each_click_on_the_armed_slot_opens_or_closes_its_menu(self, family):
        overlay = self._overlay()
        bar = overlay.bar
        slot = bar._tool_buttons[family]
        menu = overlay.menus.families[family]
        self._click(overlay, slot)
        armed = bar.active_tool

        opened = []
        for _ in range(3):
            self._click(overlay, slot)
            opened.append(not menu.isHidden())

        assert opened == [True, False, True]
        assert bar.active_tool == armed

    def test_the_click_that_opens_the_menu_closes_the_style_popover(self):
        overlay = self._overlay()
        bar = overlay.bar
        slot = bar._tool_buttons["shapes"]
        self._click(overlay, slot)
        self._click(overlay, bar._style_dot)
        assert not overlay.tools.style_popover.isHidden()

        self._click(overlay, slot)

        assert overlay.tools.style_popover.isHidden()
        assert not overlay.menus.families["shapes"].isHidden()

    def test_a_press_just_off_the_triangle_still_opens_the_menu(self):
        overlay = self._overlay()
        bar = overlay.bar
        slot = bar._tool_buttons["shapes"]
        self._click(overlay, slot)
        armed = bar.active_tool
        side = tokens.BarMetric.BTN

        # Inside the corner the notch answers to, outside the 9px box its
        # triangle is drawn in.
        self._click(overlay, slot, QPoint(side - 11, side - 11))

        assert not overlay.menus.families["shapes"].isHidden()
        assert bar.active_tool == armed


class TestCaptureModeRowSizing:
    """SNX-75: `_CaptureModeRow` and `_DelayRow` are `QPushButton`s whose
    real content -- glyph, two-line label, check mark -- lives in a child
    layout rather than the button's own text()/icon(), the same shape
    `_PillButton` was in for SNX-59. Left unfixed, `QPushButton.sizeHint()`
    falls back to its placeholder-text measurement (48x12 per the ticket)
    instead of the ~45px a 12.5px name over an 11px note plus top/bottom
    padding actually needs, and the popover's QVBoxLayout collapses every
    row to that sliver.
    """

    def test_capture_mode_row_size_hint_matches_its_child_layout(self):
        row = _CaptureModeRow("Region", "crop", "Drag any rectangle")

        assert row.sizeHint() == row.layout().sizeHint()
        assert row.minimumSizeHint() == row.sizeHint()

    def test_delay_row_size_hint_matches_its_child_layout(self):
        row = _DelayRow()

        assert row.sizeHint() == row.layout().sizeHint()
        assert row.minimumSizeHint() == row.sizeHint()

    def test_row_height_grows_with_the_font_it_actually_renders_with(self, monkeypatch):
        # Acceptance criterion: "a row's height comes from the fonts and
        # metrics it renders with, not a fixed number." Bumping the label
        # font's own pixel size (read at construction time, same as every
        # other row) must grow the row's sizeHint in step -- a fixed-number
        # height wouldn't move at all.
        small = _CaptureModeRow("Region", "crop", "Drag any rectangle")

        monkeypatch.setattr(tokens.Font, "MENU_LABEL", (30.0, 500))
        big = _CaptureModeRow("Region", "crop", "Drag any rectangle")

        assert big.sizeHint().height() > small.sizeHint().height()

    def test_row_is_tall_enough_for_its_glyph_and_two_line_label(self):
        # The ticket's own arithmetic, computed from the real fonts rather
        # than restated as a literal: a 12.5px name over an 11px note (with
        # the row's own inter-line gap) versus the 16px glyph, whichever is
        # taller, plus MENU_ROW_PAD_V top and bottom.
        row = _CaptureModeRow("Full screen", "monitor", "Whole display")
        row.resize(row.sizeHint())
        row.grab()
        metric = tokens.Metric

        label_font = QFont(font_families().ui)
        size, weight = tokens.Font.MENU_LABEL
        label_font.setPixelSize(round(size))
        label_font.setWeight(QFont.Weight(weight))

        note_font = QFont(font_families().ui)
        size, weight = tokens.Font.MENU_NOTE
        note_font.setPixelSize(round(size))
        note_font.setWeight(QFont.Weight(weight))

        text_height = (
            QFontMetricsF(label_font).height()
            + row._LABEL_GAP
            + QFontMetricsF(note_font).height()
        )
        content_height = max(row._ICON_SIZE, text_height)
        min_height = content_height + 2 * metric.MENU_ROW_PAD_V

        assert row.height() >= min_height


class TestPopoverHeightReflectsItsChildren:
    """SNX-75 acceptance: 'the popover's own height is the sum of its rows,
    separator and padding rather than a collapsed value' -- checked against
    the actual laid-out children, not a hand re-derived number, so this
    would fail the same way the ticket's own 262x83 measurement did before
    the row fix.
    """

    def test_capture_mode_popover_height_equals_its_rows_plus_separator_plus_padding(self):
        popover = CaptureModePopover()
        popover.resize(popover.sizeHint())
        popover.grab()
        metric = tokens.Metric

        separator = popover.findChild(_MenuSeparator)
        children_height = (
            sum(row.height() for row in popover._rows.values())
            + separator.height()
            + popover._delay_row.height()
        )

        assert popover.height() == children_height + 2 * metric.MENU_PAD

    def test_capture_mode_popover_height_is_no_longer_collapsed(self):
        # Before SNX-75, five rows collapsed to ~12px apiece (see
        # `_CaptureModeRow`'s own docstring for the ticket's 262x83
        # measurement) -- comfortably under 100px total. A real popover with
        # four two-line mode rows, a separator and a delay row needs well
        # over that.
        popover = CaptureModePopover()

        assert popover.sizeHint().height() > 150

    @pytest.mark.parametrize("family", ["shapes", "redact"])
    def test_a_family_menus_height_equals_its_rows_plus_padding(self, family):
        menu = FamilyMenu(family)
        menu.resize(menu.sizeHint())
        menu.grab()
        metric = tokens.BarMetric

        children_height = sum(row.height() for row in menu._rows.values())

        assert menu.height() == children_height + 2 * (metric.MENU_PAD + metric.BORDER)

    @pytest.mark.parametrize("family", ["shapes", "redact"])
    def test_a_family_menus_rows_are_not_collapsed(self, family):
        menu = FamilyMenu(family)
        pad_v, _pad_h = tokens.BarMetric.MENU_ROW_PAD

        assert all(
            row.sizeHint().height() >= tokens.BarMetric.MENU_ROW_ICON + 2 * pad_v
            for row in menu._rows.values()
        )

    def test_reposition_uses_the_corrected_uncollapsed_height(self):
        # AC: "the popover still opens above the bar when there is room and
        # below it when there is not, at its corrected height" -- both
        # branches already read `self.sizeHint().height()`, so the fix here
        # is just that height no longer being a collapsed value.
        popover = CaptureModePopover()
        bar_geometry = QRect(200, 400, 600, 48)
        assert bar_geometry.top() > CaptureModePopover._UP_THRESHOLD

        popover.reposition(bar_geometry, QRectF(0, 0, 1600, 1000))

        assert popover.geometry().height() > 150
        assert popover.geometry().bottom() < bar_geometry.top()


class TestPopoverChildrenAreNeverClippedBelowSizeHint:
    """SNX-75 acceptance: 'a test opens each popover and fails if any child
    is laid out smaller than its sizeHint.' `grab()` forces a real layout
    pass offscreen, per CLAUDE.md and mirroring `TestPillButtonLabelWidth`'s
    own convention -- `sizeHint()`/`geometry()` alone can hold stale
    pre-layout values.

    Height only, not width: every row is deliberately stretched to the
    popover's own fixed `MENU_W` column by the parent `QVBoxLayout`
    (`CaptureModePopover`/`FamilyMenu` both `setFixedWidth`), the same
    way `_MenuSeparator`'s width is never its own sizeHint's either -- width
    is a layout choice, not a symptom of the collapse this ticket fixes.
    The defect this test guards, per the ticket's own measurements, is
    rows/popovers laid out *shorter* than the content they render.
    """

    def _assert_no_child_is_clipped(self, popover: QWidget) -> None:
        for child in popover.findChildren(QWidget):
            granted = child.geometry().height()
            hint = child.sizeHint().height()
            assert granted >= hint, (
                f"{child!r} granted {granted}px tall but its own sizeHint asks for {hint}px"
            )

    def test_capture_mode_popover_opens_with_no_child_clipped(self):
        popover = CaptureModePopover()
        popover.resize(popover.sizeHint())
        popover.grab()

        self._assert_no_child_is_clipped(popover)

    @pytest.mark.parametrize("family", ["shapes", "redact"])
    def test_a_family_menu_opens_with_no_child_clipped(self, family):
        menu = FamilyMenu(family)
        menu.resize(menu.sizeHint())
        menu.grab()

        self._assert_no_child_is_clipped(menu)

    def test_a_collapsed_row_would_fail_this_measurement(self):
        # Proves the measurement above actually bites: forcing a row back
        # down to a fixed height shorter than its own sizeHint reproduces
        # exactly the collapse the ticket reports.
        popover = CaptureModePopover()
        popover.resize(popover.sizeHint())
        popover.grab()
        row = next(iter(popover._rows.values()))

        row.setFixedHeight(12)
        popover.grab()

        with pytest.raises(AssertionError):
            self._assert_no_child_is_clipped(popover)


class TestAPressOnChromeIsNotAPressOnTheOverlay:
    """The bar, the trays, the popovers, the toast and the HUD swallow
    their own presses -- see `overlay.BarChrome`.

    The class above is the rule this one is the exception to: a press on
    the dimmed frame starts a fresh region drag, which is right for the
    frame and ruinous for the chrome sitting on it. Missing a tool button
    by a pixel and hitting the bar's own background threw away the
    selection the user had just dragged out.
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

    def _selected(self, overlay) -> QRect:
        """A real drag, the way the app's own only path to a selection
        goes -- never `set_selection`, which would prove nothing about the
        press that follows it.
        """
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(150, 150))
        QTest.mouseMove(overlay, QPoint(550, 450))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(550, 450))
        assert overlay.selection.rect == QRect(150, 150, 400, 300)
        return QRect(overlay.selection.rect)

    @staticmethod
    def _background_of(widget) -> QPoint:
        """A point on `widget` that belongs to `widget` itself rather than
        to one of its buttons -- the near miss this is all about.
        """
        pos = QPoint(widget.width() - 4, widget.height() // 2)
        assert widget.childAt(pos) is None, "meant to be its own background"
        return pos

    def _press(self, widget, pos=None) -> None:
        QTest.mousePress(
            widget,
            Qt.MouseButton.LeftButton,
            pos=pos or QPoint(widget.width() // 2, widget.height() // 2),
        )

    def test_a_press_on_the_bars_own_background_keeps_the_selection(self):
        overlay = self._overlay()
        before = self._selected(overlay)

        self._press(overlay.bar, self._background_of(overlay.bar))

        assert overlay.selection.rect == before
        assert overlay.region_drag.anchor is None

    def test_a_press_on_a_divider_inside_the_bar_stops_at_the_bar(self):
        # The dividers, pills and separators carry nothing of their own:
        # their presses reach a container that consumes, which is why
        # `BarChrome` is only on the containers.
        overlay = self._overlay()
        before = self._selected(overlay)
        divider = overlay.bar.findChild(_Divider)

        self._press(divider)

        assert overlay.selection.rect == before

    def test_a_press_on_the_popovers_background_neither_closes_nor_draws(self):
        # The popover opens over the selection, so a leaked press here
        # lands where the armed tool draws -- it has to be armed for this
        # to be asking anything.
        overlay = self._overlay()
        before = self._selected(overlay)
        overlay.bar.select_tool("arrow")
        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        assert overlay.menus.capture.isVisible()

        self._press(overlay.menus.capture, self._background_of(overlay.menus.capture))

        assert overlay.menus.capture.isVisible(), "only a press outside closes it"
        assert overlay.selection.rect == before
        assert overlay.ink.in_progress is None

    def test_a_press_on_the_toast_keeps_the_selection(self):
        overlay = self._overlay()
        before = self._selected(overlay)
        overlay.notices.say("copy", "Copied to clipboard")

        self._press(overlay.notices.toast)

        assert overlay.selection.rect == before

    def test_a_press_on_the_hud_keeps_the_selection(self):
        # Full-width chrome, so this is the one that costs something: the
        # strip it covers can no longer be dragged through. A toolbar
        # behaves the same way everywhere else.
        overlay = self._overlay()
        overlay.notices.set_hints_enabled(True)
        before = self._selected(overlay)
        assert overlay.notices.hud.isVisible()

        self._press(overlay.notices.hud)

        assert overlay.selection.rect == before

    def _open_family_menu(self, overlay, family: str) -> FamilyMenu:
        overlay.bar.select_tool(overlay.bar.family_choice(family))
        QTest.mouseClick(overlay.bar._tool_buttons[family].notch, Qt.MouseButton.LeftButton)
        menu = overlay.menus.families[family]
        assert menu.isVisible()
        return menu

    def test_a_press_on_a_family_menu_row_reaches_the_row_not_the_frame(self):
        # The one that bites: a press the frame's handler saw first would
        # close the menu before the row's click landed, so every row would
        # look dead. The menu opens over the selection with the pen armed,
        # so a leaked press would start a stroke as well.
        overlay = self._overlay()
        before = self._selected(overlay)
        overlay.bar.select_tool("pen")
        menu = self._open_family_menu(overlay, "shapes")
        row = menu._rows["ellipse"]
        centre = row.rect().center()
        assert QRectF(before).contains(QPointF(row.mapTo(overlay, centre)))

        QTest.mousePress(row, Qt.MouseButton.LeftButton, pos=centre)

        assert menu.isVisible()
        assert overlay.ink.in_progress is None
        assert overlay.selection.rect == before

        QTest.mouseRelease(row, Qt.MouseButton.LeftButton, pos=centre)

        assert overlay.bar.active_tool == "ellipse"
        assert not menu.isVisible()
        assert overlay.ink.marks == ()

    def test_a_press_on_a_family_menus_own_background_keeps_it_open(self):
        overlay = self._overlay()
        before = self._selected(overlay)
        overlay.bar.select_tool("pen")
        menu = self._open_family_menu(overlay, "redact")

        self._press(menu, self._background_of(menu))

        assert menu.isVisible()
        assert overlay.selection.rect == before
        assert overlay.ink.in_progress is None

    def test_a_press_on_the_open_style_popover_keeps_it_open(self):
        overlay = self._overlay()
        before = self._selected(overlay)
        overlay.bar.select_tool("pen")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        popover = overlay.tools.style_popover
        assert popover.isVisible()

        self._press(popover, self._background_of(popover))

        assert popover.isVisible()
        assert overlay.selection.rect == before
        assert overlay.ink.in_progress is None

    def test_a_press_on_a_swatch_reaches_the_swatch_not_the_frame(self):
        # The popover opens over the selection with the pen armed, so a press
        # the frame saw first would close it and start a stroke.
        overlay = self._overlay()
        before = self._selected(overlay)
        overlay.bar.select_tool("pen")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        _name, violet = tokens.INK_SWATCHES[4]
        swatch = overlay.tools.style_popover._swatch_buttons[violet]
        centre = swatch.rect().center()

        QTest.mousePress(swatch, Qt.MouseButton.LeftButton, pos=centre)
        QTest.mouseRelease(swatch, Qt.MouseButton.LeftButton, pos=centre)

        assert overlay.tools.style_popover.isVisible()
        assert overlay.tools.styles.of("pen").colour == violet
        assert overlay.ink.in_progress is None
        assert overlay.selection.rect == before
        assert overlay.ink.marks == ()

    @staticmethod
    def _drag(overlay, start, end):
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
        _send_move(overlay, end, Qt.MouseButton.LeftButton)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)

    def test_a_drag_in_the_selection_with_a_menu_open_closes_it_and_draws(self):
        # The press used to be spent on closing the menu, so the first mark
        # after picking a colour was never drawn.
        overlay = self._overlay()
        before = self._selected(overlay)
        menu = self._open_family_menu(overlay, "shapes")

        self._drag(overlay, QPoint(300, 200), QPoint(360, 260))

        assert not menu.isVisible()
        assert overlay.selection.rect == before
        assert [type(mark) for mark in overlay.ink.marks] == [Rectangle]

    def test_a_drag_in_the_selection_with_the_style_popover_open_draws(self):
        overlay = self._overlay()
        self._selected(overlay)
        overlay.bar.select_tool("pen")
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        assert overlay.tools.style_popover.isVisible()

        self._drag(overlay, QPoint(300, 200), QPoint(360, 260))

        assert not overlay.tools.style_popover.isVisible()
        assert [type(mark) for mark in overlay.ink.marks] == [Pen]

    def test_a_press_outside_the_selection_with_a_menu_open_only_closes_it(self):
        overlay = self._overlay()
        before = self._selected(overlay)
        menu = self._open_family_menu(overlay, "shapes")

        self._drag(overlay, QPoint(2, 2), QPoint(60, 60))

        assert not menu.isVisible()
        assert overlay.selection.rect == before
        assert overlay.ink.marks == ()

    def test_the_frame_around_the_chrome_still_starts_a_new_selection(self):
        # The fix must not spread: everything that is not chrome still
        # behaves the way the class above documents.
        overlay = self._overlay()
        self._selected(overlay)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(650, 500))
        QTest.mouseMove(overlay, QPoint(720, 560))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(720, 560))

        assert overlay.selection.rect == QRect(650, 500, 70, 60)


class TestWatermarkMenuStaysClickable:
    """#74's rule holds for the watermark menu: the tool hint strip gives way
    to it. On the strip's side of the bar the strip would otherwise sit over
    a corner or the slider and take the click meant for it. Driven through
    the window, hover first, the way `TestFamilyMenuRowsStayClickable` drives
    the family menus.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    # The same pointer, the same way: a hover-only move through the window's
    # own handle, then a click at the same point.
    _move_to = staticmethod(TestFamilyMenuRowsStayClickable._move_to)
    _click = TestFamilyMenuRowsStayClickable._click

    def _overlay(self, placement):
        setup_desktop.save_watermark_text("acme")
        # The whole offscreen screen, so every point is on a real widget at
        # any scale factor.
        screen = QGuiApplication.primaryScreen().geometry()
        width, height = screen.width(), screen.height()
        overlay = OverlayWindow(make_frame(image_size=(width, height), logical_size=(width, height)))
        overlay.setGeometry(0, 0, width, height)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        margin = height // 10
        if placement == "below":
            overlay.set_selection(QRect(margin, margin, width - 2 * margin, height // 3))
        else:
            # A short strip at the bottom: a tall selection there now gets
            # the bar inside its foot rather than above it.
            overlay.set_selection(QRect(margin, height - 104, width - 2 * margin, 100))
        QApplication.processEvents()
        bar, selection = overlay.bar.geometry(), overlay.selection.rect
        if placement == "below":
            assert bar.top() > selection.bottom()
        else:
            assert bar.bottom() < selection.top()
        return overlay

    def _open(self, overlay):
        bar = overlay.bar
        # Hovering a slot is what brings the strip up in the first place.
        self._move_to(overlay, bar._tool_buttons["pen"])
        self._move_to(overlay, bar._watermark)
        self._click(overlay, bar._watermark.notch)
        menu = overlay.watermark.menu
        assert not menu.isHidden()
        return menu

    @pytest.mark.parametrize("placement", ["below", "above"])
    def test_every_control_is_what_the_pointer_finds_after_hovering_the_slot(self, placement):
        overlay = self._overlay(placement)
        menu = self._open(overlay)

        assert overlay.tool_hint.strip.isHidden()
        for control in (*menu._corner_buttons.values(), menu._slider):
            hit = overlay.childAt(control.mapTo(overlay, control.rect().center()))
            assert hit is control or control.isAncestorOf(hit), (
                f"{control!r} is under {type(hit).__name__}"
            )

    @pytest.mark.parametrize("placement", ["below", "above"])
    def test_each_corner_can_be_picked_through_the_window(self, placement):
        overlay = self._overlay(placement)
        menu = self._open(overlay)

        for corner in ("tl", "tr", "bl", "br"):
            self._click(overlay, menu._corner_buttons[corner])

            assert watermarking.watermark_session.corner == corner
            assert not menu.isHidden()
            assert overlay.tool_hint.strip.isHidden()

    def test_hovering_the_slots_with_it_open_keeps_the_hint_away(self):
        overlay = self._overlay("above")
        bar = overlay.bar
        self._open(overlay)

        for slot in (*bar._tool_buttons.values(), bar._style_dot, bar._watermark):
            self._move_to(overlay, slot)
            assert overlay.tool_hint.strip.isHidden()

    def test_closing_it_brings_the_hint_back(self):
        overlay = self._overlay("above")
        self._open(overlay)

        self._click(overlay, overlay.bar._watermark.notch)

        assert overlay.watermark.menu.isHidden()
        assert overlay.tool_hint.strip.isVisible()

    @pytest.mark.parametrize("where", ["top-left", "bottom-right"])
    def test_it_and_the_style_popover_close_each_other_and_fit_the_monitor(self, where):
        # Against the roomier style popover (#75): a small selection in a
        # corner pushes the bar against two monitor edges, where each has the
        # least room to open into.
        setup_desktop.save_watermark_text("acme")
        screen = QGuiApplication.primaryScreen().geometry()
        width, height = screen.width(), screen.height()
        overlay = OverlayWindow(make_frame(image_size=(width, height), logical_size=(width, height)))
        overlay.setGeometry(0, 0, width, height)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        if where == "top-left":
            overlay.set_selection(QRect(4, 4, 120, 60))
        else:
            overlay.set_selection(QRect(width - 124, height - 64, 120, 60))
        QApplication.processEvents()
        bar = overlay.bar
        menu, popover = overlay.watermark.menu, overlay.tools.style_popover
        bounds = overlay.placement.bar_bounds()
        assert bar.active_tool == "pen"

        self._click(overlay, bar._style_dot)
        assert not popover.isHidden()
        assert bounds.contains(QRectF(popover.geometry())), (popover.geometry(), bounds)

        self._click(overlay, bar._watermark.notch)
        assert popover.isHidden()
        assert not menu.isHidden()
        assert bounds.contains(QRectF(menu.geometry())), (menu.geometry(), bounds)

        self._click(overlay, bar._style_dot)
        assert menu.isHidden()
        assert not popover.isHidden()
        assert bounds.contains(QRectF(popover.geometry())), (popover.geometry(), bounds)
