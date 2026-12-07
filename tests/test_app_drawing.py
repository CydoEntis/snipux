"""Drawing on the screen, from being asked for: the tray, its shortcut, and
what else is going on."""

from __future__ import annotations

import time

import pytest
from PySide6.QtCore import QPointF, QRectF, QSizeF
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from app_support import (
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_controller,
    make_transport_state,
    qapp,
)
from capture_fakes import FakeBackend
from snipux.capture import BackendRegistry, Frame

# Two monitors, in virtual-desktop logical pixels.
MONITORS = [QRectF(0, 0, 800, 600), QRectF(800, 0, 800, 600)]


def frame() -> Frame:
    image = QImage(1600, 600, QImage.Format.Format_RGB32)
    image.fill(QColor("#ffffff"))
    return Frame(image=image, logical_origin=QPointF(0, 0), logical_size=QSizeF(1600, 600))


def wait_for(condition) -> None:
    until = time.monotonic() + 5
    while not condition() and time.monotonic() < until:
        QTest.qWait(5)
    assert condition()


@pytest.fixture
def controller(make_controller):
    registry = BackendRegistry()
    registry.add(FakeBackend("fake", True, capture_result=frame()))
    controller = make_controller(
        registry, FakeTransport(make_transport_state()), monitor_geometries=MONITORS
    )
    yield controller
    controller.tool_screen.close()


def test_from_the_tray_a_window_goes_over_each_monitor(controller):
    controller.menu.draw_action.trigger()

    assert controller.drawing.is_open
    canvases = controller.drawing.session.canvases
    assert [canvas.monitor for canvas in canvases] == MONITORS
    assert all(canvas.isVisible() for canvas in canvases)


def test_asked_for_again_it_goes_away(controller):
    controller.use_tool("draw")
    canvases = controller.drawing.session.canvases
    controller.use_tool("draw")

    assert not controller.drawing.is_open
    assert not any(canvas.isVisible() for canvas in canvases)


def test_esc_lets_it_be_asked_for_again(controller):
    controller.use_tool("draw")
    controller.drawing.session.bar.done_button.clicked.emit()
    assert not controller.drawing.is_open

    controller.use_tool("draw")

    assert controller.drawing.is_open


def test_another_tool_puts_it_away(controller):
    controller.use_tool("draw")
    controller.use_tool("measure")

    assert not controller.drawing.is_open
    assert controller.tool_screen.is_open


def test_not_over_a_snip(controller):
    controller.start_capture()
    controller.use_tool("draw")

    assert not controller.drawing.is_open
    controller.overlay.window.close()


def test_a_snip_puts_it_away_first(controller):
    controller.use_tool("draw")
    controller.start_capture()

    assert not controller.drawing.is_open
    wait_for(lambda: controller.overlay.window is not None)
    controller.overlay.window.close()


def test_no_update_restarts_snipux_under_it(controller):
    controller.use_tool("draw")

    assert controller._is_on_screen()
