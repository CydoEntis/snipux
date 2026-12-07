"""The chooser's row, hint and tab: what they show, their size and their place."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QHelpEvent
from PySide6.QtWidgets import QApplication, QGraphicsOpacityEffect, QToolTip, QWidget

from snipux.chooser import Chooser
from snipux.chooser.destinations import AFTER_ROWS, RECORD_AFTER_ROWS
from snipux.chooser.painting import chooser_font
from snipux.design import tokens
from tests.chooser_support import (
    FONT,
    METRIC,
    centre,
    click,
    every_mode_available,
    expected_row_width,
    hover,
    near,
)
# Fixtures: pytest finds them by name in the module that uses them.
from tests.chooser_support import _no_windows_left_behind, qapp  # noqa: F401


class TestEachControlShowsItsState:
    """Mode is the row's one label. Everything else is an icon that shows its
    state, with the explanation in its tooltip and the hint pill."""

    def test_the_mode_chip_names_and_draws_the_mode(self):
        chooser = Chooser(parent=None)
        every_mode_available(chooser)

        for label, glyph, _note in tokens.CAPTURE_MODES:
            chooser.set_mode(label, announce=False)
            chip = chooser.row.mode_chip
            assert (chip.label, chip.glyph) == (label, glyph)

    def test_the_destination_is_an_icon_its_tooltip_names_on_both_sides(self):
        for kind, rows in (("stills", AFTER_ROWS), ("record", RECORD_AFTER_ROWS)):
            chooser = Chooser(parent=None)
            chooser.set_kind(kind)
            for value, glyph, label, note in rows:
                chooser.set_after(value)
                destination = chooser.row.destination
                assert destination.glyph == glyph, f"{value} on the {kind} side"
                assert label in destination.toolTip()
                assert note in destination.toolTip()
                assert destination.width() == METRIC.BTN

    @pytest.mark.parametrize(
        "kind, expected",
        [
            ("stills", ["save", "review", "instant", "edit"]),
            ("record", ["save", "open", "gif", "instant"]),
        ],
    )
    def test_a_click_cycles_todays_destinations(self, kind, expected):
        # docs/design/bars/divergences.md 4: the destinations do not change.
        chooser = Chooser(parent=None)
        chooser.set_kind(kind)
        seen = []

        for _ in expected:
            click(chooser.row.destination)
            seen.append(chooser.after)

        assert seen == expected

    def test_a_click_is_remembered_like_a_pick(self):
        chooser = Chooser(parent=None)
        emitted = []
        chooser.afterChanged.connect(emitted.append)

        click(chooser.row.destination)

        assert emitted == ["save"]

    def test_delay_shows_its_value_only_once_one_is_set(self):
        chooser = Chooser(parent=None)
        flag = chooser.row.delay_flag
        assert (flag.value, flag.is_armed()) == ("", False)

        chooser.set_delay("5s")
        assert (flag.value, flag.is_armed()) == ("5s", True)

        chooser.set_delay(tokens.DELAY_DEFAULT)
        assert (flag.value, flag.is_armed()) == ("", False)

    def test_a_set_delay_widens_its_flag_by_its_measured_value(self):
        chooser = Chooser(parent=None)
        flag = chooser.row.delay_flag
        bare = flag.width()

        chooser.set_delay("10s")

        measured = QFontMetricsF(chooser_font(FONT.DELAY, mono=True)).horizontalAdvance("10s")
        assert 0 <= flag.width() - bare - METRIC.FLAG_GAP - measured < 1

    def test_the_delay_tooltip_says_what_is_set(self):
        chooser = Chooser(parent=None)
        assert chooser.row.delay_flag.toolTip() == tokens.DELAY_TOOLTIP_OFF

        chooser.set_delay("3s")

        assert chooser.row.delay_flag.toolTip() == tokens.DELAY_TOOLTIP_ON.format(delay="3s")


class TestTheRowsSize:
    """ROW_H tall, and as wide as its tokens plus its measured text. The
    handoff's 382 is measured in IBM Plex Sans, which is not bundled, so it
    is never asserted here (docs/design/bars/divergences.md)."""

    def test_it_is_row_h_tall(self):
        chooser = Chooser(parent=None)

        assert chooser.row.grab().deviceIndependentSize().height() == METRIC.ROW_H

    @pytest.mark.parametrize(
        "mode", [m[0] for m in tokens.CAPTURE_MODES] + [tokens.LAST_REGION_MODE]
    )
    def test_its_width_is_its_tokens_plus_the_measured_mode_label(self, mode):
        chooser = Chooser(parent=None)
        every_mode_available(chooser)

        chooser.set_mode(mode, announce=False)

        width = chooser.row.grab().deviceIndependentSize().width()
        # Text widths are rounded up, so a label is never clipped.
        assert 0 <= width - expected_row_width(mode) < 2

    def test_a_set_delay_widens_it_by_its_measured_value(self):
        chooser = Chooser(parent=None)

        chooser.set_delay("10s")

        width = chooser.row.grab().deviceIndependentSize().width()
        assert 0 <= width - expected_row_width("Region", delay="10s") < 2

    def test_the_record_side_swaps_one_flag_for_the_other(self):
        """Hide sensitive goes (a recording has no frozen frame to read) and
        Record the pointer takes its place, so the row is the same width on
        both sides rather than shrinking as it used to."""
        chooser = Chooser(parent=None)

        chooser.set_kind("record")

        width = chooser.row.grab().deviceIndependentSize().width()
        assert 0 <= width - expected_row_width("Region") < 2
        # isVisibleTo, not isVisible: an unshown row's children all report
        # False, which would make both halves of this pass for the wrong
        # reason.
        assert not chooser.row.hide_flag.isVisibleTo(chooser.row)
        assert chooser.row.cursor_flag.isVisibleTo(chooser.row)


class TestEachControlRendersItsState:
    def test_the_picked_kind_is_lit(self):
        chooser = Chooser(parent=None)
        idle = chooser.row.record.grab().toImage()

        chooser.set_kind("record")

        assert chooser.row.record.grab().toImage() != idle

    def test_record_is_a_camcorder_glyph_in_its_lit_colour(self):
        # A camcorder, not the handoff's filled circle (bars/divergences.md
        # 25): the glyph is stroked in the lit colour over the lit fill, so
        # the centre of the button is inside its hollow body.
        chooser = Chooser(parent=None)
        chooser.set_kind("record")

        image = chooser.row.record.grab().toImage()

        ratio = image.devicePixelRatio()
        centre = round(METRIC.BTN / 2 * ratio)
        assert near(image, tokens.BarColor.REC_ON_FG)
        # Hollow where the handoff's dot was solid: the middle of the body
        # is nowhere near the glyph's own colour.
        assert not near(image.copy(centre - 1, centre - 1, 3, 3), tokens.BarColor.REC_ON_FG)

    def test_an_armed_flag_is_the_soft_accent_on_an_accent_wash(self):
        chooser = Chooser(parent=None)
        flag = chooser.row.hide_flag
        idle = flag.grab().toImage()
        assert near(idle, tokens.BarColor.FLAG_OFF_FG)
        assert not near(idle, tokens.BarColor.ACCENT_SOFT)

        chooser.set_hide_sensitive(True)

        armed = flag.grab().toImage()
        assert near(armed, tokens.BarColor.ACCENT_SOFT)
        # The wash, away from the glyph at the flag's left edge.
        ratio = armed.devicePixelRatio()
        at = (round(3 * ratio), round(METRIC.BTN / 2 * ratio))
        assert armed.pixelColor(*at) != idle.pixelColor(*at)

    def test_an_unavailable_flag_is_greyed(self):
        chooser = Chooser(parent=None)
        usable = chooser.row.hide_flag.grab().toImage()

        chooser.set_hide_sensitive_available(False, "nope")

        greyed = chooser.row.hide_flag.grab().toImage()
        assert greyed != usable
        assert near(greyed, tokens.BarColor.TOOL_DISABLED_FG)

    def test_the_mode_glyph_is_the_soft_accent(self):
        chooser = Chooser(parent=None)

        assert near(chooser.row.mode_chip.grab().toImage(), tokens.BarColor.ACCENT_SOFT)

    def test_the_open_chip_shows_it(self):
        chooser = Chooser(parent=None)
        closed = chooser.row.mode_chip.grab().toImage()

        chooser.row.mode_chip.set_open(True)

        assert chooser.row.mode_chip.grab().toImage() != closed

    def test_each_destination_draws_its_own_glyph(self):
        chooser = Chooser(parent=None)
        chooser.set_after("instant")
        instant = chooser.row.destination.grab().toImage()

        chooser.set_after("review")

        assert chooser.row.destination.grab().toImage() != instant


class TestTheRowIsAFillNotAnOpacity:
    """Alpha is not opacity: the row is a translucent fill with fully opaque
    controls. `windowOpacity` would wash the icons out with the ground; the
    tab's 70% is the one real opacity.

    Built here with no overlay behind it, there is no frame to blur, so the
    fill is the fallback's (#70). Its 94% over a blur is in test_glass.py."""

    def test_nothing_makes_the_row_translucent_as_a_whole(self):
        chooser = Chooser(parent=None)

        assert chooser.row.windowOpacity() == 1.0
        assert not isinstance(chooser.row.graphicsEffect(), QGraphicsOpacityEffect)
        assert isinstance(chooser.tab.graphicsEffect(), QGraphicsOpacityEffect)

    def test_its_ground_is_the_fallbacks_and_its_controls_opaque(self):
        chooser = Chooser(parent=None)
        chooser.set_kind("record")
        # The shadow would darken the ground under it; the fill is the point.
        chooser.row.graphicsEffect().setEnabled(False)

        image = chooser.row.grab().toImage()

        ratio = image.devicePixelRatio()

        def at(point):
            return image.pixelColor(round(point.x() * ratio), round(point.y() * ratio))

        # In the gap between the kind well and the mode chip.
        gap = QPointF(
            METRIC.BORDER + METRIC.PAD
            + 2 * METRIC.WELL_PAD + 2 * METRIC.BTN + METRIC.WELL_GAP + METRIC.GAP / 2,
            METRIC.ROW_H / 2,
        )
        assert at(gap).alphaF() == pytest.approx(tokens.BarColor.FALLBACK_BG_ALPHA, abs=0.01)
        # The camcorder is hollow (bars/divergences.md 25), so the control's
        # opacity is its glyph's, not one pixel in the middle of it: the
        # stroke is fully opaque where it covers a pixel outright, over a
        # ground that never is.
        button = chooser.row.record
        corner = button.mapTo(chooser.row, QPoint(0, 0))
        alphas = [
            at(QPointF(corner.x() + x, corner.y() + y)).alphaF()
            for y in range(METRIC.BTN)
            for x in range(METRIC.BTN)
        ]
        assert max(alphas) == pytest.approx(1.0)
        assert near(button.grab().toImage(), tokens.BarColor.REC_ON_FG)


