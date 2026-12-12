"""Cutting the focused window out of a replay: from logical virtual-desktop
coordinates to the video's own pixels."""

from PySide6.QtCore import QRect, QRectF, QSize

from snipux.replay import window_in_video


def test_a_window_on_a_monitor_at_scale_one():
    crop = window_in_video(
        QRectF(100, 50, 800, 600), QRectF(0, 0, 1920, 1080), QSize(1920, 1080)
    )

    assert crop == QRect(100, 50, 800, 600)


def test_a_monitor_to_the_right_of_another():
    # Recorded: the second monitor, from x=1920 in the virtual desktop.
    crop = window_in_video(
        QRectF(2020, 100, 400, 300), QRectF(1920, 0, 1920, 1080), QSize(1920, 1080)
    )

    assert crop == QRect(100, 100, 400, 300)


def test_a_scaled_video():
    # A 2560x1440 logical monitor recorded at 1080p: everything at 0.75.
    crop = window_in_video(
        QRectF(400, 200, 800, 600), QRectF(0, 0, 2560, 1440), QSize(1920, 1080)
    )

    assert crop == QRect(300, 150, 600, 450)


def test_fractional_scaling_lands_on_even_pixels():
    # 1.5x: a logical 1280x720 monitor is 1920x1080 in the video.
    crop = window_in_video(
        QRectF(101, 51, 301, 201), QRectF(0, 0, 1280, 720), QSize(1920, 1080)
    )

    assert crop.x() % 2 == 0 and crop.y() % 2 == 0
    assert crop.width() % 2 == 0 and crop.height() % 2 == 0
    assert abs(crop.x() - 151.5) <= 2 and abs(crop.width() - 451.5) <= 3


def test_only_the_part_that_was_recorded():
    crop = window_in_video(
        QRectF(-200, -100, 600, 400), QRectF(0, 0, 1920, 1080), QSize(1920, 1080)
    )

    assert crop == QRect(0, 0, 400, 300)


def test_a_window_on_another_monitor_is_none():
    assert window_in_video(
        QRectF(2000, 0, 400, 300), QRectF(0, 0, 1920, 1080), QSize(1920, 1080)
    ) is None


def test_a_video_of_unknown_size_is_none():
    assert window_in_video(QRectF(0, 0, 10, 10), QRectF(0, 0, 100, 100), QSize()) is None
