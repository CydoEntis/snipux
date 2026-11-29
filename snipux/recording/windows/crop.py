"""Cutting a region out of a whole-screen video frame."""

from __future__ import annotations

from PyQt6.QtCore import QRect, QRectF
from PyQt6.QtGui import QGuiApplication, QImage
from PyQt6.QtMultimedia import QVideoFrame, QVideoFrameFormat


def rect_to_screen_pixels(rect: QRectF, screen_geometry: QRectF, ratio: float) -> QRect:
    """Map `rect` (absolute logical virtual-desktop coordinates, per
    `RecordingBackend.start()`) into the pixel space of the `QVideoFrame`
    `QScreenCapture` delivers for the screen with logical geometry
    `screen_geometry` and device-pixel ratio `ratio`.

    A pure function of its arguments -- no `QScreen` touched -- so the
    crop-rect arithmetic is unit-testable without a display, the same
    reason `Frame.crop()` in capture.py stays a plain calculation. Same
    left/top/right/bottom-independently-rounded, width/height-as-difference
    pattern as `Frame.crop()` and `GnomeScreencastBackend
    ._call_screencast_area()`: an independently-rounded width/height can
    drift a pixel off the position-derived edges under fractional scaling.
    """
    local_left = rect.left() - screen_geometry.left()
    local_top = rect.top() - screen_geometry.top()

    left = round(local_left * ratio)
    top = round(local_top * ratio)
    right = round((local_left + rect.width()) * ratio)
    bottom = round((local_top + rect.height()) * ratio)

    return QRect(left, top, right - left, bottom - top)


def screen_for_rect(rect: QRectF):
    """The `QScreen` `rect` actually lies on, for a rect in absolute logical
    virtual-desktop coordinates (the space `RecordingBackend.start()` is
    documented to take).

    `QScreenCapture` captures one whole `QScreen`, so *which* screen it is
    pointed at decides both the pixels recorded and the geometry/DPR the
    crop rect must be mapped through. Those two must agree: reading the
    primary screen's geometry while capturing a different one produces a
    crop taken at the right offsets out of the wrong monitor.

    Falls back to the primary screen when `screenAt()` answers None, which
    it does for a centre landing in the dead space between two staggered
    monitors. That fallback restores the old primary-only behaviour rather
    than crashing -- wrong pixels beat no recording, and the caller has
    already committed to recording something by this point.
    """
    screen = QGuiApplication.screenAt(rect.center().toPoint())
    return screen if screen is not None else QGuiApplication.primaryScreen()


def bytes_per_pixel(pixel_format: "QVideoFrameFormat.PixelFormat") -> int:
    """Bytes per pixel for a `QVideoFrame` pixel format, via the `QImage`
    format Qt itself considers equivalent -- there is no direct
    bytes-per-pixel accessor on `QVideoFrameFormat`. Used to size the
    row-wise crop copy in `crop_frame()`.
    """
    image_format = QVideoFrameFormat.imageFormatFromPixelFormat(pixel_format)
    depth = QImage(1, 1, image_format).depth()
    if depth <= 0 or depth % 8 != 0:
        raise RuntimeError(
            f"qt-native: pixel format {pixel_format!r} isn't a whole number of "
            "bytes per pixel, can't crop it row-wise"
        )
    return depth // 8


def clamp_rect_to_frame(pixel_rect: QRect, frame_width: int, frame_height: int) -> QRect:
    """Clamp `pixel_rect` to `frame`'s actual pixel bounds.

    `rect_to_screen_pixels()`'s screen-geometry-times-device-pixel-ratio
    arithmetic is an estimate of the frame `QScreenCapture` will actually
    deliver, not a guarantee of it -- a region dragged flush against a
    screen edge, combined with device-pixel-ratio rounding (CLAUDE.md:
    "coordinates are the sharp edge here"), can round the estimate one
    pixel past the frame's real buffer. `frame.width()`/`frame.height()`
    are the one place that actually knows the true bounds, so clamping
    against them here, right before `crop_frame()` slices `src_bits` at
    the computed offsets, is what stops a one-pixel-over rect from reading
    (or writing) past the end of a row.
    """
    left = max(0, min(pixel_rect.left(), frame_width))
    top = max(0, min(pixel_rect.top(), frame_height))
    right = max(left, min(pixel_rect.left() + pixel_rect.width(), frame_width))
    bottom = max(top, min(pixel_rect.top() + pixel_rect.height(), frame_height))
    return QRect(left, top, right - left, bottom - top)