class TestHoveringAControlBorrowsTheHint:
    """Qt's tooltips are a coin toss on an always-on-top frameless window,
    so the row's one line of prose explains whatever is under the pointer."""

    def test_no_control_opens_a_tooltip_as_well(self):
        chooser = Chooser(parent=None)
        row = chooser.row
        QToolTip.hideText()

        for control in (
            row.stills, row.record, row.mode_chip, row.destination,
            row.hide_flag, row.cursor_flag, row.delay_flag,
        ):
            assert control.toolTip(), "kept for the pill and a screen reader"
            at = QPoint(2, 2)
            QApplication.sendEvent(
                control, QHelpEvent(QEvent.Type.ToolTip, at, control.mapToGlobal(at))
            )
            assert not QToolTip.isVisible()

    def test_the_destination_names_itself_there(self):
        chooser = Chooser(parent=None)

        hover(chooser.row.destination)

        assert chooser.hint.text == chooser.row.destination.toolTip()

    def test_a_click_while_hovering_updates_what_it_says(self):
        chooser = Chooser(parent=None)
        hover(chooser.row.delay_flag)
        assert chooser.hint.text == tokens.DELAY_TOOLTIP_OFF

        click(chooser.row.delay_flag)

        assert chooser.hint.text == tokens.DELAY_TOOLTIP_ON.format(delay=tokens.DELAYS[1])

    @pytest.mark.parametrize("kind", ["stills", "record"])
    def test_each_kind_names_itself(self, kind):
        chooser = Chooser(parent=None)

        hover(getattr(chooser.row, kind))

        assert chooser.hint.text == tokens.KIND_TOOLTIP[kind]

    def test_leaving_gives_the_hint_back_to_the_mode(self):
        chooser = Chooser(parent=None)
        hover(chooser.row.destination)

        hover(chooser.row.destination, hovered=False)

        assert chooser.hint.text == tokens.MODE_NEXT_STEP["Region"]


