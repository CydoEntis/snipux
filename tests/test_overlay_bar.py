"""The floating bar on the overlay."""

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QEnterEvent, QHelpEvent, QIcon, QImage, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QToolTip, QWidget

from pathlib import Path
import snipux.output as output_module
from snipux.annotaterail import AnnotateRail
from snipux.rail.style import Metric
from snipux.design import color as design_color
from snipux.design import tokens
from snipux.shapes import Rectangle
from snipux.overlay import OverlayWindow
from snipux.toolbar import FloatingBar, _Divider, _Notch, _PillButton

from overlay_support import _close_stray_toplevel_windows, make_frame, pixel, qapp


class TestFloatingBarComposition:
    """The stills bar is one row: the split action, a divider, eight tool
    slots, a divider, the style dot, a divider, then undo and clear --
    docs/design/bars/README.md section 2. Built from real
    widgets rather than painted, so tooltips and hover come for free
    (TestFloatingBarTooltips below covers the tooltip half).
    """

    @staticmethod
    def _laid_out(bar: FloatingBar) -> FloatingBar:
        bar.resize(bar.sizeHint())
        bar.grab()
        return bar

    def test_contains_one_button_per_control_in_the_spec_table(self):
        bar = FloatingBar()

        buttons = bar.findChildren(QPushButton)

        # 9 slots + the watermark + undo + clear == 12 on the
        # overlay's bar. The destinations are one split action and the
        # style dot is a widget of its own, neither a QPushButton; the mode
        # chip and redo are built but not placed, since the handoff's
        # post-selection bar carries neither.
        visible = [button for button in buttons if not button.isHidden()]
        assert len(visible) == 12
        assert bar._action is not None
        assert bar._chip.isHidden()
        assert bar._redo_button.isHidden()

    def test_the_review_windows_bar_has_crop_where_the_destination_is(self):
        # Its footer already owns the exports, so a split button on the bar
        # would be two answers to one question.
        bar = FloatingBar(trailing="crop")

        assert bar._action is None
        assert bar._crop_button is not None

    def test_slots_run_in_the_handoffs_order(self):
        # A gradient of consequence, never reordered: muscle memory is the
        # feature.
        bar = FloatingBar()

        assert list(bar._tool_buttons) == [
            "pen", "highlighter", "shapes", "step", "stamp", "text", "redact", "eraser",
            "eyedropper",
        ]

    def test_the_row_reads_action_tools_style_then_history(self):
        bar = self._laid_out(FloatingBar())
        dividers = sorted(bar.findChildren(_Divider), key=lambda d: d.geometry().x())
        row = [
            bar._action,
            dividers[0],
            *bar._tool_buttons.values(),
            dividers[1],
            bar._style_dot,
            bar._watermark,
            dividers[2],
            bar._undo_button,
            bar._clear_button,
        ]

        lefts = [widget.geometry().x() for widget in row]

        assert len(dividers) == 3
        assert lefts == sorted(set(lefts))

    def test_the_review_windows_bar_adds_only_its_chip_and_redo(self):
        bar = FloatingBar(trailing="crop")

        assert len(bar.findChildren(_Divider)) == 4
        assert not bar._redo_button.isHidden()

    def test_the_bar_is_one_row_of_its_token_height(self):
        bar = self._laid_out(FloatingBar())

        # Device-independent: at 1.5 scaling a correct row grabs as 63
        # device pixels.
        assert bar.grab().deviceIndependentSize().height() == tokens.BarMetric.ROW_H

    def test_the_split_action_is_the_only_accent_filled_control(self):
        bar = self._laid_out(FloatingBar())
        image = bar.grab().toImage()
        ratio = image.devicePixelRatio()
        accent = QColor(tokens.BarColor.ACCENT)
        action = QRectF(bar._action.geometry()).adjusted(-1, -1, 1, 1)

        stray = [
            (x, y)
            for y in range(image.height())
            for x in range(image.width())
            if image.pixel(x, y) == accent.rgb()
            and not action.contains(QPointF(x / ratio, y / ratio))
        ]

        face = pixel(image, bar._action.geometry().left() + 4, bar._action.geometry().center().y())
        assert face == accent
        assert stray == []

    def test_picking_a_tool_never_moves_anything_to_its_left(self):
        bar = self._laid_out(FloatingBar())
        before = bar._action.geometry()

        for tool in ("arrow", "blackout", "eraser"):
            bar.select_tool(tool)
            self._laid_out(bar)

            assert bar._action.geometry() == before, tool

    def test_a_notch_is_on_the_menu_slots_and_the_watermark_and_nowhere_else(self):
        # A notch means this slot has more: a family's other siblings, the
        # stamps to choose from, or where the watermark goes and how strongly.
        bar = FloatingBar()

        notched = [slot for slot, button in bar._tool_buttons.items() if button.notch is not None]

        assert notched == ["shapes", "stamp", "redact"]
        assert bar._watermark.notch is not None
        assert len(bar.findChildren(_Notch)) == 4

    def test_undo_redo_clear_and_the_action_are_all_present(self):
        bar = FloatingBar()

        assert bar._undo_button is not None
        assert bar._redo_button is not None
        assert bar._clear_button is not None
        # The overlay's destinations live on one split button now; the
        # review window's bar keeps the pair, since its footer owns the
        # exports and a second control would be two answers to one
        # question.
        assert bar._action is not None
        assert bar._crop_button is None

        review_bar = FloatingBar(trailing="crop")
        assert review_bar._action is None
        assert review_bar._crop_button is not None

    def test_bar_is_not_painted_inside_overlaywindows_paintevent(self):
        # The acceptance criterion's other half: OverlayWindow's own paint
        # pass draws the frame/scrim/ink/stroke/handles only -- see its
        # paintEvent -- and never touches `bar` at all; the bar paints
        # itself, as a sibling layer Qt composites on top afterwards.
        frame = make_frame()
        overlay = OverlayWindow(frame)

        assert isinstance(overlay.bar, AnnotateRail)
        assert overlay.bar.parent() is overlay