def crop_frame(frame: QVideoFrame, pixel_rect: QRect) -> QVideoFrame:
    """Return a new `QVideoFrame` covering `pixel_rect` of `frame`, copied
    row-wise in `frame`'s own native pixel format.

    The spike measured this at 1.52ms/frame, versus 5.47ms going through
    `toImage()`/`convertToFormat()` -- the difference between sustaining
    30fps and not, so this must never round-trip through `QImage`.
    `frame` is unmapped in a `finally`, mirroring CLAUDE.md's "never leave
    a QPainter open across a read of the pixmap it is painting" -- an
    unmapped-too-late or never-unmapped `QVideoFrame` is the same class of
    bug.

    `pixel_rect` is clamped to `frame`'s own `width()`/`height()` before
    any byte-slicing happens -- see `clamp_rect_to_frame()`.
    """
    pixel_rect = clamp_rect_to_frame(pixel_rect, frame.width(), frame.height())
    pixel_bytes = bytes_per_pixel(frame.surfaceFormat().pixelFormat())
    out_frame = _frame_like(frame, pixel_rect)
    if not out_frame.map(QVideoFrame.MapMode.WriteOnly):
        raise RuntimeError("qt-native: could not map cropped video frame for writing")

    if not frame.map(QVideoFrame.MapMode.ReadOnly):
        out_frame.unmap()
        raise RuntimeError("qt-native: could not map source video frame for reading")
    try:
        _copy_rows(frame, out_frame, pixel_rect, pixel_bytes)
    finally:
        frame.unmap()
        out_frame.unmap()
    return out_frame


def _frame_like(frame: QVideoFrame, pixel_rect: QRect) -> QVideoFrame:
    """An empty frame the size of `pixel_rect` that says everything `frame`
    does about itself: its rate, its colours and when it was captured."""
    source_format = frame.surfaceFormat()
    pixel_format = source_format.pixelFormat()

    # The size/pixel-format constructor copies neither the stream frame rate
    # nor the colour metadata, and the frame rate is load-bearing: the
    # encoder builds its output type from the *first* frame pushed, and
    # Media Foundation's H264 encoder refuses a type whose frame rate is 0
    # ("could not set output type (80004005)" -> "Could not initialize
    # encoder"). The recording then lands as a 0-byte file while start()
    # has already returned successfully. Carrying the source's own rate
    # here means the very first frame already describes itself correctly;
    # nothing said to the recorder after record() reaches the encoder (see
    # `RegionPipeline`). The colour fields are copied for the same
    # "describe the frame honestly" reason; QScreenCapture reports them
    # Undefined/Unknown today, so they cost nothing and stop this from
    # silently mattering if it ever reports otherwise.
    out_format = QVideoFrameFormat(pixel_rect.size(), pixel_format)
    out_format.setStreamFrameRate(source_format.streamFrameRate())
    out_format.setColorSpace(source_format.colorSpace())
    out_format.setColorRange(source_format.colorRange())
    out_format.setColorTransfer(source_format.colorTransfer())

    out_frame = QVideoFrame(out_format)
    # startTime()/endTime() are metadata accessors, not buffer accessors --
    # copying them here has no interaction with the map/unmap ordering
    # below. This is the fix for SNX-125: a freshly constructed QVideoFrame
    # defaults both to -1 (untimed), and nothing else ever
    # carried `frame`'s real capture timestamps onto the cropped copy, so
    # QMediaRecorder laid whatever it received down at its own nominal
    # spacing instead of the rate frames actually arrived at.
    out_frame.setStartTime(frame.startTime())
    out_frame.setEndTime(frame.endTime())
    return out_frame


def _copy_rows(
    frame: QVideoFrame, out_frame: QVideoFrame, pixel_rect: QRect, pixel_bytes: int
) -> None:
    """Copy `pixel_rect` of one mapped frame into another, row by row."""
    row_bytes = pixel_rect.width() * pixel_bytes
    src_stride = frame.bytesPerLine(0)
    dst_stride = out_frame.bytesPerLine(0)
    src_bits = frame.bits(0)
    src_bits.setsize(src_stride * frame.height())
    dst_bits = out_frame.bits(0)
    dst_bits.setsize(dst_stride * pixel_rect.height())

    left_offset = pixel_rect.left() * pixel_bytes
    for row in range(pixel_rect.height()):
        src_start = (pixel_rect.top() + row) * src_stride + left_offset
        dst_start = row * dst_stride
        dst_bits[dst_start : dst_start + row_bytes] = bytes(
            src_bits[src_start : src_start + row_bytes]
        )
