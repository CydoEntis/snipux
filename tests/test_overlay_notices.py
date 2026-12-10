"""The toast, the hint HUD and the close button."""

import os

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QLineEdit

from pathlib import Path
import snipux.output as output_module
from snipux.design import color as design_color
from snipux.design import font_families
from snipux.design import tokens
from snipux.shapes import Rectangle
from snipux.overlay import OverlayWindow
from snipux.overlay.reframing import Reframing
from snipux.overlay.selectionframe import Handle
from snipux.overlaychrome import HintHUD, Toast

from overlay_support import make_frame, pixel, qapp


class TestToast:
    """SNX-45: the standalone `Toast` widget -- content, positioning and
    the single-instance-replaces-and-restarts-the-timer behaviour the
    spec's "Toast" section describes. `TestOverlayWindowToasts` below
    covers the four callers (`copy`/`save`/`clear`/`discard`) that drive
    this widget through `OverlayWindow.notices.say`.
    """

    def test_show_message_sets_the_icon_and_the_text(self):
        toast = Toast()

        toast.show_message("copy", "Copied to clipboard", QRectF(0, 0, 800, 600))

        assert toast._text_label.text() == "Copied to clipboard"
        assert not toast._icon_label.pixmap().isNull()
        assert toast.isVisible()

    def test_show_message_positions_bottom_centre_of_the_given_window_size(self):
        toast = Toast()
        window_size = QRectF(0, 0, 800, 600)

        toast.show_message("save", "Saved to ~/Pictures/snipux", window_size)

        size = toast.sizeHint()
        expected_left = round((window_size.width() - size.width()) / 2)
        expected_top = round(
            window_size.bottom() - tokens.Metric.TOAST_BOTTOM - size.height()
        )
        assert toast.geometry().left() == expected_left
        assert toast.geometry().top() == expected_top

    def test_dismiss_timer_interval_matches_tokens_toast_ms(self):
        toast = Toast()

        toast.show_message("trash", "Cleared all marks ·", QRectF(0, 0, 400, 300))

        assert toast._timer.interval() == tokens.Metric.TOAST_MS
        assert toast._timer.isSingleShot()
        assert toast._timer.isActive()

    def test_toast_dismisses_itself_once_the_timer_fires(self):
        # Simulated rather than waited for real -- TOAST_MS is 2 real
        # seconds, and `overlay.selection_painter.advance_ants`/`selection_painter.ants_timer` tests above
        # already establish the pattern of driving a QTimer's own slot
        # directly instead of blocking the suite on it.
        toast = Toast()
        toast.show_message("copy", "Copied to clipboard", QRectF(0, 0, 400, 300))
        assert toast.isVisible()

        toast._timer.timeout.emit()

        assert not toast.isVisible()

    def test_a_second_message_replaces_the_first_rather_than_stacking(self):
        toast = Toast()
        toast.show_message("copy", "Copied to clipboard", QRectF(0, 0, 400, 300))

        toast.show_message("save", "Saved to ~/Pictures/snipux", QRectF(0, 0, 400, 300))

        # One widget, its content overwritten -- not a second Toast
        # instance sitting behind or beside the first.
        assert toast._text_label.text() == "Saved to ~/Pictures/snipux"
        assert toast.isVisible()

    def test_a_second_message_restarts_the_dismiss_timer(self):
        toast = Toast()
        toast.show_message("copy", "Copied to clipboard", QRectF(0, 0, 400, 300))
        first_timer = toast._timer

        toast.show_message("save", "Saved to ~/Pictures/snipux", QRectF(0, 0, 400, 300))

        # The same QTimer instance, still running -- QTimer.start() on an
        # already-active timer resets its remaining time, which is what
        # "restarts the timer" means here rather than a fresh timer object.
        assert toast._timer is first_timer
        assert toast._timer.isActive()