class TestPillButtonLabelWidth:
    """SNX-59: the capture chip read 'R' and Save showed no word at all
    because `_PillButton` sized itself off `QPushButton.sizeHint()`'s
    placeholder-text fallback (the icon/label pair lives in a child
    `QHBoxLayout` instead of the button's own text/icon, which is what
    that fallback measures) rather than off the label it actually renders.
    `grab()` is used throughout to force a real layout pass offscreen, per
    CLAUDE.md -- `sizeHint()`/`geometry()` alone can still hold stale
    pre-layout values.
    """

    def _granted_vs_hint(self, label: QLabel) -> tuple[int, int]:
        """A rendered label's granted width against its own sizeHint --
        the acceptance criterion's own measurement, factored out since
        every test below repeats it for a different pill/label pair."""
        return label.geometry().width(), label.sizeHint().width()

    def test_capture_chip_label_is_never_clipped_for_any_capture_mode(self):
        # Every tokens.CAPTURE_MODES entry, not just the "Region" default --
        # including "Full screen", the longest name and the one the ticket
        # names explicitly.
        for label, _icon, _note in tokens.CAPTURE_MODES:
            bar = FloatingBar()
            bar._chip.set_text(label)
            bar.resize(bar.sizeHint())
            bar.grab()

            granted, hint = self._granted_vs_hint(bar._chip._text_label)

            assert granted >= hint, (
                f"{label!r} asked for {hint}px but was only granted {granted}px"
            )
            assert bar._chip._text_label.text() == label

    def test_a_clipped_label_would_fail_this_measurement(self):
        # Proves the measurement above actually bites: pinning the label to
        # a width narrower than its own sizeHint reproduces exactly the
        # clipping the ticket reports, so this test would catch a
        # regression back to a fixed-width pill.
        bar = FloatingBar()
        bar.resize(bar.sizeHint())
        bar.grab()
        label = bar._chip._text_label

        label.setFixedWidth(label.sizeHint().width() - 5)
        bar.grab()

        granted, hint = self._granted_vs_hint(label)
        assert granted < hint

    def test_pill_width_grows_with_its_own_text_rather_than_a_fixed_number(self):
        # Same construction args, only the text differs -- if the pill were
        # still sizing itself off a fixed number (or a placeholder string),
        # the two would come out equal.
        def make(text: str) -> _PillButton:
            return _PillButton(
                "chevron",
                text,
                icon_size=14,
                text_color=design_color("ACCENT_FG"),
                bg_color=design_color("ACCENT"),
                icon_after=True,
                pad_left=tokens.Metric.CHIP_PAD_L,
                pad_right=tokens.Metric.CHIP_PAD_R,
                tooltip="",
            )

        short = make("Hi")
        long = make("A very much longer capture mode name")

        assert long.sizeHint().width() > short.sizeHint().width()
        # And it should match what the actual font metrics say the label
        # needs, not some other independent guess -- the pill's sizeHint is
        # its child layout's, and the layout's own sizeHint is built from
        # each child's real sizeHint (icon label + text label + margins).
        assert short.sizeHint() == short.layout().sizeHint()
        assert long.sizeHint() == long.layout().sizeHint()

    def test_bar_still_lays_out_correctly_with_a_longer_mode_name(self):
        # "Full screen" is the longest of tokens.CAPTURE_MODES -- widening
        # the chip must push every widget after it right, with no overlap,
        # rather than clipping the label to keep the bar's old width.
        # The review window's bar: the overlay's carries no mode chip,
        # since the handoff's post-selection bars have no mode control and
        # Space reopens the chooser instead.
        bar = FloatingBar(trailing="crop")
        bar.resize(bar.sizeHint())
        bar.grab()
        narrow_chip_right = bar._chip.geometry().right()
        narrow_bar_width = bar.width()

        bar._chip.set_text("Full screen")
        bar.resize(bar.sizeHint())
        bar.grab()

        assert bar._chip.geometry().right() > narrow_chip_right
        assert bar.width() > narrow_bar_width
        # The first tool button (right after the chip's divider) must not
        # overlap the now-wider chip.
        first_tool = bar._tool_buttons[tokens.TOOLS[0]]
        assert first_tool.geometry().left() >= bar._chip.geometry().right()


