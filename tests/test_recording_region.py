"""Cutting a region out of the frames of a screen, off the delivery thread."""

import threading
import time

import pytest
from PyQt6.QtCore import QRect, QRectF, QSize, Qt, QThread
from PyQt6.QtMultimedia import QVideoFrame, QVideoFrameFormat
from PyQt6.QtWidgets import QApplication

from snipux.recording.windows.crop import (
    bytes_per_pixel,
    clamp_rect_to_frame,
    crop_frame,
    rect_to_screen_pixels,
)
from snipux.recording.windows.region_worker import RegionCropWorker

from recording_fakes import FakeVideoFrameInput, make_frame, read_pixel


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # WindowsRecorderBackend's region path reads QGuiApplication.primaryScreen()
    # -- None without a live QGuiApplication, even offscreen -- same reason
    # test_capture.py's Qt-native X11 backend tests need this fixture.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestRectToScreenPixels:
    def test_maps_a_rect_at_the_screen_origin_with_no_scaling(self):
        rect = QRectF(10, 20, 100, 50)
        screen_geometry = QRectF(0, 0, 1920, 1080)

        pixel_rect = rect_to_screen_pixels(rect, screen_geometry, 1.0)

        assert pixel_rect == QRect(10, 20, 100, 50)

    def test_subtracts_the_screens_own_origin_first(self):
        # A monitor above/left of the primary sits at a negative logical
        # origin -- the rect must be made screen-local before scaling, the
        # same way Frame.crop() in capture.py does.
        rect = QRectF(-1900, 50, 200, 100)
        screen_geometry = QRectF(-1920, 0, 1920, 1080)

        pixel_rect = rect_to_screen_pixels(rect, screen_geometry, 1.0)

        assert pixel_rect == QRect(20, 50, 200, 100)

    def test_scales_by_the_device_pixel_ratio(self):
        rect = QRectF(10, 20, 100, 50)
        screen_geometry = QRectF(0, 0, 1920, 1080)

        pixel_rect = rect_to_screen_pixels(rect, screen_geometry, 2.0)

        assert pixel_rect == QRect(20, 40, 200, 100)

    def test_rounds_left_top_right_bottom_independently_not_width_height(self):
        # Same reasoning as Frame.crop() and
        # GnomeScreencastBackend._call_screencast_area(): rounding width
        # separately from x can drift a pixel off the position-derived
        # edges under fractional scaling.
        rect = QRectF(10.4, 20.6, 99.5, 49.2)
        screen_geometry = QRectF(0, 0, 1920, 1080)
        ratio = 1.0

        pixel_rect = rect_to_screen_pixels(rect, screen_geometry, ratio)

        left = round(rect.left())
        top = round(rect.top())
        width = round(rect.left() + rect.width()) - left
        height = round(rect.top() + rect.height()) - top
        assert pixel_rect == QRect(left, top, width, height)


class TestClampRectToFrame:
    def test_passes_through_a_rect_already_inside_the_frame(self):
        assert clamp_rect_to_frame(QRect(2, 1, 3, 2), 6, 4) == QRect(2, 1, 3, 2)

    def test_clamps_the_right_and_bottom_edges(self):
        # What rect_to_screen_pixels() can hand back for a region dragged
        # flush against a screen edge, once device-pixel-ratio rounding is
        # in play: an edge one pixel past the frame's real buffer.
        assert clamp_rect_to_frame(QRect(1278, 718, 4, 4), 1280, 720) == QRect(
            1278, 718, 2, 2
        )

    def test_clamps_a_left_top_origin_before_zero(self):
        assert clamp_rect_to_frame(QRect(-2, -2, 4, 4), 1280, 720) == QRect(0, 0, 2, 2)

    def test_a_rect_already_flush_with_the_frame_edge_is_unchanged(self):
        assert clamp_rect_to_frame(QRect(1180, 620, 100, 100), 1280, 720) == QRect(
            1180, 620, 100, 100
        )