class TestOverlayWindowToasts:
    """SNX-45: `copy`/`save`/`clear`/`discard` each toast the message and
    glyph docs/design/overlay-redesign.md's "Toast" section names, through
    the same `notices.toast` instance -- `TestToast` above covers that widget's
    own content/positioning/timer behaviour in isolation.
    """

    RED = QColor(255, 0, 0)

    def _overlay(self, size=(200, 200)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, *size))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_copy_shows_the_copied_to_clipboard_toast(self, monkeypatch):
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", lambda image: None)
        overlay = self._overlay()

        overlay.delivery.copy()

        assert overlay.notices.toast.isVisible()
        assert overlay.notices.toast._text_label.text() == "Copied to clipboard"

    def test_save_shows_the_saved_toast(self, monkeypatch, tmp_path):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        overlay = self._overlay()

        overlay.delivery.save()

        assert overlay.notices.toast.isVisible()
        # os.sep, not a literal "/": the toast renders the folder through
        # `output.display_path`, which uses the platform's own separator so
        # one path is never spelled two ways in a single string.
        assert overlay.notices.toast._text_label.text() == (
            f"Saved to ~{os.sep}Pictures{os.sep}snipux"
        )

    def test_pick_color_at_shows_what_was_copied(self, monkeypatch):
        monkeypatch.setattr(output_module, "copy_text_to_clipboard", lambda text: None)
        overlay = self._overlay()
        overlay.desk.frame.image.fill(QColor(0x3B, 0x82, 0xF6))

        overlay.eyedropper.pick_at(QPointF(50, 50))

        assert overlay.notices.toast.isVisible()
        assert overlay.notices.toast._text_label.text() == "Copied #3b82f6"

    def test_clear_shows_a_toast_that_undoes_it(self):
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(10, 10))
        )

        overlay.ink.clear()

        assert overlay.ink.marks == ()
        assert overlay.notices.toast.isVisible()
        assert overlay.notices.toast._text_label.text() == "Cleared all marks ·"
        overlay.notices.toast.action.click()
        assert len(overlay.ink.marks) == 1
        assert not overlay.notices.toast.isVisible()

    def test_discard_shows_the_ink_discarded_toast_and_empties_the_ink_layer(self):
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(10, 10))
        )

        overlay.ink.discard()

        assert overlay.ink.marks == ()
        assert overlay.notices.toast.isVisible()
        assert overlay.notices.toast._text_label.text() == "Ink discarded"

    def test_a_toast_raised_while_the_first_is_showing_replaces_it(self):
        overlay = self._overlay()
        # SNX-72: clear() is a no-op (no toast) with nothing to clear, so a
        # mark must be on screen first for it to actually fire one.
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(10, 10))
        )

        overlay.ink.clear()
        assert overlay.notices.toast._text_label.text() == "Cleared all marks ·"
        overlay.ink.discard()

        # Still the one `notices.toast` instance -- its message overwritten, not a
        # second toast stacked alongside the first.
        assert overlay.notices.toast._text_label.text() == "Ink discarded"

    def test_toast_stays_hidden_while_the_overlay_itself_is_not_shown(self, monkeypatch):
        # Mirrors test_bar_stays_hidden_and_unpainted_while_the_overlay_itself_is_not_shown
        # above: none of this file's other OverlayWindow pixel tests call
        # .show() before grab()ing, so a toast triggered by any of the four
        # actions below must not become a real, paintable child widget.
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", lambda image: None)
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))

        overlay.delivery.copy()
        overlay.ink.clear()
        overlay.ink.discard()

        assert not overlay.notices.toast.isVisible()


