"""Where Windows says the taskbar is, whatever Qt was last told."""

import ctypes
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QMargins, QRect

from snipux.platform import windows
from snipux.platform.windows import window_attributes, work_area


class _User32:
    """One monitor, and what the taskbar leaves of it, in physical pixels."""

    def __init__(self, whole, work):
        self.whole, self.work = whole, work
        self.asked = None
        self.MonitorFromPoint = self._monitor_from_point_with_types()

    def _monitor_from_point_with_types(self):
        def monitor_from_point(point, _flags):
            self.asked = (point.x, point.y)
            left, top, right, bottom = self.whole
            return 7 if left <= point.x < right and top <= point.y < bottom else 0

        return monitor_from_point

    def GetMonitorInfoW(self, _monitor, info):
        for name, edges in (("rcMonitor", self.whole), ("rcWork", self.work)):
            rect = getattr(info._obj, name)
            rect.left, rect.top, rect.right, rect.bottom = edges
        return 1


def _screen(geometry: QRect, scale: float = 1.0):
    """What Qt has of it: the whole monitor free, as before the taskbar came."""
    return SimpleNamespace(
        geometry=lambda: geometry, availableGeometry=lambda: geometry,
        devicePixelRatio=lambda: scale,
    )


@pytest.fixture
def windows_has(monkeypatch):
    def have(whole, work):
        user32 = _User32(whole, work)
        monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=user32), raising=False)
        return user32

    return have


def _margins(screen) -> QMargins:
    return windows.WindowsPlatform().reserved_margins(screen)


def test_the_taskbar_counts_when_qt_missed_it(windows_has):
    windows_has((0, 0, 2560, 1440), (0, 0, 2560, 1392))

    assert _margins(_screen(QRect(0, 0, 2560, 1440))) == QMargins(0, 0, 0, 48)


def test_it_is_in_logical_pixels_on_a_scaled_monitor_beside_another(windows_has):
    user32 = windows_has((2560, 0, 6400, 2160), (2560, 0, 6400, 2088))

    assert _margins(_screen(QRect(2560, 0, 2560, 1440), 1.5)) == QMargins(0, 0, 0, 48)
    assert user32.asked == (4480, 1080)


def test_qt_is_believed_where_windows_does_not_know_the_monitor(windows_has):
    windows_has((0, 0, 100, 100), (0, 0, 100, 60))
    geometry = QRect(5000, 0, 1000, 800)
    screen = _screen(geometry)
    screen.availableGeometry = lambda: geometry.adjusted(0, 0, 0, -40)

    assert _margins(screen) == QMargins(0, 0, 0, 40)


def test_a_card_is_put_back_where_it_belongs_and_over_the_taskbar(monkeypatch):
    raised, places = [], []
    monkeypatch.setattr(window_attributes, "keep_on_top", raised.append)

    class Moved:
        """A window that Windows resized as it came up."""

        def setGeometry(self, rect):
            places.append(rect)

        def show(self):
            pass

        def geometry(self):
            return QRect(1, 2, 3, 4)

    card, rect = Moved(), QRect(100, 100, 400, 300)

    assert windows.WindowsPlatform().show_result_card(card, rect)
    assert places == [rect, rect] and raised == [card]
