"""The divider between the picture and the timeline, and the picture fitted
to whatever room it leaves.

Positions on the canvas are its logical pixels; positions on the picture,
and every mark's, are the video's own pixels. The checks below go from one
to the other at more than one fit and more than one split.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from player_support import (
    _drag_to,
    _mark,
    _picture,
    _recording,
    qapp,  # noqa: F401 - a fixture
    windows,  # noqa: F401 - a fixture
)

from snipux import setup_desktop
from snipux.config import store
from snipux.player.canvas import paint
from snipux.player.timeline.divider import DIVIDER_H
from snipux.player.timeline.panel import ROWS_MIN_H
from snipux.player.timeline.split import PICTURE_MIN_H
from snipux.shapes import CloseUp


def _open(windows, tmp_path, size=(262, 204), window_size=(1100, 760), rows=3):
    window = windows(_recording(tmp_path, "clip.mp4"))
    # An empty file: what it says of that would put the tools away.
    window.playback.player.errorOccurred.disconnect()
    window.resize(*window_size)
    window.show()
    window.state.duration = window.state.end = 10.0
    window.canvas.set_frame(_picture(width=size[0], height=size[1]))
    # Rows for three sounds, so that there is something to scroll.
    window.rail.geo.track_rows = rows
    window.rail._fit_height()
    _settle()
    return window


def _drag_divider(window, down: int) -> None:
    divider = window.split.divider
    middle = divider.rect().center()
    start = divider.mapToGlobal(middle)
    QTest.mousePress(divider, Qt.MouseButton.LeftButton, pos=middle)
    end = QPointF(start.x(), start.y() + down)
    divider.mouseMoveEvent(QMouseEvent(
        QMouseEvent.Type.MouseMove, QPointF(middle), QPointF(middle), end,
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
    ))
    divider.mouseReleaseEvent(QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease, QPointF(middle), QPointF(middle), end,
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
    ))
    _settle()


def _settle() -> None:
    """A layout asked for in one pass of the event loop is done in the next."""
    for _ in range(3):
        QApplication.processEvents()


class TestTheDivider:
    def test_it_is_between_the_picture_and_the_timeline(self, windows, tmp_path):
        window = _open(windows, tmp_path)
        divider, canvas, panel = window.split.divider, window.canvas, window.panel

        assert canvas.geometry().bottom() < divider.y() < panel.y()
        assert divider.height() == DIVIDER_H
        assert divider.cursor().shape() == Qt.CursorShape.SplitVCursor

    def test_every_row_shows_at_first(self, windows, tmp_path):
        window = _open(windows, tmp_path)

        assert window.panel.rows.height() == window.panel.rows_height > ROWS_MIN_H

    def test_dragging_it_down_gives_the_picture_the_room(self, windows, tmp_path):
        window = _open(windows, tmp_path)
        before_canvas, before_zoom = window.canvas.height(), window.canvas.zoom

        _drag_divider(window, 60)

        assert window.panel.rows.height() == window.panel.rows_height - 60
        assert window.canvas.height() == before_canvas + 60
        assert window.canvas.zoom > before_zoom
        assert window.overlays.zoom_badge.zoom == window.canvas.zoom

    def test_the_video_and_effects_rows_always_show(self, windows, tmp_path):
        window = _open(windows, tmp_path)

        _drag_divider(window, 2000)

        assert window.panel.rows.height() == ROWS_MIN_H
        assert window.transport.isVisible()

    def test_the_picture_keeps_its_least_height(self, windows, tmp_path):
        window = _open(windows, tmp_path, window_size=(1100, 640), rows=9)

        _drag_divider(window, -2000)

        assert window.canvas.height() >= PICTURE_MIN_H
        assert window.panel.rows.height() < window.panel.rows_height

    def test_where_it_was_left_is_remembered(self, windows, tmp_path):
        window = _open(windows, tmp_path)
        _drag_divider(window, 50)
        left = window.panel.rows.height()

        assert setup_desktop.load_editor_timeline_height() == left
        again = _open(windows, tmp_path)
        assert again.panel.rows.height() == left

    def test_a_double_click_shows_every_row_again(self, windows, tmp_path):
        window = _open(windows, tmp_path)
        _drag_divider(window, 50)

        QTest.mouseDClick(window.split.divider, Qt.MouseButton.LeftButton)
        QApplication.processEvents()

        assert window.panel.rows.height() == window.panel.rows_height
        assert setup_desktop.load_editor_timeline_height() is None

    def test_dragged_back_to_every_row_it_follows_the_rows_again(self, windows, tmp_path):
        window = _open(windows, tmp_path)
        _drag_divider(window, 50)

        _drag_divider(window, -50)
        window.rail.geo.track_rows = 4
        window.rail._fit_height()
        QApplication.processEvents()

        assert window.split.chosen is None
        assert window.panel.rows.height() == window.panel.rows_height

    def test_it_paints_as_a_line_and_a_grip(self, windows, tmp_path):
        window = _open(windows, tmp_path)
        divider = window.split.divider
        # The grab is in device pixels, which a scaled screen makes more of.
        image = divider.grab().toImage()
        middle = image.width() // 2

        def lightest(x):
            return max(image.pixelColor(x, y).lightness() for y in range(image.height()))

        assert lightest(middle) > lightest(4)


def test_junk_in_the_config_is_every_row():
    for junk in (True, -4, 0, "tall", 3.5, [120]):
        store.write("editor_timeline_height", junk)
        assert setup_desktop.load_editor_timeline_height() is None


@pytest.mark.parametrize("size", [(262, 204), (908, 618)])
@pytest.mark.parametrize("down", [0, 90])
class TestWhatIsOnThePictureStaysOnIt:
    """At the fit the window opens on, and with the divider moved."""

    def _window(self, windows, tmp_path, size, down):
        window = _open(windows, tmp_path, size=size)
        if down:
            _drag_divider(window, down)
        return window

    def test_a_mark_drawn_lands_on_the_videos_own_pixels(self, windows, tmp_path, size, down):
        window = self._window(windows, tmp_path, size, down)
        canvas = window.canvas
        window._show_drawing(True)
        window._bar.select_tool("rect")
        start, end = (canvas.to_widget(QPointF(*p)) for p in ((10, 10), (60, 40)))

        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start.toPoint())
        canvas.mouseMoveEvent(_drag_to(end))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end.toPoint())

        (mark,) = window._store.marks
        slack = 1.5 / canvas.scale() + 1
        assert (mark.start - QPointF(10, 10)).manhattanLength() < slack
        assert (mark.end - QPointF(60, 40)).manhattanLength() < slack

    def test_the_picture_is_where_its_corners_map_to(self, windows, tmp_path, size, down):
        window = self._window(windows, tmp_path, size, down)
        canvas = window.canvas
        rect = canvas.picture_rect()

        assert canvas.to_widget(QPointF(0, 0)) == rect.topLeft()
        assert canvas.to_widget(QPointF(*size)).x() == pytest.approx(rect.right())
        assert canvas.to_widget(QPointF(*size)).y() == pytest.approx(rect.bottom())
        assert rect.top() >= 0 and rect.bottom() <= canvas.height()

    def test_a_crop_handle_drags_to_the_pixel_under_the_pointer(
        self, windows, tmp_path, size, down
    ):
        window = self._window(windows, tmp_path, size, down)
        canvas = window.canvas
        window.crop_mode.begin()
        handle = canvas.to_widget(QPointF(0, 0))
        target = canvas.to_widget(QPointF(20, 30))

        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=handle.toPoint())
        canvas.mouseMoveEvent(_drag_to(target))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=target.toPoint())

        box = canvas.crop.box
        slack = 1 / canvas.scale() + 2
        assert abs(box.left() - 20) < slack and abs(box.top() - 30) < slack

    def test_a_close_up_is_framed_where_it_is_on_the_picture(
        self, windows, tmp_path, size, down, monkeypatch
    ):
        window = self._window(windows, tmp_path, size, down)
        canvas = window.canvas
        framed = []
        monkeypatch.setattr(paint, "close_ups", lambda painter, rects: framed.extend(rects))
        window._store.add(_mark(CloseUp, start=(20, 10), end=(120, 70), span=(0.0, 5.0)))

        canvas.grab()

        rect, scale = canvas.picture_rect(), canvas.scale()
        (frame,) = framed
        assert frame.left() == pytest.approx(rect.left() + 20 * scale)
        assert frame.top() == pytest.approx(rect.top() + 10 * scale)
        assert frame.width() == pytest.approx(100 * scale)
