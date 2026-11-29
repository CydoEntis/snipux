"""The worker that crops frames off the thread they are delivered on."""

from __future__ import annotations

from PyQt6.QtCore import QObject, QRect
from PyQt6.QtMultimedia import QVideoFrame, QVideoFrameInput

from .crop import crop_frame


class RegionCropWorker(QObject):
    """Crops and forwards frames off the frame-delivery thread.

    Lives on its own `QThread` (see `WindowsRecorderBackend._start_region`)
    -- the spike measured cropping and sending inline in the
    `QVideoSink.videoFrameChanged` handler halving throughput, 29fps to
    17fps. `on_frame` and `on_ready_to_send` are connected to
    `videoFrameChanged`/`readyToSendVideoFrame` with an explicit
    `Qt.ConnectionType.QueuedConnection`, so both run on this worker's
    thread regardless of which thread emits the signal.

    Holds at most one pending frame: an arriving frame *replaces* whatever
    is already pending rather than queuing behind it, since the goal is a
    smooth 30fps *output*, not encoding every captured frame at whatever
    rate the encoder can chew through. `sendVideoFrame()` is only ever
    called once `readyToSendVideoFrame` has actually fired -- never
    speculatively -- which is what respects `QVideoFrameInput`'s
    backpressure: the spike's own failure mode, calling `sendVideoFrame()`
    while the encoder was still busy, dropped 47 of 48 frames.

    Tracks readiness explicitly (`_ready`) rather than sending only from
    inside `on_ready_to_send`, confirmed necessary by hand:
    `readyToSendVideoFrame` is edge-triggered and, in practice, fires once
    immediately on construction -- *before* the first frame has arrived.
    A version that only ever sent from `on_ready_to_send` (checking for a
    pending frame and giving up if there wasn't one yet) missed that first
    edge, found no frame waiting, and then waited forever: nothing calls
    `sendVideoFrame()`, so no further `readyToSendVideoFrame` ever fires,
    and zero frames ever reach the recorder -- a real, reproduced stall,
    not a hypothetical one. Recording readiness and consuming it from
    *both* `on_frame` and `on_ready_to_send` (whichever of the two events
    happens second triggers the send) fixes that regardless of which
    order they arrive in, while still never sending unless `_ready` says
    the encoder actually asked for a frame.

    Coalescing to at most one pending frame stays correct now that
    `crop_frame()` carries real timing (SNX-125): a frame dropped here
    simply leaves a bigger, honest gap between its surviving neighbours'
    `startTime()`s, rather than the silently-wrong nominal spacing the
    encoder used to fabricate for whatever it received. Don't mistake this
    coalescing itself for that bug -- the bug was the missing timing on the
    frames that *did* survive, not the dropping.

    `pause()`/`resume()` (#87) are how the region path answers
    `RecordingBackend.can_pause`: `QScreenCapture` never stops delivering
    frames, so pausing here means simply not forwarding them, and resuming
    means shifting every later frame's timestamp back by however long that
    gap lasted -- `on_frame` is what actually applies the running total,
    `_pause_offset_us`, so a pause never shows up as a frozen still, only
    as absent time. Both touch nothing but this object's own Python
    attributes, never a Qt Multimedia call (`sendVideoFrame`, the one call
    on this object that genuinely needs to run on `_worker_thread`, is
    never reached from either) -- so calling them directly from
    `WindowsRecorderBackend.pause()`/`resume()` on the UI thread, while
    `on_frame` runs on the worker thread, is safe under the GIL the same
    way `stop()`'s direct `disconnect()` call already is; the only thing a
    genuinely unlucky interleaving could do is place the pause boundary one
    frame early or late.
    """

    def __init__(self, frame_input: QVideoFrameInput, pixel_rect: QRect):
        super().__init__()
        self._frame_input = frame_input
        self._pixel_rect = pixel_rect
        self._pending: QVideoFrame | None = None
        self._ready = False
        self._paused = False
        # The most recent frame's own startTime() -- the clock pause()/
        # resume() measure the paused span in, since it is the one clock
        # `crop_frame()`'s output timestamps are already expressed in.
        # -1 means "no frame has arrived yet".
        self._last_frame_time = -1
        self._pause_started_at = -1
        self._pause_offset_us = 0

    def on_frame(self, frame: QVideoFrame) -> None:
        if frame.startTime() >= 0:
            self._last_frame_time = frame.startTime()
        if self._paused:
            return
        if self._pause_offset_us:
            frame.setStartTime(frame.startTime() - self._pause_offset_us)
            end_time = frame.endTime()
            if end_time >= 0:
                frame.setEndTime(end_time - self._pause_offset_us)
        self._pending = frame
        if self._ready:
            self._send_pending()

    def pause(self) -> None:
        """Stop forwarding frames to the encoder. Any frame already
        pending is dropped rather than carried across the gap -- letting
        it survive to be sent after `resume()` would apply this pause's
        offset to a timestamp captured before the pause even began.
        """
        self._paused = True
        self._pending = None
        self._pause_started_at = self._last_frame_time

    def resume(self) -> None:
        """The counterpart to `pause()`: fold how long that span lasted
        into `_pause_offset_us`, which `on_frame` subtracts from every
        later frame's timestamp.
        """
        if self._pause_started_at >= 0 and self._last_frame_time >= 0:
            self._pause_offset_us += max(
                0, self._last_frame_time - self._pause_started_at
            )
        self._pause_started_at = -1
        self._paused = False

    def on_ready_to_send(self) -> None:
        self._ready = True
        if self._pending is not None:
            self._send_pending()

    def _send_pending(self) -> None:
        frame, self._pending = self._pending, None
        self._ready = False
        self._frame_input.sendVideoFrame(crop_frame(frame, self._pixel_rect))