class TestCaptureChipResizesOnModeChange:
    """SNX-68: SNX-59 fixed `_PillButton.sizeHint` to measure the label it
    actually renders, but `FloatingBar.set_capture_mode` -- the only way
    the chip's text ever changes after construction -- never re-read that
    sizeHint, so the bar stayed sized for "Region" (the default, and the
    only label ever measured at construction) and clipped every other
    mode once picked from the popover. Unlike `TestPillButtonLabelWidth`
    above, none of these tests call `bar.resize(bar.sizeHint())`
    themselves -- that manual step is exactly what production code was
    missing, so a test that also did it wouldn't catch the regression.
    """

    def _granted_vs_hint(self, label: QLabel) -> tuple[int, int]:
        return label.geometry().width(), label.sizeHint().width()

    def test_set_capture_mode_never_clips_any_mode(self):
        # AC: "a test switches the chip through every mode and fails if
        # any label's granted width is below its sizeHint."
        bar = FloatingBar()
        bar.resize(bar.sizeHint())
        bar.grab()

        for label, _icon, _note in tokens.CAPTURE_MODES:
            bar.set_capture_mode(label)
            bar.grab()

            granted, hint = self._granted_vs_hint(bar._chip._text_label)
            assert granted >= hint, (
                f"{label!r} asked for {hint}px but was only granted {granted}px"
            )
            assert bar._chip._text_label.text() == label

    def test_set_capture_mode_grows_the_bar_for_a_longer_label(self):
        bar = FloatingBar(trailing="crop")
        bar.resize(bar.sizeHint())
        bar.grab()
        narrow_width = bar.width()

        bar.set_capture_mode("Full screen")
        bar.grab()

        assert bar.width() > narrow_width

    def test_set_capture_mode_with_no_prior_reposition_still_resizes(self):
        # A bare `FloatingBar()` -- never handed a selection through
        # `reposition` -- has nothing to recentre against, but must still
        # grow to fit; this is the fallback branch of the fix.
        bar = FloatingBar()

        bar.set_capture_mode("Full screen")
        bar.grab()

        granted, hint = self._granted_vs_hint(bar._chip._text_label)
        assert granted >= hint

    def test_set_capture_mode_recentres_the_bar_under_the_selection(self):
        # AC: "the bar re-centres itself under the selection after the
        # chip changes width."
        bar = FloatingBar()
        selection = QRect(500, 300, 200, 150)
        bounds = QRectF(0, 0, 1600, 1000)
        bar.reposition(selection, bounds)
        bar.grab()
        narrow_center = bar.geometry().center().x()

        bar.set_capture_mode("Full screen")
        bar.grab()

        wide_center = bar.geometry().center().x()
        expected_center = round(selection.center().x())
        assert abs(narrow_center - expected_center) <= 1
        assert abs(wide_center - expected_center) <= 1


