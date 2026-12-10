"""Moving the selection by its edge."""

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtTest import QTest

from snipux.overlay import OverlayWindow

from overlay_support import make_frame, qapp


def _overlay(**kwargs):
    frame = make_frame(image_size=(600, 500), logical_size=(600, 500))
    overlay = OverlayWindow(frame, **kwargs)
    overlay.set_selection(QRect(100, 100, 300, 200))
    return overlay


def _drag(overlay, start, end):
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(overlay, end)
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)


# On the top edge, clear of the corner and the middle handle; and just
# outside the left one.
@pytest.mark.parametrize("on_edge", [QPoint(170, 100), QPoint(96, 150)])
def test_dragging_the_edge_moves_the_selection(on_edge):
    overlay = _overlay()

    _drag(overlay, on_edge, on_edge + QPoint(40, 30))

    assert overlay.selection.rect == QRect(140, 130, 300, 200)
    assert not overlay.edgemove.is_dragging


def test_it_stops_at_the_edge_of_the_desk_without_shrinking():
    overlay = _overlay()

    _drag(overlay, QPoint(170, 100), QPoint(-300, 900))

    assert overlay.selection.rect == QRect(0, 300, 300, 200)


def test_a_handle_still_resizes():
    overlay = _overlay()

    _drag(overlay, QPoint(400, 200), QPoint(450, 200))

    assert overlay.selection.rect == QRect(100, 100, 350, 200)


def test_the_inside_is_not_the_edges():
    overlay = _overlay()

    assert not overlay.edgemove.press(QPointF(200, 180))
    assert overlay.edgemove.cursor(QPointF(200, 180)) is None


def test_the_edge_shows_the_move_cursor():
    overlay = _overlay()

    assert overlay.edgemove.cursor(QPointF(170, 103)) == Qt.CursorShape.SizeAllCursor


def test_while_a_recording_is_armed_the_inside_moves_it_too():
    reframed = []
    overlay = _overlay(on_recording_reframed=reframed.append)
    overlay.recording.armed = True

    _drag(overlay, QPoint(200, 180), QPoint(220, 190))

    assert overlay.selection.rect == QRect(120, 110, 300, 200)
    assert reframed


def test_nothing_to_move_with_nothing_selected():
    overlay = _overlay()
    overlay.set_selection(None)

    assert not overlay.edgemove.press(QPointF(100, 100))
