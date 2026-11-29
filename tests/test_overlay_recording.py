"""A recording, from its region being chosen."""

import pytest
from PyQt6.QtCore import QPoint, QRect, QRectF, Qt
from PyQt6.QtTest import QTest

import snipux.output as output_module
from snipux.design import tokens
from snipux.overlay import OverlayWindow

from overlay_support import _close_stray_toplevel_windows, _send_move, make_frame, qapp


class TestCommitToRecord:
    """SNX-122 AC: on the record side of the chooser, `commit_selection`
    hands the rect off to `on_recording_requested` (absolute coordinates,
    None for Full screen) rather than running any of the stills-only
    `outcome` handling right below it.

    It used to close the overlay here too. It no longer does: the
    handoff's ready stage is the one place a recording can still be
    reframed, and the handles that reframe it are this window's, so the
    window stays up with the stills bar suppressed until `app.py` starts
    the backend. See `commit_selection`'s record branch.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self, monkeypatch):
        _close_stray_toplevel_windows()
        # The stills/record side is not remembered at all, so a
        # `set_kind("record")` below reaches nothing outside this overlay.

    def _overlay(
        self,
        on_recording_requested=None,
        logical_origin=(0, 0),
        monitor_geometries=None,
        size=(600, 600),
        on_recording_reframed=None,
    ):
        frame = make_frame(
            image_size=size, logical_size=size, logical_origin=logical_origin
        )
        overlay = OverlayWindow(
            frame,
            monitor_geometries=monitor_geometries,
            on_recording_requested=on_recording_requested,
            on_recording_reframed=on_recording_reframed,
        )
        overlay.chooser.set_kind("record")
        overlay.setGeometry(0, 0, *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def _drag(self, overlay, start, end):
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(overlay, QPoint((start.x() + end.x()) // 2, (start.y() + end.y()) // 2))
        QTest.mouseMove(overlay, end)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)

    def test_a_region_drag_hands_off_the_absolute_rect_and_stays_up(self):
        requests = []
        overlay = self._overlay(on_recording_requested=lambda rect, delay, after: requests.append((rect, delay, after)))

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert len(requests) == 1
        rect, delay, after = requests[0]
        assert rect == QRectF(100, 100, 300, 250)
        assert delay == tokens.DELAYS[0]  # "No delay", the default
        assert after == tokens.RECORD_AFTER_DEFAULT  # "instant", the chooser's own default
        # Still up, and armed: the region has to stay reframeable until
        # recording actually starts, and the stills bar has no business
        # being on a recording.
        assert overlay.isVisible()
        assert overlay.recording.armed is True
        assert overlay.bar.isHidden() is True

    def test_a_region_drag_on_a_monitor_left_of_and_above_the_primary_translates_the_rect(self):
        # The case a naive `abs()` on `logical_origin` gets wrong: this
        # monitor's origin is negative on both axes, so the absolute rect
        # must be a real translate, not a mirror.
        requests = []
        overlay = self._overlay(
            on_recording_requested=lambda rect, delay, after: requests.append((rect, delay, after)),
            logical_origin=(-500, -300),
            monitor_geometries=[
                QRectF(-500, -300, 600, 600),
                QRectF(100, -300, 800, 600),
            ],
        )

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert len(requests) == 1
        rect, _delay, _after = requests[0]
        assert rect == QRectF(-400, -200, 300, 250)

    def test_full_screen_hands_off_the_monitor_rather_than_every_monitor(self):
        # This asserted the opposite until it was run on a real
        # three-monitor desktop. Handing over None makes the backend record
        # the whole *virtual* desktop -- one 6400x1440 file of all three --
        # while the identical row on the stills side captures one display,
        # and the chooser promises "Grabs this monitor the moment you
        # choose it". `picking._select_full_screen` has already picked the display
        # under the cursor, so Full screen is a region like any other here.
        requests = []
        overlay = self._overlay(on_recording_requested=lambda rect, delay, after: requests.append((rect, delay, after)))

        overlay.chooser.set_mode("Full screen")

        assert len(requests) == 1
        rect, _delay, _after = requests[0]
        assert rect is not None
        assert rect == overlay.absolute_selection()

    def test_the_dimension_chip_drops_the_mark_count_for_a_recording(self):
        # "793 x 458 - 0 marks" over a region about to be filmed counts a
        # feature that does not apply to it: there is no annotate-in-place
        # for a video.
        overlay = self._overlay(on_recording_requested=lambda rect, delay, after: None)
        # Inside the frame this overlay was built on: a selection cannot
        # run past what was photographed.
        overlay.set_selection(QRectF(10, 10, 493, 458))

        size, marks = overlay.chips.dimension_texts()

        assert size == "493 × 458"
        assert marks == ""

        # And the chip shrinks to fit: reserving the middot's width would
        # pad the chip out around a separator with nothing on the far side
        # of it, which reads as a truncated label.
        record_width = overlay.chips.dimension_rect().width()
        overlay.chooser.set_kind("stills")
        stills_width = overlay.chips.dimension_rect().width()
        assert record_width < stills_width

    def test_the_stills_side_still_counts_its_marks(self):
        frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        overlay = OverlayWindow(frame)
        overlay.setGeometry(0, 0, 600, 600)
        overlay.set_selection(QRectF(10, 10, 793, 458))

        _size, marks = overlay.chips.dimension_texts()

        assert marks == "0 marks"

    def test_full_screen_arms_like_any_other_region(self):
        # It is a monitor-sized selection now, not a special case, so it
        # gets the same handles as a dragged one -- which is what makes
        # "full screen, but a bit narrower" reachable without starting the
        # snip again.
        overlay = self._overlay(on_recording_requested=lambda rect, delay, after: None)

        overlay.chooser.set_mode("Full screen")

        assert overlay.isVisible()
        assert overlay.recording.armed is True

    def test_the_armed_region_can_still_be_reframed(self):
        # The whole reason the window stays up. `absolute_selection()` is
        # what app.py reads when recording actually starts, so a rect
        # changed here is the rect that gets filmed -- otherwise the ready
        # stage's handles would be a lie.
        overlay = self._overlay(on_recording_requested=lambda rect, delay, after: None)
        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))
        assert overlay.absolute_selection() == QRectF(100, 100, 300, 250)

        overlay.set_selection(QRectF(120, 130, 200, 180))

        assert overlay.absolute_selection() == QRectF(120, 130, 200, 180)

    def test_reframing_the_armed_region_reports_it_so_the_bar_can_follow(self):
        # Absolute coordinates, like `on_recording_requested`: the bar is a
        # window of its own and places itself on the desktop, not in here.
        reframed = []
        overlay = self._overlay(
            on_recording_requested=lambda rect, delay, after: None,
            logical_origin=(-600, 0),
            on_recording_reframed=reframed.append,
        )
        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))
        assert reframed == []  # arming is `on_recording_requested`'s to say

        overlay.set_selection(QRect(120, 130, 200, 180))

        assert reframed == [QRectF(-480, 130, 200, 180)]

    def test_a_selection_that_is_not_armed_for_recording_reports_nothing(self):
        reframed = []
        overlay = self._overlay(on_recording_reframed=reframed.append)
        overlay.chooser.set_kind("stills")

        overlay.set_selection(QRect(120, 130, 200, 180))

        assert reframed == []

    def test_the_armed_delay_reaches_the_callback_unchanged(self):
        # This ticket doesn't own the timer that counts the delay down --
        # app.py does -- so the assertion is "the right value reaches the
        # callback", not "N seconds elapse".
        requests = []
        overlay = self._overlay(on_recording_requested=lambda rect, delay, after: requests.append((rect, delay, after)))
        overlay.delayed.set_delay(tokens.DELAYS[1])  # "3s"

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert requests[0][1] == tokens.DELAYS[1]

    def test_a_delay_picked_on_the_chooser_row_reaches_the_callback(self):
        # #73: the row is where a recording's delay is chosen -- there is no
        # floating bar on the record side to pick one from -- and its value
        # used to stop at the row.
        requests = []
        overlay = self._overlay(
            on_recording_requested=lambda rect, delay, after: requests.append(delay)
        )
        overlay.chooser.set_delay(tokens.DELAYS[1])

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert requests == [tokens.DELAYS[1]]

    @pytest.mark.parametrize("after", ["instant", "save"])
    def test_the_chosen_after_reaches_the_callback_as_a_third_argument(self, after):
        # SNX-124 ticket 9: app.py's `recording.on_requested` needs to know
        # which of record's "then" vocabulary was picked so it can land or
        # copy the finished file accordingly -- this is the handoff half of
        # that, `outcome` (== `self._chooser.after`) passed through, not
        # dropped on the floor the way it used to be.
        requests = []
        overlay = self._overlay(
            on_recording_requested=lambda rect, delay, after: requests.append(after)
        )
        overlay.chooser.set_after(after)

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert requests == [after]

    @pytest.mark.parametrize("after", ["instant", "save"])
    def test_arms_regardless_of_after(self, after):
        # `outcome`/`after` decide what app.py does with the file once it
        # is real; they play no part in what this window does, which is
        # stay up and reframeable either way.
        overlay = self._overlay(on_recording_requested=lambda rect, delay, after: None)
        overlay.chooser.set_after(after)

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert overlay.isVisible()
        assert overlay.recording.armed is True

    def test_stills_kind_never_calls_the_recording_callback(self):
        # Kind defaults to "stills" -- proving the branch added for
        # SNX-122 is truly gated on it, not just usually not reached.
        requests = []
        frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        overlay = OverlayWindow(
            frame, on_recording_requested=lambda rect, delay, after: requests.append((rect, delay, after))
        )
        overlay.chooser.set_after("edit")  # stays open; nothing else to assert on
        overlay.setGeometry(0, 0, 600, 600)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        self._drag(overlay, QPoint(100, 100), QPoint(400, 350))

        assert requests == []


class TestARefusedRecordingLeavesTheOverlayUsable:
    """`app.py` can refuse a recording -- no recorder on this machine, or
    one already running -- and says why. The overlay had already marked
    itself armed by then, which hides the toolbar and the chooser both: the
    user was left looking at a selection with nothing to act on it."""

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay_after_a_record_drag(self, answer):
        frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        overlay = OverlayWindow(
            frame, on_recording_requested=lambda rect, delay, after: answer
        )
        overlay.chooser.set_kind("record")
        overlay.setGeometry(0, 0, 600, 600)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(100, 200))
        _send_move(overlay, QPoint(400, 450), Qt.MouseButton.LeftButton)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(400, 450))
        return overlay

    def test_a_refusal_leaves_it_unarmed_with_the_chooser_back(self):
        overlay = self._overlay_after_a_record_drag(False)

        assert overlay.recording.armed is False
        assert overlay.selection.rect == QRect(100, 200, 300, 250)
        assert overlay.chooser.tab.isVisible()

    def test_escape_then_steps_back_to_the_chooser_row(self):
        overlay = self._overlay_after_a_record_drag(False)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.selection.rect is None
        assert overlay.isVisible()
        assert overlay.chooser.row.isVisible()

    def test_an_accepted_recording_is_armed_with_the_chooser_away(self):
        overlay = self._overlay_after_a_record_drag(True)

        assert overlay.recording.armed is True
        assert not overlay.chooser.tab.isVisible()
        assert not overlay.chooser.row.isVisible()


class TestSwitchingToRecordOverASelection:
    """The chooser's row reopens over a selection, and its stills/record
    switch is on it. Flipping to Record there used to do nothing useful:
    the stills toolbar stayed, nothing was armed, and Enter took a
    screenshot of the region a recording had just been asked for."""

    SELECTION = QRect(100, 200, 300, 250)

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay_with_the_row_reopened(self, answer=None, logical_origin=(0, 0)):
        requests = []

        def on_recording_requested(rect, delay, after):
            requests.append(rect)
            return answer

        frame = make_frame(
            image_size=(600, 600), logical_size=(600, 600), logical_origin=logical_origin
        )
        overlay = OverlayWindow(frame, on_recording_requested=on_recording_requested)
        overlay.setGeometry(0, 0, 600, 600)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(self.SELECTION)
        assert overlay.bar.isVisible()
        QTest.keyClick(overlay, Qt.Key.Key_Space)
        assert overlay.chooser.phase == "choosing"
        return overlay, requests

    def test_it_arms_a_recording_of_the_selection(self):
        overlay, requests = self._overlay_with_the_row_reopened(logical_origin=(-600, 40))

        overlay.chooser.set_kind("record")

        # Absolute: the selection moved by the frame's origin.
        assert requests == [QRectF(-500, 240, 300, 250)]
        assert overlay.recording.armed is True
        assert overlay.selection.rect == self.SELECTION

    def test_the_stills_toolbar_goes(self):
        overlay, _requests = self._overlay_with_the_row_reopened()

        overlay.chooser.set_kind("record")

        assert not overlay.bar.isVisible()
        assert not overlay.tool_hint.strip.isVisible()

    def test_enter_then_starts_the_recording_and_takes_no_screenshot(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        started = []
        overlay, _requests = self._overlay_with_the_row_reopened()
        overlay.recording.on_start = lambda: started.append(True)
        overlay.chooser.set_kind("record")

        QTest.keyClick(overlay, Qt.Key.Key_Return)

        assert started == [True]
        assert copied == []
        assert overlay.isVisible()

    def test_enter_after_a_refusal_asks_again_and_takes_no_screenshot(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay, requests = self._overlay_with_the_row_reopened(answer=False)
        overlay.chooser.set_kind("record")
        assert overlay.recording.armed is False

        QTest.keyClick(overlay, Qt.Key.Key_Return)

        assert len(requests) == 2
        assert copied == []
        assert overlay.isVisible()

    def test_ctrl_c_after_a_refusal_takes_no_screenshot(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay, requests = self._overlay_with_the_row_reopened(answer=False)
        overlay.chooser.set_kind("record")
        assert overlay.recording.armed is False

        QTest.keyClick(overlay, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)

        assert copied == []
        assert len(requests) == 1
        assert overlay.isVisible()

    def test_ctrl_c_while_a_recording_is_armed_takes_no_screenshot(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        overlay, _requests = self._overlay_with_the_row_reopened(answer=True)
        overlay.chooser.set_kind("record")
        assert overlay.recording.armed is True

        QTest.keyClick(overlay, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)

        assert copied == []
        assert overlay.isVisible()

    def test_switching_back_to_stills_after_a_refusal_restores_the_toolbar(self):
        overlay, _requests = self._overlay_with_the_row_reopened(answer=False)
        overlay.chooser.set_kind("record")
        assert not overlay.bar.isVisible()

        overlay.chooser.set_kind("stills")

        assert overlay.bar.isVisible()

    def test_with_nothing_selected_it_arms_nothing(self):
        overlay, requests = self._overlay_with_the_row_reopened()
        overlay.set_selection(None)

        overlay.chooser.set_kind("record")

        assert requests == []
        assert overlay.recording.armed is False