class TestFloatingBarFill:
    """SNX-40: 'the fill is 93% alpha, not 93% widget opacity, or the
    glyphs wash out' -- the ticket's own callout of the easy mistake.
    Verified on the rendered pixel *alpha channel*, which
    WA_TranslucentBackground preserves through `grab()` -- the same
    technique TestOverlayWindow's DIM-scrim test uses, just reading the
    alpha component instead of blending against a known backdrop.
    """

    def test_background_pixel_is_painted_at_the_fallback_alpha(self):
        # Built with no overlay behind it, the bar has no frame to blur, so
        # its fill rises to the fallback's alpha (#70). The token's 94% over
        # a blur of the frame is in test_glass.py.
        bar = FloatingBar()
        bar.resize(bar.sizeHint())

        rendered = bar.grab().toImage()
        # Top padding strip, mid-width: inside the rounded fill but above
        # every button, so this is background only.
        sampled = pixel(rendered, bar.width() // 2, 2)

        expected_alpha = round(tokens.BarColor.FALLBACK_BG_ALPHA * 255)
        assert sampled.alpha() == pytest.approx(expected_alpha, abs=2)
        assert (sampled.red(), sampled.green(), sampled.blue()) == QColor(
            tokens.BarColor.BAR_BG
        ).getRgb()[:3]

    def test_glyph_pixels_stay_fully_opaque_over_the_translucent_fill(self):
        # Painting the whole widget at reduced *opacity* (the mistake the
        # README warns about) would leave every glyph pixel translucent
        # too, at the same ~237/255 alpha as the background. Scans the pen
        # button's whole rect rather than one predicted pixel, since the
        # icon is a stroke outline -- most of the button is transparent
        # background, and only the stroke itself needs to prove opaque.
        # A tool button, not undo/redo: those start disabled, and a
        # disabled glyph is deliberately its own (still opaque, just
        # different-coloured) case -- see TestFloatingBarUndoRedo below.
        bar = FloatingBar()
        bar.resize(bar.sizeHint())

        rendered = bar.grab().toImage()
        rect = bar._tool_buttons["pen"].geometry()
        alphas = [
            pixel(rendered, x, y).alpha()
            for x in range(rect.left(), rect.right())
            for y in range(rect.top(), rect.bottom())
        ]

        # Not exactly 255: at fractional display scaling the glyph is
        # rendered large and resampled, which costs the peak a unit or
        # two. The bug this guards against is a glyph that INHERITED the
        # panel's translucency, and that lands far below this -- the fill
        # it sits on is itself well under 250.
        assert max(alphas) >= 250


class TestFloatingBarPositioning:
    """Centred on the selection and 16px below it, at least 12px inside the
    selection's monitor, and above the selection when below does not fit
    -- docs/design/bars/divergences.md 8, rather than the handoff's clamp.
    """

    MARGIN = tokens.BarMetric.BAR_EDGE_MARGIN
    OFFSET = tokens.BarMetric.BAR_OFFSET_Y

    def test_centres_under_the_selection_with_room_to_spare(self):
        bar = FloatingBar()
        selection = QRect(400, 200, 200, 150)  # bottom edge at y=350
        bounds = QRectF(0, 0, 1600, 1000)

        bar.reposition(selection, bounds)

        assert bar.geometry().center().x() == pytest.approx(
            selection.center().x(), abs=1
        )
        # QRectF, not QRect.bottom(): the latter is inclusive
        # (top + height - 1), the same one-pixel trap `selection.bracket_path`
        # documents elsewhere in overlay.
        expected_top = QRectF(selection).bottom() + self.OFFSET
        assert bar.geometry().top() == expected_top

    def test_no_room_below_flips_the_bar_above_the_selection(self):
        # The natural position would land past the monitor's bottom edge.
        # This used to clamp the bar upward, which put it *on top of the
        # selection* -- covering the pixels the user framed in order to
        # annotate them. Reported as "when u select a small region the
        # controls are in the region so u cant edit anything".
        bounds = QRectF(0, 0, 1600, 400)
        selection = QRect(400, 350, 200, 40)
        bar = FloatingBar()

        bar.reposition(selection, bounds)

        assert QRectF(bar.geometry()).bottom() == QRectF(selection).top() - self.OFFSET
        assert bounds.contains(QRectF(bar.geometry()))

    def test_breaking_the_margin_below_counts_as_no_room(self):
        # 16px below this selection is still on the monitor, but not 12px
        # inside it.
        bounds = QRectF(0, 0, 1600, 1000)
        selection = QRect(400, 900, 200, 40)
        bar = FloatingBar()

        bar.reposition(selection, bounds)

        assert QRectF(bar.geometry()).bottom() == QRectF(selection).top() - self.OFFSET

    def test_the_reported_strip_is_not_covered(self):
        # The exact shape from the report: a wide, 74px-tall strip sitting
        # near the bottom of a 1440-tall monitor.
        bounds = QRectF(0, 0, 2560, 1440)
        selection = QRect(700, 1330, 1123, 74)
        bar = FloatingBar()

        bar.reposition(selection, bounds)

        assert not QRectF(bar.geometry()).intersects(QRectF(selection))
        assert bounds.contains(QRectF(bar.geometry()))

    def test_a_tall_selection_ending_low_gets_it_inside_its_foot(self):
        # Above a tall selection is far from where the user is working;
        # inside its foot covers only a sliver of it.
        bounds = QRectF(0, 0, 2560, 1440)
        selection = QRect(700, 300, 1123, 1104)  # bottom at 1404
        bar = FloatingBar()

        bar.reposition(selection, bounds)

        geometry = QRectF(bar.geometry())
        assert QRectF(selection).contains(geometry)
        assert geometry.bottom() > selection.bottom() - 2 * geometry.height()

    def test_a_selection_filling_the_monitor_still_lands_inside_its_margins(self):
        # Neither side has room, so overlap is unavoidable -- but the bar
        # must still be somewhere the user can see and press it.
        bounds = QRectF(0, 0, 1600, 400)
        selection = QRect(0, 0, 1600, 400)
        bar = FloatingBar()

        bar.reposition(selection, bounds)

        inside = bounds.adjusted(self.MARGIN, self.MARGIN, -self.MARGIN, -self.MARGIN)
        assert inside.contains(QRectF(bar.geometry()))

    def test_room_below_is_still_preferred(self):
        bounds = QRectF(0, 0, 1600, 1000)
        selection = QRect(400, 200, 200, 100)
        bar = FloatingBar()

        bar.reposition(selection, bounds)

        expected = QRectF(selection).bottom() + self.OFFSET
        assert bar.geometry().top() == expected

    def test_it_stays_its_margin_inside_the_monitors_left_edge(self):
        bar = FloatingBar()
        bounds = QRectF(0, 0, 1600, 1000)

        bar.reposition(QRect(0, 200, 50, 50), bounds)

        assert bar.geometry().left() == bounds.left() + self.MARGIN

    def test_it_stays_its_margin_inside_the_monitors_right_edge(self):
        bar = FloatingBar()
        bounds = QRectF(0, 0, 1600, 1000)

        bar.reposition(QRect(1580, 200, 15, 50), bounds)

        assert QRectF(bar.geometry()).right() == bounds.right() - self.MARGIN

    def test_on_a_monitor_with_a_negative_origin(self):
        # Left of and above the primary, so every coordinate on it is
        # negative and none of the arithmetic may lean on a zero edge.
        bounds = QRectF(-1920, -1080, 1920, 1080)
        bar = FloatingBar()

        bar.reposition(QRect(-1200, -900, 400, 300), bounds)
        geometry = QRectF(bar.geometry())
        assert geometry.center().x() == pytest.approx(-1000, abs=1)
        assert geometry.top() == -600 + self.OFFSET

        bar.reposition(QRect(-1915, -900, 40, 40), bounds)
        assert bar.geometry().left() == -1920 + self.MARGIN

        # Bottom at -40: no room below, and a short strip, so above.
        bar.reposition(QRect(-1200, -120, 400, 80), bounds)
        geometry = QRectF(bar.geometry())
        assert geometry.bottom() == -120 - self.OFFSET
        assert bounds.contains(geometry)

    def test_through_the_overlay_on_a_monitor_left_of_the_origin(self):
        _close_stray_toplevel_windows()
        left, right = QRectF(-1920, 0, 1920, 1080), QRectF(0, 0, 1920, 1080)
        frame = make_frame(
            image_size=(3840, 1080), logical_size=(3840, 1080), logical_origin=(-1920, 0)
        )
        overlay = OverlayWindow(frame, monitor_geometries=[left, right])
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        # Window coordinates run from the desktop's own left edge, so x=5
        # is hard against the left monitor's left edge.
        overlay.set_selection(QRect(5, 300, 60, 200))

        bar = QRectF(overlay.bar.geometry())
        assert bar.left() == Metric.EDGE_MARGIN
        assert bar.top() == 500 + Metric.RAIL_GAP
        assert QRectF(0, 0, 1920, 1080).contains(bar)


class TestFloatingBarActiveTool:
    """SNX-40: 'exactly one tool reads as active at a time.'"""

    def test_clicking_a_tool_makes_it_the_only_active_one(self):
        bar = FloatingBar()

        QTest.mouseClick(bar._tool_buttons["pen"], Qt.MouseButton.LeftButton)

        assert bar.active_tool == "pen"
        assert bar._tool_buttons["pen"].is_active
        assert all(
            not button.is_active
            for name, button in bar._tool_buttons.items()
            if name != "pen"
        )

    def test_selecting_a_second_tool_deactivates_the_first(self):
        bar = FloatingBar()
        QTest.mouseClick(bar._tool_buttons["pen"], Qt.MouseButton.LeftButton)

        QTest.mouseClick(bar._tool_buttons["text"], Qt.MouseButton.LeftButton)

        assert bar.active_tool == "text"
        assert not bar._tool_buttons["pen"].is_active
        assert bar._tool_buttons["text"].is_active

    def test_clicking_a_tool_emits_tool_selected(self):
        bar = FloatingBar()
        received = Mock()
        bar.toolSelected.connect(received)

        QTest.mouseClick(bar._tool_buttons["redact"], Qt.MouseButton.LeftButton)

        received.assert_called_once_with("blur")

    def test_a_family_slot_reads_active_for_any_of_its_siblings(self):
        bar = FloatingBar()

        bar.select_tool("arrow")

        assert bar._tool_buttons["shapes"].is_active
        assert bar._tool_buttons["shapes"].notch._lit
        assert not bar._tool_buttons["redact"].notch._lit

    def test_a_family_slot_shows_its_last_used_sibling(self):
        bar = FloatingBar()
        bar.select_tool("ellipse")
        bar.select_tool("pen")

        assert bar._tool_buttons["shapes"]._icon_name == "ellipse"

        QTest.mouseClick(bar._tool_buttons["shapes"], Qt.MouseButton.LeftButton)

        assert bar.active_tool == "ellipse"

    def test_a_second_click_asks_for_the_menu_and_never_cycles(self):
        bar = FloatingBar()
        asked = Mock()
        bar.familyMenuRequested.connect(asked)
        slot = bar._tool_buttons["redact"]

        QTest.mouseClick(slot, Qt.MouseButton.LeftButton)
        asked.assert_not_called()
        QTest.mouseClick(slot, Qt.MouseButton.LeftButton)

        asked.assert_called_once_with("redact")
        assert bar.active_tool == "blur"

    def test_a_second_click_picks_nothing(self):
        # A picked tool closes whatever menu is open, so a second click that
        # also reported a pick would close the menu it had just asked for.
        bar = FloatingBar()
        slot = bar._tool_buttons["shapes"]
        QTest.mouseClick(slot, Qt.MouseButton.LeftButton)
        picked, selected = Mock(), Mock()
        bar.toolPicked.connect(picked)
        bar.toolSelected.connect(selected)

        QTest.mouseClick(slot, Qt.MouseButton.LeftButton)

        picked.assert_not_called()
        selected.assert_not_called()

    def test_a_family_slot_arms_its_sibling_while_another_familys_is_armed(self):
        bar = FloatingBar()
        asked = Mock()
        bar.familyMenuRequested.connect(asked)
        bar.select_tool("pixelate")

        QTest.mouseClick(bar._tool_buttons["shapes"], Qt.MouseButton.LeftButton)

        assert bar.active_tool == "rect"
        asked.assert_not_called()

    def test_a_plain_slot_clicked_again_stays_armed_and_asks_for_nothing(self):
        bar = FloatingBar()
        asked = Mock()
        bar.familyMenuRequested.connect(asked)

        QTest.mouseClick(bar._tool_buttons["pen"], Qt.MouseButton.LeftButton)
        QTest.mouseClick(bar._tool_buttons["pen"], Qt.MouseButton.LeftButton)

        assert bar.active_tool == "pen"
        asked.assert_not_called()

    def test_pixelate_is_drawn_with_the_mask_glyph(self):
        bar = FloatingBar()

        bar.select_tool("pixelate")

        assert bar._tool_buttons["redact"]._icon_name == "mask"

    def test_a_notch_arms_its_slots_tool_before_it_opens_anything(self):
        # Reported as picking a tool and being made to choose a shape
        # instead: the click had landed in the corner of the slot, which
        # opened the menu and left the old tool armed.
        bar = FloatingBar()
        asked = Mock()
        bar.familyMenuRequested.connect(asked)
        notch = bar._tool_buttons["shapes"].notch

        QTest.mouseClick(notch, Qt.MouseButton.LeftButton)

        asked.assert_not_called()
        assert bar.active_tool == "rect"

        QTest.mouseClick(notch, Qt.MouseButton.LeftButton)

        asked.assert_called_once_with("shapes")
        assert bar.active_tool == "rect"

    @pytest.mark.parametrize("slot", ["shapes", "redact", "watermark"])
    def test_a_notch_answers_across_its_slots_corner(self, slot):
        # #77: the 9px box the spec draws the triangle in was missed often
        # enough that the menu seemed not to open at all.
        bar = FloatingBar()
        button = bar._watermark if slot == "watermark" else bar._tool_buttons[slot]
        side = tokens.BarMetric.BTN

        assert button.childAt(QPoint(side - 12, side - 12)) is button.notch
        assert button.childAt(QPoint(side - 1, side - 1)) is button.notch
        # The middle of the glyph, and either edge beside the corner, stay
        # the slot's.
        assert button.childAt(QPoint(side // 2, side // 2)) is None
        assert button.childAt(QPoint(side - 13, side - 1)) is None
        assert button.childAt(QPoint(side - 1, side - 13)) is None

    def test_the_notchs_triangle_stays_where_the_spec_draws_it(self):
        # Flush right in a 9px box 1px in from the slot's corner, however
        # big the area that answers a press.
        bar = FloatingBar()
        slot = bar._tool_buttons["shapes"]
        # The notch alone, onto a clear image the slot's size and in the
        # slot's coordinates: grab() paints a background in under it.
        image = QImage(slot.size(), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        slot.notch.render(image, slot.notch.pos(), QRegion(), QWidget.RenderFlag.DrawChildren)
        side = tokens.BarMetric.BTN

        def painted(x, y):
            return image.pixelColor(x, y).alpha() > 0

        # Its right angle sits at (side - 1, side - 3), its legs 5px long.
        assert painted(side - 2, side - 4)
        assert painted(side - 3, side - 5)
        assert not painted(side - 6, side - 8)
        assert not painted(side - 12, side - 12)


class TestFloatingBarUndoRedo:
    """SNX-40: 'undo and redo take the disabled colour when their stack is
    empty' -- implemented as a real QWidget.setEnabled(False), per the
    README's own "disabled is better" preference (see _IconButton).
    """

    def test_undo_and_redo_start_disabled(self):
        bar = FloatingBar()

        assert not bar._undo_button.isEnabled()
        assert not bar._redo_button.isEnabled()

    def test_set_undo_enabled_toggles_the_button(self):
        bar = FloatingBar()

        bar.set_undo_enabled(True)
        assert bar._undo_button.isEnabled()

        bar.set_undo_enabled(False)
        assert not bar._undo_button.isEnabled()

    def test_set_redo_enabled_toggles_the_button(self):
        bar = FloatingBar()

        bar.set_redo_enabled(True)
        assert bar._redo_button.isEnabled()

    def test_disabled_undo_glyph_uses_the_disabled_token_colour(self):
        # Checked on the button's own QIcon rather than a full bar grab():
        # a raster SVG this small never quite reaches alpha==255 at any one
        # pixel (soft antialiasing on a 1.55px stroke), so the strongest
        # -coverage pixel -- not a fully-opaque one -- is the closest this
        # icon gets to "solid", and that is enough to prove which colour it
        # was painted, independent of whatever the bar composites it over.
        bar = FloatingBar()

        pixmap = bar._undo_button.icon().pixmap(
            tokens.BarMetric.ICON, tokens.BarMetric.ICON, QIcon.Mode.Disabled
        )
        image = pixmap.toImage()
        strongest = max(
            (image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())),
            key=lambda c: c.alpha(),
        )

        expected = QColor(tokens.BarColor.TOOL_DISABLED_FG)
        assert strongest.red() == pytest.approx(expected.red(), abs=2)
        assert strongest.green() == pytest.approx(expected.green(), abs=2)
        assert strongest.blue() == pytest.approx(expected.blue(), abs=2)


class TestFloatingBarTooltips:
    """SNX-40: 'each button has a tooltip naming the control and its
    shortcut.'
    """

    @pytest.mark.parametrize(
        "slot,tooltip",
        [
            ("pen", "Pen — P"),
            ("highlighter", "Highlighter — H"),
            ("shapes", "Rectangle — R · click again for more shapes"),
            ("step", "Numbered step — S"),
            ("stamp", "Stamp — K · click again to choose one"),
            ("text", "Text — T"),
            ("redact", "Blur — B · click again to switch"),
            ("eraser", "Eraser — E"),
        ],
    )
    def test_each_slot_names_its_tool_and_the_key_that_reaches_it(self, slot, tooltip):
        bar = FloatingBar()

        assert bar._tool_buttons[slot].toolTip() == tooltip

    def test_a_family_slots_tooltip_follows_its_sibling(self):
        bar = FloatingBar()

        bar.select_tool("arrow")
        bar.select_tool("blackout")

        assert bar._tool_buttons["shapes"].toolTip() == "Arrow — A · click again for more shapes"
        assert bar._tool_buttons["redact"].toolTip() == "Blackout — B · click again to switch"

    def test_each_notch_says_what_it_opens(self):
        bar = FloatingBar()

        assert bar._tool_buttons["shapes"].notch.toolTip() == "Choose a shape"
        assert bar._tool_buttons["redact"].notch.toolTip() == "Redaction mode"
        assert bar._tool_buttons["stamp"].notch.toolTip() == "Choose a stamp"

    def test_undo_tooltip_names_the_control_and_its_shortcut(self):
        bar = FloatingBar()

        assert bar._undo_button.toolTip() == f"Undo — {FloatingBar.UNDO_SHORTCUT}"

    def test_redo_tooltip_names_the_control_and_its_shortcut(self):
        bar = FloatingBar()

        assert bar._redo_button.toolTip() == f"Redo — {FloatingBar.REDO_SHORTCUT}"

    def test_every_button_has_a_non_empty_tooltip(self):
        bar = FloatingBar()

        for button in bar.findChildren(QPushButton):
            assert button.toolTip()


class TestOneDescriptionAtATime:
    """The rail draws its own tip. Qt's came up as well wherever it works --
    Windows -- so every hover showed two."""

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay(self):
        overlay = OverlayWindow(make_frame(image_size=(1600, 1000), logical_size=(1600, 1000)))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 400, 300))
        return overlay

    @staticmethod
    def _enter(widget):
        point = QPointF(1, 1)
        QApplication.sendEvent(widget, QEnterEvent(point, point, point))

    def test_no_control_on_the_bar_opens_a_tooltip(self):
        QToolTip.hideText()
        overlay = self._overlay()

        for child in overlay.bar.findChildren(QWidget):
            point = child.mapToGlobal(QPoint(2, 2))
            QApplication.sendEvent(child, QHelpEvent(QEvent.Type.ToolTip, QPoint(2, 2), point))
            assert not QToolTip.isVisible(), type(child).__name__

    def test_every_button_says_its_name_and_key(self):
        overlay = self._overlay()

        pen = overlay.bar.button("pen")
        undo = overlay.bar.undo_button

        assert (pen.tip_text, pen.tip_key) == ("Pen", "P")
        assert undo.tip_key == "Ctrl Z"

class TestFloatingBarIntegration:
    """SNX-40: the bar wired into `OverlayWindow` -- a real child widget
    positioned under the live selection, driving the same
    undo/redo/clear/copy/save/eraser API SNX-38/39 already built.
    """

    RED = QColor(255, 0, 0)

    def _overlay(self, size=(1600, 1000)):
        frame = make_frame(image_size=size, logical_size=size)
        return OverlayWindow(frame)

    def test_bar_becomes_visible_and_positioned_once_the_overlay_is_shown(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        selection = QRect(400, 200, 200, 150)
        overlay.set_selection(selection)

        assert overlay.bar.isVisible()
        # QRectF, not selection.bottom(): QRect.bottom() is inclusive.
        expected_top = QRectF(selection).bottom() + Metric.RAIL_GAP
        assert overlay.bar.geometry().top() == expected_top

    def test_bar_waits_for_the_release_that_creates_the_region(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        overlay.region_drag.start(QPointF(400, 200))
        overlay.region_drag.extend(QPointF(600, 350))

        assert not overlay.bar.isVisible()

        overlay.region_drag.confirm(QPointF(600, 350))

        assert overlay.bar.isVisible()

    def test_bar_hides_while_a_new_region_is_dragged_over_an_old_one(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 200, 150))

        overlay.region_drag.start(QPointF(900, 500))

        assert not overlay.bar.isVisible()

    def test_bar_hides_again_once_the_selection_is_cleared(self):
        overlay = self._overlay()
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(400, 200, 200, 150))
        assert overlay.bar.isVisible()

        overlay.set_selection(None)

        assert not overlay.bar.isVisible()

    def test_bar_stays_hidden_and_unpainted_while_the_overlay_itself_is_not_shown(self):
        # None of this file's other OverlayWindow pixel tests ever call
        # .show() before grab()ing -- this is the guarantee that keeps the
        # bar from starting to paint over whatever they sample once it
        # exists as a real child widget.
        overlay = self._overlay(size=(200, 200))

        overlay.set_selection(QRect(50, 50, 50, 50))

        assert not overlay.bar.isVisible()

    def test_undo_button_click_undoes_the_newest_mark(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(0, 0, 1600, 1000))
        overlay.ink.add(
            Rectangle(
                colour=self.RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(30, 30)
            )
        )
        assert overlay.bar.undo_button.isEnabled()

        QTest.mouseClick(overlay.bar.undo_button, Qt.MouseButton.LeftButton)

        assert overlay.ink.marks == ()
        assert not overlay.bar.undo_button.isEnabled()

    def test_ctrl_shift_z_restores_the_undone_mark(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(0, 0, 1600, 1000))
        mark = Rectangle(
            colour=self.RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(30, 30)
        )
        overlay.ink.add(mark)
        overlay.ink.undo()
        assert overlay.bar.redo_enabled

        QTest.keyClick(
            overlay,
            Qt.Key.Key_Z,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        )

        assert overlay.ink.marks == (mark,)

    def test_clear_all_marks_in_the_more_menu_empties_the_ink_layer(self):
        overlay = self._overlay()
        overlay.show()
        overlay.set_selection(QRect(0, 0, 1600, 1000))
        overlay.ink.add(
            Rectangle(
                colour=self.RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(30, 30)
            )
        )
        overlay.bar.more_button.click()

        overlay.menus.more.clear_row.click()

        assert overlay.ink.marks == ()

    def test_ctrl_backspace_clears_them_too(self):
        overlay = self._overlay()
        overlay.show()
        overlay.set_selection(QRect(0, 0, 1600, 1000))
        overlay.ink.add(
            Rectangle(
                colour=self.RED, stroke_width=4, start=QPointF(10, 10), end=QPointF(30, 30)
            )
        )

        QTest.keyClick(overlay, Qt.Key.Key_Backspace, Qt.KeyboardModifier.ControlModifier)

        assert overlay.ink.marks == ()

    def test_hidden_marks_are_off_the_screen_and_still_in_what_is_copied(self):
        overlay = self._overlay()
        overlay.show()
        overlay.set_selection(QRect(0, 0, 400, 300))
        overlay.ink.add(
            Rectangle(
                colour=self.RED, stroke_width=8, start=QPointF(50, 50), end=QPointF(200, 200)
            )
        )
        QApplication.processEvents()

        QTest.keyClick(overlay, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)

        assert overlay.ink.hidden
        assert pixel(overlay.grab().toImage(), 50, 120) != self.RED
        assert overlay.delivery.rendered_image().pixelColor(50, 120) == self.RED
        QTest.keyClick(overlay, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
        assert pixel(overlay.grab().toImage(), 50, 120) == self.RED

    def test_drawing_brings_hidden_marks_back(self):
        overlay = self._overlay()
        overlay.show()
        overlay.set_selection(QRect(0, 0, 400, 300))
        overlay.ink.set_hidden(True)

        overlay.bar.select_tool("pen")
        overlay.ink.start_stroke(QPointF(20, 20))

        assert not overlay.ink.hidden

    def test_the_top_bars_close_leaves_without_copying(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay = self._overlay()
        overlay.show()
        overlay.set_selection(QRect(0, 0, 400, 300))

        overlay.chooser.row.close_button.click()

        assert not overlay.isVisible()
        assert copied == []

    def test_clicking_the_eraser_tool_button_arms_the_eraser(self):
        overlay = self._overlay()

        QTest.mouseClick(overlay.bar._tool_buttons["eraser"], Qt.MouseButton.LeftButton)

        assert overlay.tools.eraser_active

    def test_clicking_a_different_tool_disarms_the_eraser(self):
        overlay = self._overlay()
        QTest.mouseClick(overlay.bar._tool_buttons["eraser"], Qt.MouseButton.LeftButton)
        assert overlay.tools.eraser_active

        QTest.mouseClick(overlay.bar._tool_buttons["pen"], Qt.MouseButton.LeftButton)

        assert not overlay.tools.eraser_active

    def test_copy_button_click_copies_the_current_marks(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            output_module, "copy_image_to_clipboard", lambda image: calls.append(image)
        )
        overlay = self._overlay(size=(200, 200))
        overlay.set_selection(QRect(0, 0, 200, 200))

        overlay.bar._action.activated.emit("Copy")

        assert len(calls) == 1

    def test_save_button_click_writes_a_file(self, monkeypatch, tmp_path):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        overlay = self._overlay(size=(50, 50))
        overlay.set_selection(QRect(0, 0, 50, 50))

        overlay.bar._action.activated.emit("Save")

        assert (tmp_path / "Pictures" / "snipux").exists()

    def test_copy_button_click_dismisses_the_overlay(self, monkeypatch):
        # SNX-62: `copy()` alone -- flatten, clipboard, toast -- used to
        # leave the overlay open, which is what let
        # AppController.start_capture()'s re-entrancy guard refuse every
        # later Snip request for the rest of the session. Mirrors
        # TestKeyboardEnter's own "and closes" test above for Enter's
        # copy-and-dismiss, but through the bar's actual button.
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", lambda image: None)
        overlay = self._overlay(size=(200, 200))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(0, 0, 200, 200))

        overlay.bar._action.activated.emit("Copy")

        assert not overlay.isVisible()

    def test_save_button_click_dismisses_the_overlay(self, monkeypatch, tmp_path):
        # Same fix as test_copy_button_click_dismisses_the_overlay above,
        # for Save.
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        overlay = self._overlay(size=(50, 50))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(0, 0, 50, 50))

        overlay.bar._action.activated.emit("Save")

        assert not overlay.isVisible()