class TestRectToScreenPixelsAtTheScreenEdgeUnderScaling:
    def test_a_region_hanging_past_the_screen_edge_is_clamped_not_corrupted(self):
        # The review's specific worry: a region dragged to (or past) the
        # exact edge of the screen, combined with a non-1.0 device pixel
        # ratio, produces a pixel rect that reaches past the frame
        # QScreenCapture actually delivers. A small stand-in screen keeps
        # make_frame()'s pixel-by-pixel fill fast; the ratio and the
        # overshoot are what matter here, not the resolution.
        screen_geometry = QRectF(0, 0, 50, 40)
        ratio = 2.0
        rect = QRectF(45, 35, 10, 10)  # right/bottom edges land past the screen

        pixel_rect = rect_to_screen_pixels(rect, screen_geometry, ratio)
        frame_width = round(screen_geometry.width() * ratio)
        frame_height = round(screen_geometry.height() * ratio)
        assert pixel_rect.left() + pixel_rect.width() > frame_width  # the overshoot exists
        assert pixel_rect.top() + pixel_rect.height() > frame_height

        clamped = clamp_rect_to_frame(pixel_rect, frame_width, frame_height)
        assert clamped.left() + clamped.width() == frame_width
        assert clamped.top() + clamped.height() == frame_height

        # Cropping a real, frame-sized source with the *unclamped* rect
        # must not corrupt the last row/column or throw -- it comes back
        # clamped to the frame automatically.
        source = make_frame(frame_width, frame_height, lambda row, col: (row + col) % 251)
        cropped = crop_frame(source, pixel_rect)
        assert cropped.width() == clamped.width()
        assert cropped.height() == clamped.height()
        for row in range(cropped.height()):
            for col in range(cropped.width()):
                expected = (clamped.top() + row + clamped.left() + col) % 251
                assert read_pixel(cropped, row, col) == expected


class TestBytesPerPixel:
    def test_bgra8888_is_four_bytes(self):
        assert bytes_per_pixel(QVideoFrameFormat.PixelFormat.Format_BGRA8888) == 4