class TestToastExcludedFromExport:
    """SNX-45 AC: 'a toast never appears in the exported image.'"""

    def test_rendered_image_is_unaffected_by_a_toast_shown_over_it(self, monkeypatch):
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", lambda image: None)
        size = (600, 600)
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        # The selection spans the whole window, including the toast's own
        # bottom-centre screen position -- a leak would show up there as a
        # pixel-colour mismatch against the frame's own base colour.
        overlay.set_selection(QRect(0, 0, *size))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        overlay.delivery.copy()
        assert overlay.notices.toast.isVisible()  # actually on screen, not a no-op

        rendered = overlay.delivery.rendered_image()

        toast_center = overlay.notices.toast.geometry().center()
        assert pixel(rendered, toast_center) == QColor(10, 20, 30)


class TestHintHUDComposition:
    """SNX-46: the standalone `HintHUD` widget's content -- the exact hint
    line from docs/design/overlay-redesign.md's "Top hint HUD" section, with
    key names (`Esc`, `Enter`, the tool shortcuts -- the colour's `C` and
    Edit's `E` among them) set apart from the surrounding
    prose by family and colour, per "Key names are mono in pure white."
    """

    def test_reads_the_full_hint_line(self):
        hud = HintHUD()

        text = "".join(label.text() for label in hud.findChildren(QLabel))

        assert text == (
            "Esc close · Enter finish · "
            "V P H R O A L N K T B X I C E pick a tool · drag an edge to move or resize · "
            "arrows nudge · Alt+arrows resize"
            " — the ink stays where you put it"
        )

    def test_key_segments_cover_esc_enter_and_every_tool_shortcut_in_order(self):
        hud = HintHUD()

        key_texts = [text for text, is_key in hud._segments() if is_key]

        assert key_texts == [
            "Esc",
            "Enter",
            "V P H R O A L N K T B X I C E",
            "arrows",
            "Alt+arrows",
        ]

    def test_key_segments_are_set_in_the_mono_family_at_pure_white(self):
        hud = HintHUD()
        labels = {label.text(): label for label in hud.findChildren(QLabel)}
        mono = font_families().mono
        key_colour = design_color("HUD_KEY").name()

        for text, is_key in hud._segments():
            if is_key:
                label = labels[text]
                assert label.font().family() == mono
                assert label.styleSheet() == f"color: {key_colour};"

    def test_prose_segments_are_set_in_the_ui_family_at_the_muted_hud_colour(self):
        hud = HintHUD()
        labels = {label.text(): label for label in hud.findChildren(QLabel)}
        ui = font_families().ui
        prose_colour = design_color("HUD_TEXT").name()

        for text, is_key in hud._segments():
            if not is_key:
                label = labels[text]
                assert label.font().family() == ui
                assert label.styleSheet() == f"color: {prose_colour};"

    def test_key_colour_reads_brighter_than_the_prose_colour(self):
        # "Key names are mono in pure white" against the surrounding
        # prose's own muted colour -- checked as a plain luminance
        # comparison rather than hard-coding "white", so this stays true
        # even if HUD_KEY/HUD_TEXT's exact hexes ever change.
        key = design_color("HUD_KEY")
        prose = design_color("HUD_TEXT")

        assert key.lightness() > prose.lightness()

    def test_height_matches_the_token(self):
        hud = HintHUD()

        assert hud.height() == tokens.Metric.HUD_H


class TestHintHUDFill:
    """SNX-46: the bar's own translucent fill -- `HUD_BG` at
    `HUD_BG_ALPHA` -- same convention as `TestFloatingBarFill`'s callout for
    the floating bar's own "alpha, not opacity" fill.
    """

    def test_background_pixel_is_painted_at_the_token_alpha(self):
        hud = HintHUD()
        # Wider than the hint line's own sizeHint, so the stretches on
        # either side of the centred text leave real background-only room
        # to sample near an edge.
        hud.resize(hud.sizeHint().width() + 400, tokens.Metric.HUD_H)

        rendered = hud.grab().toImage()
        sampled = pixel(rendered, 2, 2)

        expected_alpha = round(tokens.Color.HUD_BG_ALPHA * 255)
        expected_rgb = QColor(tokens.Color.HUD_BG).getRgb()[:3]
        assert sampled.alpha() == pytest.approx(expected_alpha, abs=2)
        # abs=1, not exact equality: a 50%-alpha fill's premultiplied RGB
        # can round either way, the same one-off drift TestOverlayWindow's
        # own DIM-scrim test (_blend) already tolerates for the same reason.
        for sampled, expected in zip(
            (sampled.red(), sampled.green(), sampled.blue()), expected_rgb
        ):
            assert sampled == pytest.approx(expected, abs=1)


