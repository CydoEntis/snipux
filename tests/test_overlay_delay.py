"""The capture delay."""

import time

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux.capture import BackendRegistry
from snipux.design import tokens
from snipux.shapes import Callout
from snipux.overlay import OverlayWindow

from overlay_support import (
    _FailingCaptureBackend,
    _FakeCaptureBackend,
    _FakeWindowProvider,
    _close_stray_toplevel_windows,
    _mark,
    _send_move,
    _wait_for_the_grab,
    _wait_until,
    make_frame,
    qapp,
)


class TestCaptureModeDelayIntegration:
    """SNX-50 AC: picking a mode in the popover while `delayed.delay` isn't `Off`
    hides `OverlayWindow` before any wait begins, shows a countdown while
    it's gone, re-grabs through `delayed.registry` -- the same `BackendRegistry`
    the first frame came through, per CLAUDE.md's one architectural rule
    applying to this grab exactly as it does to the first -- and re-opens
    over the fresh frame with the tool/colour/stroke the user had chosen.
    A delay of `Off` (the default `tokens.DELAYS[0]`) does none of that.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    REGION_LABEL = tokens.CAPTURE_MODES[0][0]
    # Window arms rather than capturing, so it proves a mode's own dispatch
    # ran without the snip finishing underneath the assertions.
    WINDOW_LABEL = "Window"

    def _overlay(self, registry=None, size=(600, 600)):
        frame = make_frame(image_size=size, logical_size=size)
        # A provider that can answer, or Window falls back to Region.
        overlay = OverlayWindow(
            frame,
            registry=registry,
            geometry_provider=_FakeWindowProvider(QRectF(0, 0, 100, 100)),
        )
        overlay.set_selection(QRect(400, 200, 100, 100))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def _open_popover_and_set_delay(self, overlay, delay_clicks=1):
        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        for _ in range(delay_clicks):
            QTest.mouseClick(overlay.menus.capture._delay_row, Qt.MouseButton.LeftButton)

    def _confirm_mode(self, overlay, label):
        QTest.mouseClick(overlay.menus.capture._rows[label], Qt.MouseButton.LeftButton)

    def test_confirming_a_mode_with_a_delay_hides_the_overlay_before_the_wait_begins(self):
        overlay = self._overlay()
        self._open_popover_and_set_delay(overlay)  # DELAYS[1] == "3s"
        assert overlay.delayed.delay == tokens.DELAYS[1]

        self._confirm_mode(overlay, self.REGION_LABEL)

        assert not overlay.isVisible()
        # The wait itself hasn't elapsed at all yet -- this isn't "hidden
        # eventually," it's hidden synchronously, before the first tick.
        assert overlay.delayed.remaining == 3

    def test_a_countdown_is_visible_while_the_overlay_is_hidden(self):
        overlay = self._overlay()
        self._open_popover_and_set_delay(overlay)

        self._confirm_mode(overlay, self.REGION_LABEL)

        assert not overlay.isVisible()
        assert overlay.delayed.countdown.isVisible()
        assert overlay.delayed.countdown._label.text() == "3"

    def test_countdown_ticks_down_once_per_second_elapsed(self):
        overlay = self._overlay()
        self._open_popover_and_set_delay(overlay)
        self._confirm_mode(overlay, self.REGION_LABEL)

        overlay.delayed.timer.timeout.emit()
        assert overlay.delayed.countdown._label.text() == "2"
        overlay.delayed.timer.timeout.emit()
        assert overlay.delayed.countdown._label.text() == "1"

    def test_after_the_wait_a_fresh_frame_is_captured_through_the_registry(self):
        original_frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        regrabbed_frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        registry = BackendRegistry([_FakeCaptureBackend(regrabbed_frame)])
        overlay = OverlayWindow(original_frame, registry=registry)
        overlay.set_selection(QRect(400, 200, 100, 100))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        self._open_popover_and_set_delay(overlay)
        self._confirm_mode(overlay, self.REGION_LABEL)

        for _ in range(3):
            overlay.delayed.timer.timeout.emit()
        _wait_for_the_grab(overlay)

        # Identity, not just equal content: this must be the frame the
        # fake backend handed back through `_registry.capture()`, never
        # the original `frame` the constructor was given.
        assert overlay.desk.frame is regrabbed_frame
        assert overlay.desk.frame is not original_frame

    def test_the_overlay_reopens_once_the_countdown_reaches_zero(self):
        regrabbed_frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        registry = BackendRegistry([_FakeCaptureBackend(regrabbed_frame)])
        overlay = self._overlay(registry=registry)
        self._open_popover_and_set_delay(overlay)
        self._confirm_mode(overlay, self.REGION_LABEL)

        for _ in range(3):
            overlay.delayed.timer.timeout.emit()
        _wait_for_the_grab(overlay)

        assert overlay.isVisible()
        assert not overlay.delayed.countdown.isVisible()
        # The stale selection described the *old* content; it's cleared
        # rather than carried over onto the new frame's pixels.
        assert overlay.selection.rect is None

    def test_reopened_overlay_keeps_the_tool_colour_and_stroke_the_user_chose(self):
        regrabbed_frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        registry = BackendRegistry([_FakeCaptureBackend(regrabbed_frame)])
        overlay = self._overlay(registry=registry)
        QTest.mouseClick(overlay.bar._tool_buttons["pen"], Qt.MouseButton.LeftButton)
        QTest.mouseClick(overlay.bar._style_dot, Qt.MouseButton.LeftButton)
        _name, target_hex = tokens.INK_SWATCHES[3]
        QTest.mouseClick(
            overlay.tools.style_popover._swatch_buttons[target_hex], Qt.MouseButton.LeftButton
        )
        overlay.tools.style_popover._size_slider.setValue(21)
        QTest.keyClick(overlay, Qt.Key.Key_Escape)  # closes the popover, nothing more
        self._open_popover_and_set_delay(overlay)
        self._confirm_mode(overlay, self.REGION_LABEL)

        for _ in range(3):
            overlay.delayed.timer.timeout.emit()
        _wait_for_the_grab(overlay)

        assert overlay.bar.active_tool == "pen"
        assert overlay.tools.styles.of("pen").colour == target_hex
        assert overlay.tools.styles.of("pen").size == 21
        assert overlay.bar._style_dot.style == overlay.tools.styles.of("pen")

    def test_delayed_window_pick_still_arms_window_picking_on_the_new_frame(self):
        # The picked mode isn't forgotten across the wait -- Window and Full
        # screen still do their own thing against the fresh frame, same as
        # they would with no delay at all.
        regrabbed_frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        registry = BackendRegistry([_FakeCaptureBackend(regrabbed_frame)])
        overlay = self._overlay(registry=registry)
        self._open_popover_and_set_delay(overlay)
        self._confirm_mode(overlay, self.WINDOW_LABEL)

        for _ in range(3):
            overlay.delayed.timer.timeout.emit()
        _wait_for_the_grab(overlay)

        assert overlay.picking.window_armed

    def test_failed_regrab_restores_the_old_frame_and_toasts_instead_of_crashing(self):
        original_frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        registry = BackendRegistry([_FailingCaptureBackend()])
        overlay = OverlayWindow(original_frame, registry=registry)
        overlay.set_selection(QRect(400, 200, 100, 100))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        self._open_popover_and_set_delay(overlay)
        self._confirm_mode(overlay, self.REGION_LABEL)

        for _ in range(3):
            overlay.delayed.timer.timeout.emit()
        _wait_for_the_grab(overlay)

        assert overlay.isVisible()
        assert overlay.desk.frame is original_frame
        assert overlay.notices.toast.isVisible()
        assert "capture failed" in overlay.notices.toast._text_label.text()

    # -- the countdown is gone before the picture is taken -------------------

    def test_the_countdown_is_off_screen_for_a_while_before_the_grab(self):
        overlay = self._overlay()
        seen = []

        class Backend(_FakeCaptureBackend):
            def capture(self):
                seen.append((overlay.delayed.countdown.isVisible(), time.monotonic()))
                return super().capture()

        overlay.delayed.registry = BackendRegistry(
            [Backend(make_frame(image_size=(600, 600), logical_size=(600, 600)))]
        )
        self._open_popover_and_set_delay(overlay)
        self._confirm_mode(overlay, self.REGION_LABEL)

        for _ in range(2):
            overlay.delayed.timer.timeout.emit()
        assert overlay.delayed.countdown.isVisible()
        overlay.delayed.timer.timeout.emit()

        # The grab is the event loop's to run, once the compositor has had
        # time to take the countdown away; the snip is still waiting.
        assert seen == []
        assert not overlay.delayed.countdown.isVisible()
        assert overlay.delayed.counting_down
        hidden_at = time.monotonic()
        _wait_until(lambda: seen)
        [(visible, at)] = seen
        assert not visible
        assert at - hidden_at >= 0.1
        assert not overlay.delayed.counting_down

    # -- a drag, with no mode picked first -----------------------------------

    def _drag(self, overlay, start=QPoint(50, 60), end=QPoint(250, 200)):
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
        _send_move(overlay, end, Qt.MouseButton.LeftButton)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)

    def _ready_to_drag(self, backend, **kwargs):
        overlay = OverlayWindow(
            make_frame(image_size=(600, 600), logical_size=(600, 600)),
            registry=BackendRegistry([backend]),
            **kwargs,
        )
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.delayed.set_delay(tokens.DELAYS[1])
        return overlay

    def _wait_out(self, overlay):
        for _ in range(3):
            overlay.delayed.timer.timeout.emit()
        _wait_for_the_grab(overlay)

    def test_a_plain_drag_waits_out_the_delay_and_keeps_its_rectangle(self):
        fresh = make_frame(image_size=(600, 600), logical_size=(600, 600))
        overlay = self._ready_to_drag(_FakeCaptureBackend(fresh))

        self._drag(overlay)

        assert not overlay.isVisible()
        assert overlay.delayed.counting_down
        self._wait_out(overlay)
        assert overlay.isVisible()
        assert overlay.desk.frame is fresh
        assert overlay.selection.rect == QRect(50, 60, 200, 140)
        overlay.close()

    def test_the_picture_a_delay_was_waited_out_for_can_be_dragged_on(self):
        fresh = make_frame(image_size=(600, 600), logical_size=(600, 600))
        overlay = self._ready_to_drag(_FakeCaptureBackend(fresh))
        overlay.choosing.on_mode(self.REGION_LABEL)
        self._wait_out(overlay)

        self._drag(overlay)

        assert overlay.isVisible() and not overlay.delayed.counting_down
        assert overlay.selection.rect == QRect(50, 60, 200, 140)
        overlay.close()

    def test_setting_another_delay_is_asking_for_another_wait(self):
        fresh = make_frame(image_size=(600, 600), logical_size=(600, 600))
        overlay = self._ready_to_drag(_FakeCaptureBackend(fresh))
        overlay.choosing.on_mode(self.REGION_LABEL)
        self._wait_out(overlay)
        overlay.delayed.set_delay(tokens.DELAYS[2])

        self._drag(overlay)

        assert overlay.delayed.counting_down
        overlay.delayed.timer.stop()

    def test_a_record_drag_is_left_to_the_record_bar(self):
        asked = []
        overlay = self._ready_to_drag(
            _FailingCaptureBackend(),
            on_recording_requested=lambda rect, delay, after: asked.append(delay),
        )
        overlay.chooser.set_kind("record")

        self._drag(overlay)

        assert asked == [tokens.DELAYS[1]]
        assert not overlay.delayed.counting_down
        overlay.close()

    def test_a_drag_whose_grab_fails_goes_back_to_the_chooser(self):
        overlay = self._ready_to_drag(_FailingCaptureBackend())

        self._drag(overlay)
        self._wait_out(overlay)

        assert overlay.isVisible()
        assert overlay.selection.rect is None
        overlay.close()

    # -- nothing of the old picture is in the new one ------------------------

    def test_marks_on_the_old_picture_are_not_carried_onto_the_new_one(self):
        fresh = make_frame(image_size=(600, 600), logical_size=(600, 600))
        overlay = self._overlay(registry=BackendRegistry([_FakeCaptureBackend(fresh)]))
        overlay.ink.add(_mark())
        self._open_popover_and_set_delay(overlay)
        self._confirm_mode(overlay, self.REGION_LABEL)

        self._wait_out(overlay)

        assert overlay.ink.marks == ()
        assert not overlay.ink.can_undo
        overlay.close()

    def test_a_label_being_typed_is_not_carried_onto_the_new_one(self):
        overlay = self._overlay()
        overlay.ink.start_callout_text_entry(
            Callout(colour=QColor("red"), stroke_width=4,
                    start=QPointF(410, 210), end=QPointF(480, 280))
        )

        overlay.replace_frame(make_frame(image_size=(600, 600), logical_size=(600, 600)))

        assert overlay.ink.marks == ()
        assert overlay.ink.pending_callout is None
        assert not overlay.ink.text_editor.is_active()
        overlay.close()

    def test_a_bigger_desk_gets_a_bigger_window(self):
        overlay = self._overlay()
        screen = QRectF(QApplication.primaryScreen().geometry())
        # The desk as it is now: the one real screen, and more beside it.
        size = (round(screen.right()) + 200, round(screen.bottom()) + 100)

        overlay.replace_frame(make_frame(image_size=size, logical_size=size))

        assert (overlay.width(), overlay.height()) == size
        assert overlay.desk.monitors == [screen]
        overlay.close()

    def test_an_unchanged_desk_keeps_the_monitors_it_was_given(self):
        overlay = self._overlay()
        before = list(overlay.desk.monitors)

        overlay.replace_frame(make_frame(image_size=(600, 600), logical_size=(600, 600)))

        assert overlay.desk.monitors == before
        overlay.close()

    def test_delay_off_captures_immediately_with_no_hide_or_countdown(self):
        overlay = self._overlay()
        assert overlay.delayed.delay == tokens.DELAYS[0]  # "No delay", the default

        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        self._confirm_mode(overlay, self.WINDOW_LABEL)

        assert overlay.isVisible()
        assert overlay.delayed.countdown is None
        # Window's own immediate arming (SNX-48) still ran -- proving this
        # went through the ordinary dispatch path, not a delay that just
        # happened to finish instantly.
        assert overlay.picking.window_armed


class TestADelayPickedOnTheChooserRowDelaysTheCapture:
    """#73: the chooser row's Delay showed as set and the capture happened
    at once anyway. The overlay kept its own copy of the delay, fed only by
    the floating bar's popover, and every reader used that copy.

    These drive the row itself rather than `set_delay`, because the bug was
    that a value the row held never reached anything.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay(self, registry=None, size=(1200, 800)):
        frame = make_frame(image_size=size, logical_size=size)
        # A provider that can answer, so Window arms rather than falling
        # back to Region: it waits for a click, so the snip does not finish
        # underneath the assertions.
        overlay = OverlayWindow(
            frame,
            registry=registry,
            geometry_provider=_FakeWindowProvider(QRectF(0, 0, 100, 100)),
        )
        overlay.setGeometry(0, 0, *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    @staticmethod
    def _click(widget):
        QTest.mouseClick(
            widget, Qt.MouseButton.LeftButton,
            pos=QPoint(widget.width() // 2, widget.height() // 2),
        )

    def _pick_delay_on_the_row(self, overlay, delay):
        # Delay is a flag on the row (#66): each click advances one delay.
        for _ in tokens.DELAYS:
            if overlay.chooser.delay == delay:
                return
            self._click(overlay.chooser.row.delay_flag)
        raise AssertionError(f"the delay flag never reached {delay}")

    def _pick_mode_on_the_row(self, overlay, mode):
        self._click(overlay.chooser.row.mode_chip)
        self._click(overlay.chooser._menu._rows[mode])

    def test_picking_a_mode_hides_the_overlay_and_counts_down(self):
        overlay = self._overlay()
        self._pick_delay_on_the_row(overlay, "3s")

        self._pick_mode_on_the_row(overlay, "Window")

        assert not overlay.isVisible()
        assert overlay.delayed.countdown is not None and overlay.delayed.countdown.isVisible()
        assert overlay.delayed.countdown._label.text() == "3"

    def test_the_countdown_ends_in_a_fresh_grab(self):
        regrabbed = make_frame(image_size=(1200, 800), logical_size=(1200, 800))
        overlay = self._overlay(
            registry=BackendRegistry([_FakeCaptureBackend(regrabbed)])
        )
        self._pick_delay_on_the_row(overlay, "3s")
        self._pick_mode_on_the_row(overlay, "Window")

        for _ in range(3):
            overlay.delayed.timer.timeout.emit()
        _wait_for_the_grab(overlay)

        assert overlay.desk.frame is regrabbed
        assert overlay.isVisible()
        assert overlay.picking.window_armed, "the picked mode was lost across the wait"

    def test_the_bars_popover_shows_the_rows_delay(self):
        overlay = self._overlay()

        self._pick_delay_on_the_row(overlay, "5s")

        assert overlay.delayed.delay == "5s"
        assert overlay.menus.capture.delay == "5s"

    def test_the_row_shows_the_popovers_delay(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(100, 100, 300, 200))
        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)

        QTest.mouseClick(overlay.menus.capture._delay_row, Qt.MouseButton.LeftButton)

        assert overlay.delayed.delay == tokens.DELAYS[1]
        assert overlay.chooser.delay == tokens.DELAYS[1]

    def test_no_delay_on_the_row_still_takes_the_mode_at_once(self):
        overlay = self._overlay()

        self._pick_mode_on_the_row(overlay, "Window")

        assert overlay.isVisible()
        assert overlay.delayed.countdown is None
        assert overlay.picking.window_armed
