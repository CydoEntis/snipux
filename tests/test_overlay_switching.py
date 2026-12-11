"""Changing between a screenshot and a recording with a region chosen."""

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest

from snipux.overlay import OverlayWindow
from snipux.recordrail import RecordRail

from overlay_support import _close_stray_toplevel_windows, make_frame, qapp

REGION = (QPoint(100, 100), QPoint(400, 350))


@pytest.fixture(autouse=True)
def _clean_slate():
    _close_stray_toplevel_windows()


class _App:
    """What `app` does for an overlay: arms a recording with a rail, refusing
    a second one, and drops it when told."""

    def __init__(self, refuses=False):
        self.armed = False
        self.rail = None
        self.refuses = refuses
        self.requests = []

    def request(self, rect, delay, after):
        if self.armed or self.refuses:
            return False
        self.armed = True
        self.requests.append(rect)
        self.rail = RecordRail(self.overlay)
        self.rail.stillsRequested.connect(self.overlay.switching.to_stills)
        self.overlay.recording.rail = self.rail
        return True

    def reselect(self):
        self.armed = False
        self.overlay.recording.rail = None
        self.rail.hide()
        self.rail = None


def _overlay(app=None, kind="stills"):
    app = app or _App()
    overlay = OverlayWindow(
        make_frame(image_size=(900, 700), logical_size=(900, 700)),
        on_recording_requested=app.request,
        on_recording_reselect=app.reselect,
        kind=kind,
    )
    app.overlay = overlay
    overlay.setGeometry(0, 0, 900, 700)
    overlay.show()
    QTest.qWaitForWindowExposed(overlay)
    return overlay, app


def _drag(overlay, start, end):
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(overlay, end)
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)


class TestFromAScreenshot:
    @pytest.mark.parametrize("press", ["button", "key"])
    def test_the_same_region_is_armed_for_recording(self, press):
        overlay, app = _overlay()
        _drag(overlay, *REGION)
        selected = QRect(overlay.selection.rect)

        if press == "button":
            overlay.chooser.row.record.click()
        else:
            QTest.keyClick(overlay, Qt.Key.Key_Tab)

        assert overlay.recording.armed and app.armed
        assert overlay.selection.rect == selected
        assert overlay.bar.isHidden()

    def test_marks_survive_the_trip_there_and_back(self):
        overlay, app = _overlay()
        _drag(overlay, *REGION)
        _drag(overlay, QPoint(150, 150), QPoint(250, 220))
        marks = overlay.ink.marks
        assert len(marks) == 1

        overlay.switching.to_record()
        overlay.switching.to_stills()

        assert overlay.ink.marks == marks

    def test_a_refused_recording_stays_a_screenshot(self):
        overlay, app = _overlay(_App(refuses=True))
        _drag(overlay, *REGION)

        overlay.chooser.row.record.click()

        assert not overlay.recording.armed
        assert overlay.chooser.kind == "stills"
        assert not overlay.bar.isHidden()


class TestFromARecording:
    @pytest.mark.parametrize("press", ["button", "key", "s"])
    def test_the_same_region_gets_the_annotate_rail(self, press):
        overlay, app = _overlay(kind="record")
        _drag(overlay, *REGION)
        selected = QRect(overlay.selection.rect)

        if press == "button":
            overlay.chooser.row.stills.click()
        else:
            QTest.keyClick(overlay, Qt.Key.Key_Tab if press == "key" else Qt.Key.Key_S)

        assert not overlay.recording.armed and not app.armed
        assert overlay.chooser.kind == "stills"
        assert overlay.selection.rect == selected
        assert not overlay.bar.isHidden()
        assert overlay.isVisible()

    def test_an_instant_destination_still_gets_the_rail(self):
        overlay, app = _overlay(kind="record")
        overlay.chooser.set_kind("stills")
        overlay.chooser.set_after("instant")
        overlay.chooser.set_kind("record")
        _drag(overlay, *REGION)

        overlay.switching.to_stills()

        assert not overlay.bar.isHidden()

    def test_space_goes_back_to_the_top_bar_and_a_new_drag_arms_again(self):
        overlay, app = _overlay(kind="record")
        _drag(overlay, *REGION)

        QTest.keyClick(overlay, Qt.Key.Key_Space)

        assert overlay.selection.rect is None and not app.armed
        assert overlay.chooser.phase == "choosing"
        assert not overlay.chooser.row.isHidden()

        _drag(overlay, QPoint(200, 200), QPoint(500, 450))
        assert app.armed and len(app.requests) == 2

    def test_a_new_region_dragged_over_an_armed_one_stays_armed(self):
        overlay, app = _overlay(kind="record")
        _drag(overlay, *REGION)

        _drag(overlay, QPoint(500, 400), QPoint(800, 600))

        assert overlay.recording.armed and app.armed
        # Over a selection the chooser is its tab, not its row.
        assert not overlay.chooser.tab.isHidden()

    def test_a_click_off_an_armed_region_goes_back_to_the_top_bar(self):
        overlay, app = _overlay(kind="record")
        _drag(overlay, *REGION)

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(800, 600))

        assert not overlay.recording.armed and not app.armed
        assert not overlay.chooser.row.isHidden()

    def test_nothing_switches_once_the_count_has_started(self):
        overlay, app = _overlay(kind="record")
        _drag(overlay, *REGION)
        app.rail.set_counting(3)
        overlay.choosing.sync()

        QTest.keyClick(overlay, Qt.Key.Key_Tab)
        QTest.keyClick(overlay, Qt.Key.Key_Space)
        QTest.keyClick(overlay, Qt.Key.Key_S)

        assert overlay.recording.armed and app.armed
        assert app.rail.isHidden() and overlay.chooser.row.isHidden()

    def test_escape_during_the_count_goes_back_to_the_rail(self):
        overlay, app = _overlay(kind="record")
        _drag(overlay, *REGION)
        stopped = []
        app.rail.countStopped.connect(lambda: stopped.append(True))
        app.rail.set_counting(3)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert stopped == [True]
        assert overlay.isVisible() and overlay.recording.armed
