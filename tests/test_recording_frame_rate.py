""""Match the monitor", turned into a frame rate for the monitor recorded."""

from __future__ import annotations

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from snipux import platform
from snipux.recording.frame_rate import MATCH_MONITOR, frame_rate_for, monitor_rate
from snipux.recording.windows.fast import probe
from snipux.recording.windows.fast.encoders import NVENC
from snipux.replay import ReplaySettings, ReplayTarget


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def _screen(hz):
    screen = Mock()
    screen.refreshRate.return_value = hz
    return screen


class TestMatchTheMonitor:
    def test_a_number_is_left_as_it_is(self):
        assert frame_rate_for(60, QRectF(0, 0, 10, 10)) == 60

    def test_the_screen_the_region_is_on_decides(self, monkeypatch):
        seen = []

        def screen_at(point):
            seen.append(point)
            return _screen(143.98)

        monkeypatch.setattr(QGuiApplication, "screenAt", screen_at)

        assert frame_rate_for(MATCH_MONITOR, QRectF(-1920, 0, 400, 300)) == 144
        assert (seen[0].x(), seen[0].y()) == (-1720, 150)

    def test_nowhere_in_particular_is_the_primary_screen(self, monkeypatch):
        monkeypatch.setattr(QGuiApplication, "screenAt", lambda point: None)
        monkeypatch.setattr(QGuiApplication, "primaryScreen", lambda: _screen(59.94))

        assert frame_rate_for(MATCH_MONITOR, None) == 60
        assert frame_rate_for(MATCH_MONITOR, QRectF(99999, 0, 1, 1)) == 60

    @pytest.mark.parametrize("hz, rate", [(0.0, 60), (None, 60), (75.0, 75), (360.0, 240)])
    def test_an_unknown_or_unlikely_refresh_rate(self, hz, rate):
        assert monitor_rate(hz) == rate

    def test_a_replay_is_handed_the_monitors_rate(self, monkeypatch):
        from snipux.app.replay.target import at_monitor_rate

        monkeypatch.setattr(QGuiApplication, "screenAt", lambda point: _screen(120.0))
        target = ReplayTarget(QRectF(0, 0, 1920, 1080), (1920, 1080))

        assert at_monitor_rate(ReplaySettings(frame_rate=0), target).frame_rate == 120
        assert at_monitor_rate(ReplaySettings(frame_rate=30), target).frame_rate == 30


class TestWindowsPointer:
    """The pointer can be chosen on Windows exactly where the fast recorder
    will record; the Qt recorder keeps its reason."""

    @pytest.fixture
    def windows(self):
        from snipux.platform.windows import WindowsPlatform

        return WindowsPlatform.__new__(WindowsPlatform)

    def test_before_the_probe_answers_it_cannot(self, windows, monkeypatch):
        monkeypatch.setattr(probe, "start", lambda finder=None: None)

        assert windows.records_cursor() is False
        assert windows.cursor_toggle_unavailable_reason()

    def test_with_a_working_card_it_can(self, windows):
        probe.start(lambda: probe.Found("ffmpeg", (NVENC,)))
        probe.result(5)

        assert windows.records_cursor() is True

    def test_without_one_it_cannot(self, windows):
        probe.start(lambda: probe.Found("ffmpeg"))
        probe.result(5)

        assert windows.records_cursor() is False

    def test_the_resident_asks_it_to_find_out_early(self, windows, monkeypatch):
        started = []
        monkeypatch.setattr(probe, "start", lambda finder=None: started.append(1))

        windows.prepare_recording()

        assert started == [1]
        assert platform.current.prepare_recording() is None