class TestHintHUDOverlayIntegration:
    """SNX-46: `HintHUD` wired into `OverlayWindow` as `notices.hud`, behind the
    `hints` preference the spec's "Top hint HUD" section puts it behind --
    default off as of SNX-65, since the banner read as a stray element
    across the top of every capture rather than help -- and gated on this
    window's own visibility the same way `bar`/`notices.toast` already are
    (`TestFloatingBarIntegration`/`TestOverlayWindowToasts` above document
    why).
    """

    def _overlay(self, size=(800, 600), **kwargs):
        frame = make_frame(image_size=size, logical_size=size)
        return OverlayWindow(frame, **kwargs)

    def test_hints_enabled_defaults_to_false(self):
        overlay = self._overlay()

        assert not overlay.notices.hints_enabled

    def test_hud_becomes_visible_once_the_overlay_is_shown(self):
        overlay = self._overlay(hints_enabled=True)

        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        assert overlay.notices.hud.isVisible()

    def test_hud_spans_the_full_window_width_at_the_token_height(self):
        overlay = self._overlay(size=(800, 600))

        assert overlay.notices.hud.geometry() == QRect(0, 0, 800, tokens.Metric.HUD_H)

    def test_hud_stays_hidden_while_the_overlay_itself_is_not_shown(self):
        # Mirrors
        # test_bar_stays_hidden_and_unpainted_while_the_overlay_itself_is_not_shown:
        # none of this file's other OverlayWindow pixel tests call .show()
        # before grab()ing, so the HUD must not leak into any of them just
        # because it exists as a real child widget -- true regardless of the
        # preference, but hints_enabled=True is the stricter case since
        # default-off alone would already keep it hidden here.
        overlay = self._overlay(hints_enabled=True)

        assert not overlay.notices.hud.isVisible()

    def test_set_hints_enabled_false_hides_the_hud_immediately(self):
        overlay = self._overlay(hints_enabled=True)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        assert overlay.notices.hud.isVisible()

        overlay.notices.set_hints_enabled(False)

        assert not overlay.notices.hud.isVisible()
        assert not overlay.notices.hints_enabled

    def test_set_hints_enabled_true_shows_it_again(self):
        overlay = self._overlay(hints_enabled=True)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.notices.set_hints_enabled(False)
        assert not overlay.notices.hud.isVisible()

        overlay.notices.set_hints_enabled(True)

        assert overlay.notices.hud.isVisible()

    def test_constructor_can_start_with_the_preference_off(self):
        overlay = self._overlay(hints_enabled=False)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        assert not overlay.notices.hints_enabled
        assert not overlay.notices.hud.isVisible()

    def test_constructor_can_start_with_the_preference_on(self):
        # The AC's "still reachable... for a user who wants to see the
        # shortcuts": a caller (or `?`, see TestHintPreferenceKeyboardToggle
        # below) can still ask for the banner from the very first frame.
        overlay = self._overlay(hints_enabled=True)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        assert overlay.notices.hints_enabled
        assert overlay.notices.hud.isVisible()

    def test_hud_hides_again_once_the_overlay_itself_is_hidden(self):
        overlay = self._overlay(hints_enabled=True)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        assert overlay.notices.hud.isVisible()

        overlay.hide()

        assert not overlay.notices.hud.isVisible()