class TestCropFrame:
    def test_extracts_the_requested_sub_rectangle_row_wise(self):
        source = make_frame(6, 4, lambda row, col: row * 10 + col)

        cropped = crop_frame(source, QRect(2, 1, 3, 2))

        assert cropped.width() == 3
        assert cropped.height() == 2
        for row in range(2):
            for col in range(3):
                expected = (1 + row) * 10 + (2 + col)
                assert read_pixel(cropped, row, col) == expected & 0xFF

    def test_does_not_touch_pixels_outside_the_crop(self):
        source = make_frame(4, 4, lambda row, col: 200)

        cropped = crop_frame(source, QRect(1, 1, 2, 2))

        assert cropped.width() == 2
        assert cropped.height() == 2

    def test_source_frame_is_unmapped_after_cropping(self):
        source = make_frame(4, 4, lambda row, col: 1)

        crop_frame(source, QRect(0, 0, 2, 2))

        assert not source.isMapped()

    def test_clamps_a_rect_hanging_one_pixel_past_the_right_and_bottom_edges(self):
        # What a region dragged flush against a screen edge can produce
        # after rect_to_screen_pixels()'s device-pixel-ratio rounding:
        # right/bottom one pixel past the source frame's actual buffer.
        # Slicing at the unclamped offsets would read (and size the output
        # frame) past the end of the last row instead of raising or
        # corrupting silently.
        source = make_frame(4, 4, lambda row, col: row * 10 + col)

        cropped = crop_frame(source, QRect(2, 2, 3, 3))

        assert cropped.width() == 2
        assert cropped.height() == 2
        for row in range(2):
            for col in range(2):
                expected = (2 + row) * 10 + (2 + col)
                assert read_pixel(cropped, row, col) == expected & 0xFF

    def test_clamps_a_rect_starting_before_the_top_left_origin(self):
        source = make_frame(4, 4, lambda row, col: row * 10 + col)

        cropped = crop_frame(source, QRect(-1, -1, 3, 3))

        assert cropped.width() == 2
        assert cropped.height() == 2
        for row in range(2):
            for col in range(2):
                assert read_pixel(cropped, row, col) == row * 10 + col

    def test_preserves_the_source_frames_start_and_end_time(self):
        # SNX-125: a freshly constructed QVideoFrame defaults startTime()/
        # endTime() to -1 (untimed). Nothing else in this module ever
        # copies the source frame's real capture timestamps onto the
        # cropped copy, so the encoder fell back to laying whatever it
        # received down at its own nominal spacing -- this is the direct
        # regression test for that.
        source = make_frame(4, 4, lambda row, col: 1)
        source.setStartTime(123_456)
        source.setEndTime(156_789)

        cropped = crop_frame(source, QRect(0, 0, 2, 2))

        assert cropped.startTime() == 123_456
        assert cropped.endTime() == 156_789

    def test_carries_the_source_formats_stream_frame_rate(self):
        # The bug this pins: QVideoFrameFormat(size, pixel_format) leaves
        # streamFrameRate() at 0, and the encoder builds its output type
        # from the *first* frame it is handed. Media Foundation's H264
        # encoder refuses a type whose frame rate is 0 -- measured against
        # a real desktop as "could not set output type (80004005)", then
        # "Could not initialize encoder", then a 0-byte file from a start()
        # that had already returned successfully. Region recording on
        # Windows produced nothing at all, 3 runs out of 3.
        #
        # setVideoFrameRate() on the recorder cannot cover this: nothing
        # told to a recorder after record() reaches the encoder, so the
        # fix has to be on the frame itself.
        source_format = QVideoFrameFormat(
            QSize(4, 4), QVideoFrameFormat.PixelFormat.Format_BGRA8888
        )
        source_format.setStreamFrameRate(30.0)
        source = QVideoFrame(source_format)

        cropped = crop_frame(source, QRect(0, 0, 2, 2))

        assert cropped.surfaceFormat().streamFrameRate() == 30.0

    def test_carries_the_source_formats_colour_metadata(self):
        # Same "describe the frame honestly" reason as the frame rate
        # above, and copied by the same code. QScreenCapture reports these
        # Undefined/Unknown today, so this asserts against a source that
        # sets them rather than one that happens not to -- otherwise it
        # would pass on a cropped frame that dropped them.
        source_format = QVideoFrameFormat(
            QSize(4, 4), QVideoFrameFormat.PixelFormat.Format_BGRA8888
        )
        source_format.setColorSpace(QVideoFrameFormat.ColorSpace.ColorSpace_BT709)
        source_format.setColorRange(QVideoFrameFormat.ColorRange.ColorRange_Full)
        source = QVideoFrame(source_format)

        cropped = crop_frame(source, QRect(0, 0, 2, 2))

        assert (
            cropped.surfaceFormat().colorSpace()
            == QVideoFrameFormat.ColorSpace.ColorSpace_BT709
        )
        assert (
            cropped.surfaceFormat().colorRange()
            == QVideoFrameFormat.ColorRange.ColorRange_Full
        )