class TestTheCollapsedTab:
    """What the row folds to once a selection exists: 22px on the same edge,
    at 70% until the pointer is on it."""

    def test_it_is_tab_h_tall(self):
        chooser = Chooser(parent=None)

        assert chooser.tab.grab().deviceIndependentSize().height() == METRIC.TAB_H

    def test_it_carries_the_mode_and_then_the_destination(self):
        chooser = Chooser(parent=None)
        chooser.set_mode("Window", announce=False)
        chooser.set_after("review")

        assert (chooser.tab.mode, chooser.tab.tail) == ("Window", "then Review")

    def test_it_carries_the_eye_strike_while_hide_sensitive_is_on(self):
        chooser = Chooser(parent=None)
        bare_width = chooser.tab.width()
        bare = chooser.tab.grab().toImage()

        chooser.set_hide_sensitive(True)

        assert chooser.tab.carries_hide_sensitive
        assert chooser.tab.width() == bare_width + 2 * METRIC.TAB_GAP + 1 + METRIC.TAB_ICON
        assert chooser.tab.grab().toImage() != bare

    def test_not_while_hide_sensitive_cannot_work(self):
        chooser = Chooser(parent=None)
        chooser.set_hide_sensitive(True)

        chooser.set_hide_sensitive_available(False, "nope")

        assert not chooser.tab.carries_hide_sensitive

    def test_not_on_the_record_side(self):
        chooser = Chooser(parent=None)
        chooser.set_hide_sensitive(True)

        chooser.set_kind("record")

        assert not chooser.tab.carries_hide_sensitive

    def test_it_is_70_percent_until_the_pointer_is_on_it(self):
        chooser = Chooser(parent=None)
        assert chooser.tab.opacity() == pytest.approx(METRIC.TAB_OPACITY)

        hover(chooser.tab)
        assert chooser.tab.opacity() == pytest.approx(1.0)

        hover(chooser.tab, hovered=False)
        assert chooser.tab.opacity() == pytest.approx(METRIC.TAB_OPACITY)

    def test_clicking_it_reopens_the_row_as_it_was(self):
        chooser = Chooser(parent=None)
        chooser.set_mode("Window", announce=False)
        chooser.set_delay("5s")
        chooser.collapse()

        click(chooser.tab)

        assert chooser.phase == "choosing"
        assert (chooser.mode, chooser.delay) == ("Window", "5s")

    def test_space_reopens_it_and_is_not_the_rows_otherwise(self):
        chooser = Chooser(parent=None)
        assert chooser.handle_key(Qt.Key.Key_Space, " ") is False

        chooser.collapse()

        assert chooser.handle_key(Qt.Key.Key_Space, " ") is True
        assert chooser.phase == "choosing"


