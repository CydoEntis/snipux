"""Where a window is in a replay's own pixels, to cut it out at save time."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize


def window_in_video(
    window_logical: QRectF, recorded_logical: QRectF, video_px: QSize
) -> QRect | None:
    """`window_logical` and `recorded_logical` are absolute logical
    virtual-desktop coordinates; the answer is in the video's pixels, which
    cover `recorded_logical` whatever its scale. The part of the window that
    was recorded, with even sides and corner, since an encoder wants them;
    None where none of it was, or nothing is known of the video's size."""
    if recorded_logical.isEmpty() or not video_px.isValid() or video_px.isEmpty():
        return None
    shown = window_logical.intersected(recorded_logical)
    if shown.isEmpty():
        return None
    scale_x = video_px.width() / recorded_logical.width()
    scale_y = video_px.height() / recorded_logical.height()
    left = _even_down((shown.left() - recorded_logical.left()) * scale_x)
    top = _even_down((shown.top() - recorded_logical.top()) * scale_y)
    right = min(_even_down((shown.right() - recorded_logical.left()) * scale_x), video_px.width())
    bottom = min(
        _even_down((shown.bottom() - recorded_logical.top()) * scale_y), video_px.height()
    )
    if right - left < 2 or bottom - top < 2:
        return None
    return QRect(left, top, right - left, bottom - top)


def _even_down(value: float) -> int:
    whole = int(round(value))
    return whole - whole % 2