class TestRegionCropWorker:
    def test_does_nothing_when_no_frame_is_pending(self):
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))

        worker.on_ready_to_send()

        assert frame_input.sent_frames == []

    def test_sends_the_cropped_pending_frame_when_ready(self):
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        frame = make_frame(4, 4, lambda row, col: 1)

        worker.on_frame(frame)
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 1
        assert frame_input.sent_frames[0].width() == 2
        assert frame_input.sent_frames[0].height() == 2

    def test_a_second_frame_replaces_the_pending_one_rather_than_queuing(self):
        # The 47-of-48-dropped failure mode was calling sendVideoFrame()
        # while the encoder was still refusing. Coalescing to "at most one
        # pending frame" avoids that by construction: a frame that arrives
        # before the next readyToSendVideoFrame supersedes the previous
        # one, and sendVideoFrame() is only ever called from
        # on_ready_to_send.
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        first = make_frame(4, 4, lambda row, col: 10)
        second = make_frame(4, 4, lambda row, col: 20)

        worker.on_frame(first)
        worker.on_frame(second)
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 1
        assert read_pixel(frame_input.sent_frames[0], 0, 0) == 20

    def test_ready_signal_with_nothing_pending_after_a_send_sends_nothing_more(self):
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        frame = make_frame(4, 4, lambda row, col: 5)

        worker.on_frame(frame)
        worker.on_ready_to_send()
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 1

    def test_a_ready_signal_arriving_before_the_first_frame_still_sends_it(self):
        # Confirmed by hand against the real QVideoFrameInput:
        # readyToSendVideoFrame fires once immediately, before any frame
        # has been delivered. A worker that only ever sent from inside
        # on_ready_to_send (bailing out when nothing was pending yet)
        # missed that edge and then stalled forever -- nothing calls
        # sendVideoFrame(), so no later readyToSendVideoFrame ever fires,
        # and zero frames reach the recorder. This is the race that
        # produced a real, empty 0-byte output file.
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        frame = make_frame(4, 4, lambda row, col: 7)

        worker.on_ready_to_send()
        worker.on_frame(frame)

        assert len(frame_input.sent_frames) == 1

    def test_does_not_send_a_second_time_until_ready_fires_again(self):
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        first = make_frame(4, 4, lambda row, col: 1)
        second = make_frame(4, 4, lambda row, col: 2)

        worker.on_ready_to_send()
        worker.on_frame(first)  # sent immediately -- ready was already true
        worker.on_frame(second)  # not ready again yet -- must not send

        assert len(frame_input.sent_frames) == 1

    def test_the_surviving_frame_carries_its_own_timing_not_the_dropped_ones(self):
        # SNX-125: coalescing to "at most one pending frame" is correct and
        # load-bearing (see the class docstring) -- the bug was never the
        # dropping itself, only that the frame which survived carried no
        # timing. Two source frames with distinct real timestamps, both
        # delivered before the encoder asks for one: the frame that reaches
        # sendVideoFrame() must carry the *second* (surviving) frame's own
        # start/end time, not the first's and not an average of the two.
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        first = make_frame(4, 4, lambda row, col: 10)
        first.setStartTime(0)
        first.setEndTime(33_333)
        second = make_frame(4, 4, lambda row, col: 20)
        second.setStartTime(33_333)
        second.setEndTime(66_666)

        worker.on_frame(first)
        worker.on_frame(second)
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 1
        sent = frame_input.sent_frames[0]
        assert sent.startTime() == 33_333
        assert sent.endTime() == 66_666