class TestReframingClearsTheShownHUD:
    """SNX-46 AC: 'the selection cannot be dragged up underneath the HUD
    while it is shown.' SNX-33's own `_TOP_CLEARANCE` (52) already reserved
    this room ahead of the HUD existing -- this asserts the two actually
    agree, per the ticket's "the HUD and that constraint have to agree,"
    rather than just trusting the arithmetic in each one's comments.

    SNX-65: hints are off by default now, so every case here that means to
    exercise the clamp constructs with `hints_enabled=True` explicitly --
    the class name says "shown" HUD, not "possibly shown."
    """

    def test_top_clearance_constant_is_at_least_the_huds_own_height(self):
        assert Reframing._TOP_CLEARANCE >= tokens.Metric.HUD_H

    def test_dragging_the_top_left_corner_off_screen_stops_clear_of_the_visible_hud(self):
        frame = make_frame(image_size=(400, 400), logical_size=(400, 400))
        overlay = OverlayWindow(frame, hints_enabled=True)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        assert overlay.notices.hud.isVisible()
        overlay.set_selection(QRect(100, 100, 150, 100))
        press = overlay.selection.corner_hit_rect(Handle.TOP_LEFT).center().toPoint()

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=press)
        QTest.mouseMove(overlay, QPoint(-50, -50))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(-50, -50))

        # QRect.bottom() is inclusive (top + height - 1) -- the same trap
        # `selection.bracket_path`/`FloatingBarIntegration` already document -- so
        # the clamped selection's top must clear it, not just equal it.
        assert overlay.selection.rect.y() > overlay.notices.hud.geometry().bottom()

    def test_dragging_the_top_left_corner_off_screen_reaches_the_top_with_hints_off(self):
        # SNX-65 AC: "the selection can use the screen space the HUD
        # previously reserved at the top." With hints off (the default),
        # `_TOP_CLEARANCE` must not hold that 52px strip shut for a bar
        # nobody is shown -- the corner should be free to reach y == 0.
        frame = make_frame(image_size=(400, 400), logical_size=(400, 400))
        overlay = OverlayWindow(frame)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        assert not overlay.notices.hud.isVisible()
        overlay.set_selection(QRect(100, 100, 150, 100))
        press = overlay.selection.corner_hit_rect(Handle.TOP_LEFT).center().toPoint()

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=press)
        QTest.mouseMove(overlay, QPoint(-50, -50))
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(-50, -50))

        assert overlay.selection.rect.y() == 0


class TestHintHUDExcludedFromExport:
    """SNX-46 AC: 'the HUD never appears in the exported image.'"""

    def test_rendered_image_is_identical_whether_or_not_the_hud_is_shown(self):
        size = (400, 400)
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame, hints_enabled=True)
        overlay.set_selection(QRect(52, 52, 200, 150))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        assert overlay.notices.hud.isVisible()  # actually on screen, not a no-op

        with_hud = overlay.delivery.rendered_image()

        overlay.notices.set_hints_enabled(False)
        assert not overlay.notices.hud.isVisible()

        without_hud = overlay.delivery.rendered_image()

        assert with_hud == without_hud


class TestHintPreferenceKeyboardToggle:
    """SNX-65 AC: the hint text stays reachable, without editing a file, for
    a user who wants to see the shortcuts -- `?` flips `notices.hints_enabled` the
    same way a caller driving `set_hints_enabled` directly would.
    """

    def _overlay(self, **kwargs):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame, **kwargs)
        overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_question_mark_turns_the_hud_on_from_the_default_off_state(self):
        overlay = self._overlay()
        assert not overlay.notices.hud.isVisible()

        QTest.keyClick(overlay, Qt.Key.Key_Question)

        assert overlay.notices.hints_enabled
        assert overlay.notices.hud.isVisible()

    def test_question_mark_turns_the_hud_back_off(self):
        overlay = self._overlay(hints_enabled=True)
        assert overlay.notices.hud.isVisible()

        QTest.keyClick(overlay, Qt.Key.Key_Question)

        assert not overlay.notices.hints_enabled
        assert not overlay.notices.hud.isVisible()

    def test_question_mark_is_suppressed_while_shortcuts_are_suppressed(self):
        # Mirrors the tool-letter shortcuts' own suppression while a
        # text-editing widget has focus (_shortcuts_suppressed) -- typing
        # "?" into a label must not also toggle the HUD out from under it.
        # Not shown, same as TestKeyboardToolShortcuts's own suppression
        # cases -- self.focusWidget() reports a child given focus via
        # setFocus() regardless of whether the window is ever shown, and an
        # actually-shown window here would hand focus to the bar's first
        # button instead of respecting this label's setFocus() call.
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))
        label = QLineEdit(overlay)
        label.setFocus()

        QTest.keyClick(overlay, Qt.Key.Key_Question)

        assert not overlay.notices.hints_enabled


