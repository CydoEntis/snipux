"""The eyedropper, and the chrome that gives way to a tool."""

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import snipux.output as output_module
from snipux.config.colour import load_recent_colours
from snipux.capture import Frame
from snipux.design import tokens
from snipux.overlay import OverlayWindow, loupe, monitors

from overlay_support import (
    BASE_COLOR,
    _close_stray_toplevel_windows,
    _send_move,
    make_frame,
    qapp,
)


class TestEyedropperTool:
    """The eyedropper: `color_at` reads a pixel straight from `Frame.image`
    -- never a `grab()`/repaint of this widget, and never a logical point
    used as an image index directly, which is the coordinate-space bug a
    fractionally-scaled monitor (GNOME's common 1.5x) would otherwise hide.
    `pick_color_at` is `OverlayWindow.copy()`'s own shape -- clipboard, then
    toast -- but for one pixel's hex instead of the whole selection's image,
    and (per the ticket's "it creates no mark") never touches `ink.store`.
    """

    MARKER = QColor(0, 255, 0)

    def _overlay(self, selection=QRect(0, 0, 200, 200)):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(selection)
        return overlay

    def test_color_at_reads_the_frames_own_pixel_at_1x_scaling(self):
        overlay = self._overlay()
        overlay.desk.frame.image.setPixelColor(40, 60, self.MARKER)

        assert overlay.eyedropper.color_at(QPointF(40, 60)) == self.MARKER

    def test_color_at_reads_the_correct_image_pixel_under_1_5x_scaling(self):
        # Image is 1.5x logical size -- GNOME's common fractional-scaling
        # case, and the one a naive "point used as an image index" bug
        # would misread: image-pixel (150, 150) is logical (100, 100) here,
        # not image-pixel (100, 100).
        image = QImage(300, 300, QImage.Format.Format_RGB32)
        image.fill(BASE_COLOR)
        image.setPixelColor(150, 150, self.MARKER)
        frame = Frame(image=image, logical_origin=QPointF(0, 0), logical_size=QSizeF(200, 200))
        overlay = OverlayWindow(frame)
        overlay.set_selection(QRect(0, 0, 200, 200))

        assert overlay.eyedropper.color_at(QPointF(100, 100)) == self.MARKER
        # The bug this guards against: image-pixel (100, 100) -- what a
        # naive "point used as an image index" read would return instead --
        # is still the base colour, never the marker.
        assert image.pixelColor(100, 100) == BASE_COLOR

    def test_click_copies_the_hex_to_the_clipboard_lowercase(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            output_module, "copy_text_to_clipboard", lambda text: calls.append(text)
        )
        overlay = self._overlay()
        overlay.desk.frame.image.fill(QColor(0x3B, 0x82, 0xF6))  # the ticket's own #3b82f6
        overlay.eyedropper.set_active(True)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))

        assert calls == ["#3b82f6"]

    def test_click_with_eyedropper_inactive_copies_nothing(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            output_module, "copy_text_to_clipboard", lambda text: calls.append(text)
        )
        overlay = self._overlay()
        # set_eyedropper_active is never called: default state is inactive.

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))

        assert calls == []

    def test_it_takes_one_click_and_hands_back(self, monkeypatch):
        monkeypatch.setattr(output_module, "copy_text_to_clipboard", lambda text: None)
        overlay = self._overlay()
        overlay.bar.select_tool("pen")
        overlay.eyedropper.start()

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))

        assert overlay.eyedropper.active is False
        assert overlay.bar.active_tool == "pen"

    def test_the_colour_it_takes_becomes_the_ink_and_is_offered_again(self, monkeypatch):
        monkeypatch.setattr(output_module, "copy_text_to_clipboard", lambda text: None)
        overlay = self._overlay()
        overlay.bar.select_tool("pen")
        overlay.eyedropper.start()
        picked = overlay.eyedropper.color_at(QPointF(50, 50)).name()

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))

        assert overlay.tools.styles.of("pen").colour == picked
        assert load_recent_colours() == [picked]

    def test_a_click_adds_nothing_to_the_undo_stack_or_marks(self, monkeypatch):
        monkeypatch.setattr(output_module, "copy_text_to_clipboard", lambda text: None)
        overlay = self._overlay()
        overlay.eyedropper.set_active(True)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))

        assert overlay.ink.marks == ()
        assert overlay.ink.can_undo is False

    def test_pick_color_at_never_calls_add_mark(self, monkeypatch):
        # Belt and suspenders on top of the undo-stack check above: nothing
        # here goes through the one path every real mark is added by.
        monkeypatch.setattr(output_module, "copy_text_to_clipboard", lambda text: None)
        calls = []
        overlay = self._overlay()
        monkeypatch.setattr(overlay.ink, "add", lambda mark: calls.append(mark))

        overlay.eyedropper.pick_at(QPointF(50, 50))

        assert calls == []

    def test_cursor_is_the_eyedropper_over_the_selection_while_it_is_active(self):
        overlay = self._overlay(selection=QRect(50, 50, 100, 80))
        overlay.eyedropper.set_active(True)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        QTest.mouseMove(overlay, QPoint(100, 90))  # deep inside the selection

        # The eyedropper glyph is a bitmap cursor, not one of Qt's shapes.
        assert overlay.cursor().shape() == Qt.CursorShape.BitmapCursor