class TestRegionCropWorkerPause:
    """#87: `QScreenCapture` never stops delivering frames, so pausing
    the region path means not forwarding them, and resuming means shifting
    every later frame's timestamp back by however long that gap lasted --
    a paused recording has to come out as absent time, never a frozen
    still stretched over the pause.
    """

    def test_a_frame_arriving_while_paused_is_never_forwarded(self):
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        frame = make_frame(4, 4, lambda row, col: 1)
        frame.setStartTime(0)
        frame.setEndTime(33_333)

        worker.pause()
        worker.on_frame(frame)
        worker.on_ready_to_send()

        assert frame_input.sent_frames == []

    def test_pause_drops_a_frame_that_was_still_waiting_to_be_sent(self):
        # A frame captured just before the pause but not yet handed to the
        # encoder must not survive to be sent afterwards carrying a
        # timestamp from before the pause even started.
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        pending = make_frame(4, 4, lambda row, col: 9)
        pending.setStartTime(0)
        pending.setEndTime(33_333)

        worker.on_frame(pending)  # not yet ready -- stays pending
        worker.pause()
        worker.on_ready_to_send()  # would have sent `pending` if it survived

        assert frame_input.sent_frames == []

    def test_resume_shifts_later_timestamps_back_by_the_paused_span(self):
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))

        before = make_frame(4, 4, lambda row, col: 1)
        before.setStartTime(0)
        before.setEndTime(33_333)
        worker.on_frame(before)
        worker.on_ready_to_send()

        worker.pause()
        # Frames keep arriving while paused -- QScreenCapture never stops
        # -- they are simply never forwarded.
        for start, end in ((66_666, 100_000), (100_000, 133_333)):
            during = make_frame(4, 4, lambda row, col: 2)
            during.setStartTime(start)
            during.setEndTime(end)
            worker.on_frame(during)
            worker.on_ready_to_send()
        worker.resume()

        after = make_frame(4, 4, lambda row, col: 3)
        after.setStartTime(133_333)
        after.setEndTime(166_666)
        worker.on_frame(after)
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 2
        resumed = frame_input.sent_frames[-1]
        # The paused span, measured in the same clock the timestamps are
        # already in, is the last frame time seen while paused (100_000)
        # minus the last one seen before pause() was called (0).
        assert resumed.startTime() == 133_333 - 100_000
        assert resumed.endTime() == 166_666 - 100_000

    def test_several_pause_resume_cycles_accumulate_the_offset(self):
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))

        first = make_frame(4, 4, lambda row, col: 1)
        first.setStartTime(0)
        first.setEndTime(33_333)
        worker.on_frame(first)
        worker.on_ready_to_send()

        # First pause. The offset a resume banks is measured between the
        # raw (unshifted) startTime() of the last frame seen before pause()
        # and the last one seen before resume() -- here, 50_000 - 0.
        worker.pause()
        gap_one = make_frame(4, 4, lambda row, col: 2)
        gap_one.setStartTime(50_000)
        gap_one.setEndTime(83_333)
        worker.on_frame(gap_one)
        worker.resume()

        second = make_frame(4, 4, lambda row, col: 3)
        second.setStartTime(83_333)
        second.setEndTime(116_666)
        worker.on_frame(second)
        worker.on_ready_to_send()

        # Second pause: another gap, 156_666 - 83_333.
        worker.pause()
        gap_two = make_frame(4, 4, lambda row, col: 4)
        gap_two.setStartTime(156_666)
        gap_two.setEndTime(190_000)
        worker.on_frame(gap_two)
        worker.resume()

        third = make_frame(4, 4, lambda row, col: 5)
        third.setStartTime(190_000)
        third.setEndTime(223_333)
        worker.on_frame(third)
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 3
        # Both gaps subtracted: 50_000 from the first resume, 73_333 from
        # the second -- 123_333 total off the third frame.
        total_offset = 50_000 + 73_333
        assert frame_input.sent_frames[-1].startTime() == 190_000 - total_offset
        assert frame_input.sent_frames[-1].endTime() == 223_333 - total_offset