class TestCloseButton:
    """SNX-80 AC: 'the overlay shows a visible control that closes it
    without capturing; using it discards any ink and takes no screenshot;
    it is reachable no matter which tool is selected and whether or not
    ink has been drawn; it does not appear in the exported image; its
    tooltip names Escape.'
    """

    RED = QColor(255, 0, 0)

    def _overlay(self, with_selection=True):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        if with_selection:
            overlay.set_selection(QRect(0, 0, 200, 200))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_away_while_the_top_bar_offers_the_same(self):
        overlay = self._overlay(with_selection=False)

        assert overlay.chooser.row.isVisible()
        assert not overlay.notices.close_button.isVisible()

    def test_away_while_the_rail_offers_the_same(self):
        overlay = self._overlay()

        assert overlay.bar.isVisible()
        assert not overlay.notices.close_button.isVisible()

    def test_there_where_neither_is_on_screen(self):
        # Mid-drag: a selection, so no top bar, and no rail until the
        # release.
        overlay = self._overlay(with_selection=False)

        overlay.region_drag.start(QPointF(20, 20))
        overlay.region_drag.extend(QPointF(120, 120))

        assert overlay.notices.close_button.isVisible()

    def test_hidden_while_the_overlay_itself_is_not_shown(self):
        # Mirrors `bar`'s own "stays hidden and unpainted" guarantee --
        # this window is never actually shown, so nothing in it should be
        # either.
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)

        assert not overlay.notices.close_button.isVisible()

    def test_tooltip_names_escape(self):
        overlay = self._overlay()

        assert "Escape" in overlay.notices.close_button.toolTip()

    def test_click_discards_ink_and_closes_without_capturing(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            output_module, "copy_image_to_clipboard", lambda image: calls.append(image)
        )
        overlay = self._overlay()
        overlay.ink.add(
            Rectangle(colour=self.RED, stroke_width=4, start=QPointF(0, 0), end=QPointF(10, 10))
        )
        overlay.bar.hide()
        overlay.notices.place_close_button()

        QTest.mouseClick(overlay.notices.close_button, Qt.MouseButton.LeftButton)

        assert overlay.ink.marks == ()
        assert not overlay.isVisible()
        assert calls == []  # never captured

    def test_the_top_bars_close_leaves_before_any_selection(self):
        overlay = self._overlay(with_selection=False)

        QTest.mouseClick(overlay.chooser.row.close_button, Qt.MouseButton.LeftButton)

        assert not overlay.isVisible()

    def test_excluded_from_the_exported_image(self):
        size = (200, 200)
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        # The selection spans the whole window, including the close
        # button's own fixed corner position -- a leak would show up there
        # as a pixel-colour mismatch against the frame's own base colour.
        overlay.set_selection(QRect(0, 0, *size))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.bar.hide()
        overlay.notices.place_close_button()

        rendered = overlay.delivery.rendered_image()

        button_center = overlay.notices.close_button.geometry().center()
        assert pixel(rendered, button_center) == QColor(10, 20, 30)