class TestTheColourPickerIsATool:
    def _overlay(self):
        _close_stray_toplevel_windows()
        frame = make_frame(image_size=(800, 800), logical_size=(800, 800))
        overlay = OverlayWindow(frame, monitor_geometries=[QRectF(0, 0, 800, 800)])
        overlay.setGeometry(0, 0, 800, 800)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_dragging_an_area_shows_no_magnifier(self, monkeypatch):
        overlay = self._overlay()
        magnified = []
        monkeypatch.setattr(loupe, "magnified", lambda *args: magnified.append(args))

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
        QTest.mouseMove(overlay, QPoint(400, 300))
        overlay.grab()
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(400, 300))

        assert magnified == []

    def test_its_button_arms_it_and_a_second_press_puts_it_down(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(100, 100, 400, 300))

        overlay.bar.dropper_button.click()
        assert overlay.eyedropper.active

        overlay.bar.dropper_button.click()
        assert not overlay.eyedropper.active


class TestEyedropperLoupeClearsTheChrome:
    """#106: the loupe and its hex chip open in the first corner around the
    pointer that clears the showing chrome and stays on the pointer's own
    monitor. All rects here are window-local logical, compared as rects --
    never sampled pixels.
    """

    MONITOR = QRectF(0, 0, 800, 800)

    def _overlay(self, monitors=None, size=(800, 800), selection=None):
        _close_stray_toplevel_windows()
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame, monitor_geometries=monitors or [self.MONITOR])
        overlay.setGeometry(0, 0, *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(selection or QRect(100, 100, 600, 400))
        overlay.eyedropper.set_active(True)
        assert overlay.bar.isVisible()
        return overlay

    def _rects(self, overlay, cursor):
        return overlay.eyedropper.rects(QPointF(cursor))

    def test_just_above_the_bar_the_loupe_and_chip_clear_it(self):
        overlay = self._overlay()
        bar = QRectF(overlay.bar.geometry())
        cursor = QPointF(bar.left() + 30, overlay.selection.rect.bottom() - 4)

        box, readout = self._rects(overlay, cursor)

        assert not box.intersects(bar)
        assert not readout.intersects(bar)
        assert self.MONITOR.contains(box) and self.MONITOR.contains(readout)

    def test_the_default_corner_is_still_below_right(self):
        overlay = self._overlay()
        cursor = QPointF(200, 150)

        box, readout = self._rects(overlay, cursor)

        assert box.topLeft() == cursor + loupe.LOUPE_OFFSET
        assert readout.top() == box.bottom() + loupe.READOUT_GAP
        assert readout.left() == box.left()

    def test_near_the_monitors_right_edge_it_flips_left(self):
        overlay = self._overlay(selection=QRect(100, 100, 690, 300))
        cursor = QPointF(780, 150)

        box, readout = self._rects(overlay, cursor)

        assert box.right() == cursor.x() - loupe.LOUPE_OFFSET.x()
        assert box.top() > cursor.y()
        assert self.MONITOR.contains(readout)

    def test_near_the_monitors_bottom_it_flips_above_with_the_chip_on_top(self):
        overlay = self._overlay(selection=QRect(100, 450, 300, 345))
        cursor = QPointF(200, 790)

        box, readout = self._rects(overlay, cursor)

        assert box.bottom() == cursor.y() - loupe.LOUPE_OFFSET.y()
        assert readout.bottom() == box.top() - loupe.READOUT_GAP
        assert self.MONITOR.contains(box) and self.MONITOR.contains(readout)

    def test_on_a_two_monitor_desk_it_stays_on_the_pointers_monitor(self):
        left, right = QRectF(0, 0, 800, 800), QRectF(800, 0, 800, 800)
        overlay = self._overlay(
            monitors=[left, right], size=(1600, 800), selection=QRect(100, 100, 1400, 300)
        )
        # The window runs on past the bezel, so a window clamp would let the
        # box hang across it. Only the monitor keeps it on the left one.
        cursor = QPointF(790, 150)

        box, readout = self._rects(overlay, cursor)

        assert left.contains(box)
        assert left.contains(readout)

    def test_with_no_clear_corner_it_goes_above_left_inside_the_monitor(self, monkeypatch):
        overlay = self._overlay()
        monkeypatch.setattr(overlay.fade, "rects_to_keep_clear", lambda: [QRectF(self.MONITOR)])
        cursor = QPointF(60, 60)

        box, _readout = self._rects(overlay, cursor)

        assert self.MONITOR.contains(box)
        assert box.topLeft() == QPointF(0, 0)

    def test_an_open_style_popup_is_kept_clear_too(self):
        overlay = self._overlay()
        overlay.bar.select_tool("pen")
        overlay.tools.toggle_style()
        popup = QRectF(overlay.tools.popup.geometry())
        assert overlay.tools.popup.isVisible()
        cursor = QPointF(popup.left() + 10, popup.top() - 30)

        box, readout = self._rects(overlay, cursor)

        assert not box.intersects(popup)
        assert not readout.intersects(popup)


class TestChromeFadesWhileAToolWorksUnderIt:
    """The rail fades to `WORKING_OPACITY` while a tool is
    working under them, come back when it stops or the pointer reaches
    them, and never reach an export either way.
    """

    SIZE = (800, 800)

    def _overlay(self):
        # The selection is the whole monitor, so the bar sits inside it and
        # a tool can work right up against it.
        _close_stray_toplevel_windows()
        frame = make_frame(image_size=self.SIZE, logical_size=self.SIZE)
        overlay = OverlayWindow(frame, monitor_geometries=[QRectF(0, 0, *self.SIZE)])
        overlay.setGeometry(0, 0, *self.SIZE)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(overlay.rect())
        assert overlay.bar.isVisible()
        return overlay

    def _just_above(self, widget) -> QPoint:
        geometry = widget.geometry()
        return QPoint(geometry.center().x(), geometry.top() - 4)

    def test_the_eyedropper_reading_beside_the_bar_fades_it(self):
        overlay = self._overlay()
        overlay.eyedropper.set_active(True)

        _send_move(overlay, self._just_above(overlay.bar))

        assert overlay.fade.is_faded(overlay.bar)
        effect = overlay.bar.graphicsEffect()
        assert effect.opacity() == tokens.BarMetric.WORKING_OPACITY

    def test_moving_away_brings_the_bar_back(self):
        overlay = self._overlay()
        overlay.eyedropper.set_active(True)
        _send_move(overlay, self._just_above(overlay.bar))

        _send_move(overlay, QPoint(100, 100))

        assert not overlay.fade.is_faded(overlay.bar)
        assert overlay.bar.graphicsEffect() is None

    def test_disarming_the_eyedropper_brings_the_bar_back(self):
        overlay = self._overlay()
        overlay.eyedropper.set_active(True)
        _send_move(overlay, self._just_above(overlay.bar))

        overlay.eyedropper.set_active(False)

        assert not overlay.fade.is_faded(overlay.bar)

    def test_a_hover_elsewhere_leaves_the_bar_alone(self):
        overlay = self._overlay()
        overlay.eyedropper.set_active(True)

        _send_move(overlay, QPoint(100, 100))

        assert not overlay.fade.is_faded(overlay.bar)

    def test_no_tool_means_no_fade(self):
        overlay = self._overlay()

        _send_move(overlay, self._just_above(overlay.bar))

        assert not overlay.fade.is_faded(overlay.bar)

    def test_reaching_the_bar_brings_it_back_so_it_can_be_clicked(self):
        overlay = self._overlay()
        overlay.eyedropper.set_active(True)
        _send_move(overlay, self._just_above(overlay.bar))
        assert overlay.fade.is_faded(overlay.bar)

        QApplication.sendEvent(overlay.bar, QEvent(QEvent.Type.Enter))

        assert not overlay.fade.is_faded(overlay.bar)

    def test_a_stroke_passing_under_the_bar_fades_it_until_release(self):
        overlay = self._overlay()
        overlay.bar.select_tool("pen")
        bar = overlay.bar.geometry()
        start = QPoint(bar.center().x(), bar.top() - 120)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
        _send_move(overlay, start + QPoint(0, 40), Qt.MouseButton.LeftButton)
        assert not overlay.fade.is_faded(overlay.bar)
        _send_move(overlay, bar.center(), Qt.MouseButton.LeftButton)
        assert overlay.fade.is_faded(overlay.bar)

        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=bar.center())

        assert not overlay.fade.is_faded(overlay.bar)
        assert len(overlay.ink.marks) == 1

    def test_a_pick_under_the_bar_reads_the_frame_not_the_bar(self, monkeypatch):
        overlay = self._overlay()
        overlay.eyedropper.set_active(True)
        under = QPointF(overlay.bar.geometry().center())
        marker = QColor(0x12, 0x34, 0x56)
        scale_x, scale_y = overlay.desk.frame_scale(overlay.rect())
        overlay.desk.frame.image.setPixelColor(
            int(under.x() * scale_x), int(under.y() * scale_y), marker
        )
        calls = []
        monkeypatch.setattr(output_module, "copy_text_to_clipboard", calls.append)

        overlay.eyedropper.pick_at(under)

        assert calls == ["#123456"]

    def test_the_export_holds_no_chrome_faded_or_not(self):
        overlay = self._overlay()
        overlay.eyedropper.set_active(True)
        bar = overlay.bar.geometry()
        scale_x, scale_y = overlay.desk.frame_scale(overlay.rect())

        def bar_pixels(image):
            return {
                image.pixel(int(x * scale_x), int(y * scale_y))
                for x in range(bar.left(), bar.right(), 7)
                for y in range(bar.top(), bar.bottom(), 5)
            }

        assert bar_pixels(overlay.delivery.rendered_image()) == {BASE_COLOR}
        _send_move(overlay, self._just_above(overlay.bar))
        assert overlay.fade.is_faded(overlay.bar)
        assert bar_pixels(overlay.delivery.rendered_image()) == {BASE_COLOR}