class TestPlacement:
    """Centred on the monitor it is handed and flush to its top, in the host
    window's own coordinates. Which monitor is the overlay's call.

    Hosted, as the overlay hosts it: without a parent the row is a window of
    its own, and a platform may put a frame round a window's position.
    """

    @pytest.fixture(autouse=True)
    def _host(self):
        self.host = QWidget()
        self.host.resize(4480, 1440)
        yield
        self.host.deleteLater()

    def test_the_row_hangs_centred_from_the_top_with_the_pill_under_it(self):
        chooser = Chooser(self.host)

        chooser.set_screen(QRectF(0, 0, 1920, 1080), QPoint(0, 0))

        row = chooser.row.geometry()
        assert row.top() == 0
        assert abs(row.x() + row.width() / 2 - 960) <= 1
        assert chooser.hint.y() == METRIC.ROW_H + METRIC.HINT_GAP
        assert abs(chooser.hint.x() + chooser.hint.width() / 2 - 960) <= 1

    def test_on_a_monitor_with_a_negative_origin(self):
        # A monitor left of and above the primary: the host window's origin
        # is that monitor's top-left, so everything is placed relative to it.
        chooser = Chooser(self.host)
        origin = QPoint(-1920, -300)

        chooser.set_screen(QRectF(-1920, -300, 1920, 1080), origin)
        row = chooser.row.geometry()
        assert (row.top(), abs(row.x() + row.width() / 2 - 960) <= 1) == (0, True)

        chooser.set_screen(QRectF(0, 0, 2560, 1440), origin)
        row = chooser.row.geometry()
        assert row.top() == 300
        assert abs(row.x() + row.width() / 2 - (1920 + 1280)) <= 1

    def test_the_tab_hangs_from_the_same_edge(self):
        chooser = Chooser(self.host)
        chooser.set_screen(QRectF(-1920, -300, 1920, 1080), QPoint(-1920, -300))

        chooser.collapse()

        tab = chooser.tab.geometry()
        assert tab.top() == 0
        assert abs(tab.x() + tab.width() / 2 - 960) <= 1
        assert chooser.tab.isVisibleTo(self.host)
        assert not chooser.row.isVisibleTo(self.host)
        assert not chooser.hint.isVisibleTo(self.host)

    def test_the_row_stays_centred_as_it_changes_width(self):
        chooser = Chooser(self.host)
        chooser.set_screen(QRectF(0, 0, 1920, 1080), QPoint(0, 0))

        chooser.set_delay("10s")

        row = chooser.row.geometry()
        assert abs(row.x() + row.width() / 2 - 960) <= 1
