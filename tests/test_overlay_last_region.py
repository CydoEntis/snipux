"""Last region."""

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtTest import QTest

import snipux.output as output_module
from snipux import setup_desktop
from snipux.design import tokens
from snipux.shapes import Arrow, Pen
from snipux.overlay import OverlayWindow, monitors

from overlay_support import (
    STAGGERED,
    _close_stray_toplevel_windows,
    _send_move,
    make_frame,
    qapp,
)


class TestReuseLastRegionPreselectsIt:
    """Last region: the rectangle the last snip came from, as a mode (#66).

    It was a toggle on the row meaning "open on the last region". It is a
    row of the mode menu now, and choosing it both takes that rectangle and
    is what the next snip opens on: the same stored `reuse_last_region`
    preference, written by the pick where the toggle used to write it.
    Opening on it still only offers the rectangle, committing nothing.

    Coordinates are the sharp edge here, per CLAUDE.md -- the rectangle is
    stored absolute and used window-local, and these frames deliberately
    have a non-zero origin so a missing translate cannot pass.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    # Two 1920x1080 monitors with the second mounted to the *left* of the
    # primary, so absolute x runs from -1920. A local-for-absolute mix-up
    # is a whole monitor's error.
    LEFT = QRectF(-1920, 0, 1920, 1080)
    PRIMARY = QRectF(0, 0, 1920, 1080)
    MONITORS = [PRIMARY, LEFT]
    ORIGIN = (-1920, 0)

    def _overlay(self, monitors=None, origin=None, size=(3840, 1080)) -> OverlayWindow:
        origin = self.ORIGIN if origin is None else origin
        frame = make_frame(image_size=size, logical_size=size, logical_origin=origin)
        overlay = OverlayWindow(
            frame, monitor_geometries=list(self.MONITORS if monitors is None else monitors)
        )
        overlay.setGeometry(round(origin[0]), round(origin[1]), *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    # -- remembering -----------------------------------------------------

    def test_a_finished_snip_is_what_gets_remembered(self):
        overlay = self._overlay()
        # Window-local (200, 300) is absolute (-1720, 300), on the left monitor.
        overlay.set_selection(QRect(200, 300, 640, 480))

        overlay.delivery.copy()

        assert setup_desktop.load_last_region() == (-1720, 300, 640, 480)

    def test_an_abandoned_selection_is_not_remembered(self):
        # Why this is recorded at `delivery._report` and not at
        # `commit_selection`: a rectangle dragged, reconsidered and
        # cancelled is not what anyone means by "the last region".
        overlay = self._overlay()
        overlay.set_selection(QRect(200, 300, 640, 480))

        overlay.close()

        assert setup_desktop.load_last_region() is None

    # -- the mode --------------------------------------------------------

    @staticmethod
    def _pick(overlay, mode):
        QTest.mouseClick(overlay.chooser.row.area, Qt.MouseButton.LeftButton)
        QTest.mouseClick(overlay.chooser.menu.rows[mode], Qt.MouseButton.LeftButton)

    def _offer(self, overlay):
        """Last region's row in the dropdown, whose overlay has to outlive
        the call."""
        self._offering = overlay
        overlay.chooser.row.area.click()
        return overlay.chooser.menu.rows[tokens.LAST_REGION_MODE]

    def test_its_row_offers_the_dimensions_it_restores(self):
        setup_desktop.save_last_region((-1720, 300, 640, 480))

        row = self._offer(self._overlay())

        assert row.isEnabled() and "640 × 480" in row.key

    def test_with_nothing_captured_yet_it_is_greyed_with_the_reason(self):
        row = self._offer(self._overlay())

        assert (row.isEnabled(), row.key) == (False, tokens.LAST_REGION_NONE)

    def test_a_rectangle_off_these_monitors_greys_it_with_that_reason(self):
        setup_desktop.save_last_region((-1720, 300, 640, 480))

        overlay = self._overlay(
            monitors=[QRectF(self.PRIMARY)], origin=(0, 0), size=(1920, 1080)
        )

        row = self._offer(overlay)
        assert (row.isEnabled(), row.key) == (False, tokens.LAST_REGION_OFF_DESK)

    def test_choosing_it_frames_the_previous_capture(self):
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        overlay = self._overlay()

        self._pick(overlay, tokens.LAST_REGION_MODE)

        # Absolute (-1720, 300) is window-local (200, 300) here.
        assert overlay.selection.rect == QRect(200, 300, 640, 480)
        # Chosen, so taken -- not the offer the overlay makes as it opens.
        assert overlay.selection.recalled is False
        assert overlay.chooser.phase == "collapsed"

    def test_shift_r_frames_it_too(self):
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_R, Qt.KeyboardModifier.ShiftModifier)

        assert overlay.selection.rect == QRect(200, 300, 640, 480)

    def test_choosing_it_with_instant_finishes_on_it(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda: False)
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        overlay = self._overlay()
        overlay.chooser.set_after("instant")

        self._pick(overlay, tokens.LAST_REGION_MODE)

        assert len(copied) == 1
        assert not overlay.isVisible()

    def test_choosing_it_is_what_the_next_snip_opens_on(self):
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        self._pick(self._overlay(), tokens.LAST_REGION_MODE)

        assert setup_desktop.load_reuse_last_region() is True
        second = self._overlay()
        assert second.chooser.mode == tokens.LAST_REGION_MODE
        assert second.selection.rect == QRect(200, 300, 640, 480)

    def test_choosing_another_mode_is_what_turns_that_off(self):
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)
        overlay = self._overlay()

        # Opened on the region, so the row is a tab: Space brings it back.
        QTest.keyClick(overlay, Qt.Key.Key_Space)
        self._pick(overlay, "Region")

        assert setup_desktop.load_reuse_last_region() is False

    def test_the_stored_preference_is_still_what_it_opens_on(self):
        # Nobody who had the toggle on loses their rectangle to the change.
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)

        overlay = self._overlay()

        assert overlay.chooser.mode == tokens.LAST_REGION_MODE
        assert overlay.chooser.reuse_last_region is True

    def test_the_preference_is_off_unless_asked_for(self):
        # Pre-selecting an area the user did not ask for this time changes
        # what the first frame of a snip means, so it is never a default.
        setup_desktop.save_last_region((-1720, 300, 640, 480))

        assert self._overlay().selection.rect is None

    def test_with_it_on_the_overlay_opens_on_the_last_rectangle(self):
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)

        overlay = self._overlay()

        # Absolute (-1720, 300) is window-local (200, 300) here.
        assert overlay.selection.rect == QRect(200, 300, 640, 480)

    def test_it_needs_no_trip_through_the_mode_menu(self):
        # Opening on it is the offer the toggle used to make: nothing is
        # picked and nothing is clicked.
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)

        overlay = self._overlay()

        assert overlay.chooser.mode == tokens.LAST_REGION_MODE
        assert overlay.selection.recalled is True
        # Under the rule rather than among the capture modes, which the
        # bar's own mode popover lists.
        assert tokens.LAST_REGION_MODE not in [m[0] for m in tokens.CAPTURE_MODES]

    def test_the_toolbar_is_up_on_the_rectangles_own_monitor(self):
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)

        overlay = self._overlay()

        assert overlay.bar.isVisible()
        bar = QRectF(overlay.bar.geometry()).translated(QPointF(*self.ORIGIN))
        assert self.LEFT.contains(bar), f"bar at {bar}"

    def test_nothing_is_captured_merely_by_opening(self):
        # A pre-selection is not a commit. `instant` finishes the snip the
        # moment a selection is *committed*, and an overlay that opened
        # must not have finished anything.
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)
        reported = []
        frame = make_frame(
            image_size=(3840, 1080), logical_size=(3840, 1080), logical_origin=self.ORIGIN
        )
        overlay = OverlayWindow(
            frame,
            monitor_geometries=list(self.MONITORS),
            on_captured=lambda image, path: reported.append(path),
        )
        overlay.chooser.set_after("instant")
        overlay.setGeometry(-1920, 0, 3840, 1080)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        assert reported == []
        assert overlay.isVisible()

    def test_dragging_a_new_box_replaces_the_recalled_one(self):
        # "Still draggable" is the half that keeps the preference from
        # becoming a mode you have to remember to turn off: a press
        # outside the selection starts a fresh one, exactly as it does for
        # any other selection.
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)
        overlay = self._overlay()

        start_at, end_at = QPoint(2400, 100), QPoint(2900, 500)
        QTest.mousePress(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start_at
        )
        QTest.mouseMove(overlay, end_at)
        QTest.mouseRelease(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end_at
        )

        assert overlay.selection.rect == QRect(2400, 100, 500, 400)

    @staticmethod
    def _drag(overlay, start, end):
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
        _send_move(overlay, end, Qt.MouseButton.LeftButton)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)

    def test_it_opens_ready_to_draw(self):
        # Reported as "if u do last region, u cant just use tools, it makes
        # u reselect the region".
        setup_desktop.save_last_region((-1900, 20, 1900, 1040))
        setup_desktop.save_reuse_last_region(True)
        overlay = self._overlay()
        assert overlay.bar.active_tool == "pen"

        self._drag(overlay, QPoint(400, 300), QPoint(900, 700))

        assert overlay.selection.rect == QRect(20, 20, 1900, 1040)
        assert [type(mark) for mark in overlay.ink.marks] == [Pen]
        assert overlay.selection.recalled is False

    def test_with_no_opening_tool_a_press_inside_it_reframes(self, monkeypatch):
        setup_desktop.save_last_region((-1900, 20, 1900, 1040))
        setup_desktop.save_reuse_last_region(True)
        monkeypatch.setattr(setup_desktop, "load_opening_tool", lambda: tokens.OPENING_TOOL_NONE)
        overlay = self._overlay()
        assert overlay.bar.active_tool is None

        self._drag(overlay, QPoint(400, 300), QPoint(900, 700))

        assert overlay.selection.rect == QRect(400, 300, 500, 400)
        assert overlay.ink.marks == ()

    def test_on_the_record_side_a_press_inside_it_reframes(self):
        setup_desktop.save_last_region((-1900, 20, 1900, 1040))
        setup_desktop.save_reuse_last_region(True)
        overlay = self._overlay()
        overlay.chooser.set_kind("record")

        self._drag(overlay, QPoint(400, 300), QPoint(900, 700))

        assert overlay.selection.rect == QRect(400, 300, 500, 400)
        assert overlay.ink.marks == ()

    def test_one_covering_the_monitor_can_still_be_replaced(self):
        # It leaves nowhere outside it to press.
        setup_desktop.save_last_region((-1900, 20, 1900, 1040))
        setup_desktop.save_reuse_last_region(True)
        overlay = self._overlay()

        QTest.keyClick(overlay, Qt.Key.Key_Space)
        self._pick(overlay, "Region")
        assert overlay.selection.rect is None
        self._drag(overlay, QPoint(400, 300), QPoint(900, 700))

        assert overlay.selection.rect == QRect(400, 300, 500, 400)
        assert overlay.ink.marks == ()

    def test_its_toolbar_is_up_with_instant_too(self):
        # No release is coming to finish it, so without the bar there was
        # nothing to press.
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)
        setup_desktop.save_after_capture("instant")
        overlay = self._overlay()
        assert overlay.outcome == "instant"

        overlay.bar.select_tool("arrow")
        self._drag(overlay, QPoint(300, 400), QPoint(400, 500))

        assert overlay.bar.isVisible()
        assert [type(mark) for mark in overlay.ink.marks] == [Arrow]

    def test_with_instant_a_new_drag_still_hides_it(self, monkeypatch):
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", lambda image: None)
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)
        setup_desktop.save_after_capture("instant")
        overlay = self._overlay()

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(2400, 100))
        _send_move(overlay, QPoint(2900, 500), Qt.MouseButton.LeftButton)

        assert not overlay.bar.isVisible()

    def test_the_pen_still_arms_for_a_region_the_user_draws(self):
        # The latch must not be spent by the recalled selection, or
        # reframing would cost the default tool.
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)
        overlay = self._overlay()

        start_at, end_at = QPoint(2400, 100), QPoint(2900, 500)
        QTest.mousePress(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start_at
        )
        QTest.mouseMove(overlay, end_at)
        QTest.mouseRelease(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end_at
        )

        assert overlay.bar.active_tool == "pen"

    def test_picking_a_tool_adopts_the_recalled_region(self):
        # Reaching for a tool means the framing is accepted, so presses
        # inside it draw from then on -- which is the point of picking one.
        setup_desktop.save_last_region((-1900, 20, 1900, 1040))
        setup_desktop.save_reuse_last_region(True)
        overlay = self._overlay()

        overlay.bar.select_tool("pen")
        QTest.mousePress(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            QPoint(400, 300),
        )
        QTest.mouseMove(overlay, QPoint(600, 500))
        QTest.mouseRelease(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            QPoint(600, 500),
        )

        assert overlay.selection.rect == QRect(20, 20, 1900, 1040), "reframed instead of drawing"
        assert len(overlay.ink.marks) == 1

    def test_resizing_a_recalled_region_adopts_it_too(self):
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)
        overlay = self._overlay()

        # Press the bottom-right corner handle of the recalled rectangle.
        corner = QPoint(200 + 640, 300 + 480)
        QTest.mousePress(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, corner
        )
        QTest.mouseMove(overlay, QPoint(corner.x() + 60, corner.y() + 40))
        QTest.mouseRelease(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            QPoint(corner.x() + 60, corner.y() + 40),
        )

        assert overlay.selection.recalled is False
        assert overlay.selection.rect != QRect(200, 300, 640, 480)

    def test_a_recalled_region_arms_no_recording_when_the_side_is_flipped(self):
        # Committing is what arms a recording, and arming one as a side
        # effect of opening the overlay -- or of reaching for the record
        # side afterwards -- is not something anyone asked for. Every
        # overlay opens on stills now (bars/divergences.md 25), so this is
        # the only way the recalled rectangle and the record side meet.
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)
        overlay = self._overlay()

        overlay.chooser.set_kind("record")

        assert overlay.selection.rect == QRect(200, 300, 640, 480)
        assert overlay.recording.armed is False

    # -- recalling onto a desktop that has changed -----------------------

    def test_nothing_remembered_yet_leaves_an_ordinary_empty_overlay(self):
        setup_desktop.save_reuse_last_region(True)

        assert self._overlay().selection.rect is None

    def test_a_rectangle_reaching_past_a_shrunken_desktop_is_clipped(self):
        # Remembered on the two-monitor desk, recalled with the left
        # monitor unplugged. The frame is the only source of pixels there
        # is, so the part that no longer exists is cut off rather than
        # cropped from nothing.
        setup_desktop.save_last_region((-200, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)

        overlay = self._overlay(
            monitors=[QRectF(self.PRIMARY)], origin=(0, 0), size=(1920, 1080)
        )

        assert overlay.selection.rect == QRect(0, 300, 440, 480)

    def test_a_rectangle_on_a_monitor_that_is_gone_is_discarded(self):
        setup_desktop.save_last_region((-1720, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)

        overlay = self._overlay(
            monitors=[QRectF(self.PRIMARY)], origin=(0, 0), size=(1920, 1080)
        )

        assert overlay.selection.rect is None

    def test_a_rectangle_surviving_only_in_a_gap_is_discarded(self):
        # The frame's span is the *union* of the monitors, and a staggered
        # desk leaves gaps inside that union which no display shows. A
        # rectangle surviving only there would crop black pixels.
        setup_desktop.save_last_region((300, 20, 200, 100))
        setup_desktop.save_reuse_last_region(True)

        overlay = self._overlay(
            monitors=list(STAGGERED), origin=(0, 0), size=(6400, 1440)
        )

        assert overlay.selection.rect is None