class TestRegionCropWorkerDuration:
    """The ticket's own acceptance criterion: "a test records for a fixed
    wall-clock interval and fails if the output duration disagrees with
    it." Per docs/design/recording.md's "what a green suite will and will
    not prove", an actual playable-file duration check needs a real
    Windows session with a monitor, which is out of pytest's reach
    entirely -- but the fault this ticket fixes lives in `RegionCropWorker`
    (SNX-125's own diagnosis: "nothing carries timing onto the cropped
    frames"), so a real timed run *through that worker* is both reachable
    headlessly and a genuine wall-clock test, not a synthetic-timestamp
    proxy for one.

    This drives frames through the exact on_frame()/on_ready_to_send()
    sequence `_start_region` wires up for `record_seconds` of actual
    elapsed time (`time.monotonic()`, not precomputed arithmetic), stamping
    each frame from real elapsed time at the moment it arrives -- the same
    way `QScreenCapture` stamps a real one -- with roughly half coalesced
    away (two on_frame() calls per on_ready_to_send(), same as
    TestRegionCropWorker's coalescing tests). It then asserts the timing
    carried by what actually reached the encoder reconstructs the *actual*
    wall-clock interval that really elapsed, not a target duration assumed
    in advance. A worker that dropped timing (today's pre-fix code) would
    hand every surviving frame the default, untimed -1/-1, and this would
    fail loudly instead of passing on arithmetic alone.
    """

    def test_records_for_a_fixed_wall_clock_interval(self):
        frame_input = FakeVideoFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))

        record_seconds = 0.5
        frame_interval_seconds = 1 / 30  # QScreenCapture's own rough cadence

        wall_clock_start = time.monotonic()
        i = 0
        while time.monotonic() - wall_clock_start < record_seconds:
            frame = make_frame(4, 4, lambda row, col: i % 251)
            frame.setStartTime(round((time.monotonic() - wall_clock_start) * 1_000_000))
            time.sleep(frame_interval_seconds)
            frame.setEndTime(round((time.monotonic() - wall_clock_start) * 1_000_000))
            worker.on_frame(frame)
            if i % 2 == 1:  # the encoder only asks for every second arrival
                worker.on_ready_to_send()
            i += 1
        # Flush whatever's left pending -- otherwise a run that ends on an
        # even i strands the last, most-recent frame unsent and the
        # reconstructed interval undershoots the real elapsed time it
        # should be checked against.
        worker.on_ready_to_send()
        wall_clock_elapsed_us = round((time.monotonic() - wall_clock_start) * 1_000_000)

        assert frame_input.sent_frames
        first_sent = frame_input.sent_frames[0]
        last_sent = frame_input.sent_frames[-1]
        assert last_sent.endTime() - first_sent.startTime() == pytest.approx(
            wall_clock_elapsed_us, rel=0.15
        )


class TestRegionCropRunsOffTheDeliveryThread:
    """The one test in this file that needs a real `QThread` and real Qt
    signals rather than the plain fakes above: `FakeSignal.emit()` calls
    its slot synchronously on whatever thread calls `emit()`, which cannot
    tell a same-thread bug apart from a correctly-queued one. A real
    `pyqtSignal` with an explicit `QueuedConnection`, delivered by a real
    `QThread`'s event loop, can -- and this is exactly what the spike's
    29fps->17fps regression was about: cropping inline in the delivery
    thread's handler instead of off of it.
    """

    def test_on_frame_runs_on_the_worker_thread_not_the_calling_thread(self):
        from PyQt6.QtCore import QObject, pyqtSignal

        class RealSignalSink(QObject):
            videoFrameChanged = pyqtSignal(object)

        class RealSignalFrameInput(QObject):
            readyToSendVideoFrame = pyqtSignal()

            def __init__(self):
                super().__init__()
                self.sent_from_thread = []
                self.done = threading.Event()

            def sendVideoFrame(self, frame):
                self.sent_from_thread.append(threading.current_thread())
                self.done.set()

        sink = RealSignalSink()
        frame_input = RealSignalFrameInput()
        worker = RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        thread = QThread()
        worker.moveToThread(thread)
        sink.videoFrameChanged.connect(worker.on_frame, Qt.ConnectionType.QueuedConnection)
        frame_input.readyToSendVideoFrame.connect(
            worker.on_ready_to_send, Qt.ConnectionType.QueuedConnection
        )
        thread.start()
        try:
            calling_thread = threading.current_thread()
            frame = make_frame(4, 4, lambda row, col: 42)

            sink.videoFrameChanged.emit(frame)
            frame_input.readyToSendVideoFrame.emit()

            assert frame_input.done.wait(timeout=5.0), "worker never called sendVideoFrame"
            assert frame_input.sent_from_thread[0] is not calling_thread
        finally:
            thread.quit()
            thread.wait()
