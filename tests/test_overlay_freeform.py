"""Freeform: a drag round a shape selects that shape, and the copy keeps only it."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from snipux.design import tokens
from snipux.overlay import OverlayWindow
from snipux.rail import motion
from tests.overlay_support import _send_mouse, make_frame, qapp  # noqa: F401


@pytest.fixture
def overlay(monkeypatch):
    from PySide6.QtCore import Qt

    monkeypatch.setattr(motion, "ENABLED", False)
    window = OverlayWindow(make_frame(image_size=(800, 600), logical_size=(800, 600)))
    window.resize(800, 600)
    window.show()
    window.chooser.set_mode(tokens.FREEFORM_MODE, announce=False)
    yield window
    window.close()


def _draw_round(window, points: list[QPoint]) -> None:
    from PySide6.QtCore import Qt

    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=points[0])
    for point in points[1:]:
        _send_mouse(window, "move", point, Qt.MouseButton.LeftButton)
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=points[-1])


DIAMOND = [QPoint(300, 150), QPoint(450, 250), QPoint(300, 350), QPoint(150, 250), QPoint(300, 150)]


class TestFreeform:
    def test_a_drag_round_a_shape_selects_its_bounds_and_outline(self, overlay):
        _draw_round(overlay, DIAMOND)

        assert overlay.selection.outline is not None
        assert overlay.selection.rect == QRect(150, 150, 300, 200)

    def test_the_copy_keeps_the_shape_and_clears_what_is_outside(self, overlay):
        _draw_round(overlay, DIAMOND)

        image = overlay.delivery.rendered_image()

        # The corner of the bounds is outside the diamond: transparent.
        assert image.pixelColor(2, 2).alpha() == 0
        # The middle is inside it: still there.
        assert image.pixelColor(image.width() // 2, image.height() // 2).alpha() == 255

    def test_a_rectangle_drag_still_clears_the_outline(self, overlay):
        _draw_round(overlay, DIAMOND)
        overlay.chooser.set_mode("Region", announce=False)

        overlay.set_selection(QRect(100, 100, 200, 100))

        assert overlay.selection.outline is None


class TestReframingAFreeformSelection:
    def test_dragging_a_handle_keeps_the_shape_and_fits_it_to_the_new_bounds(self, overlay):
        from snipux.overlay.selectionframe import Handle

        _draw_round(overlay, DIAMOND)
        overlay.reframing.start(Handle.BOTTOM_RIGHT)
        overlay.reframing.resize(QPoint(560, 480))
        overlay.reframing.stop()

        assert overlay.chooser.mode == tokens.FREEFORM_MODE
        assert overlay.selection.outline is not None
        bounds = overlay.selection.outline.boundingRect()
        assert bounds.right() == pytest.approx(560, abs=1)
        assert bounds.bottom() == pytest.approx(480, abs=1)
