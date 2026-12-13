"""Where the windows are, on Windows."""

import ctypes
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtWidgets import QApplication

from snipux import app
from snipux.capture import win32_screens, WindowsWindowGeometryProvider

from capture_fakes import FakeDwmapi, FakeUser32Windows, patch_windows_geometry_dll


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # QPixmap/QPainter (used by the Qt-native X11 backend and its test
    # doubles below) crash without a live QGuiApplication, even offscreen —
    # unlike plain QImage, which the rest of this file uses fine without one.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestWindowsWindowGeometryProvider:
    """SNX-90: `EnumWindows`/`GetWindowRect`/`DwmGetWindowAttribute` via
    ctypes -- Windows' counterpart to `TestX11WindowGeometryProvider`
    above. Unlike X11, Windows has no "no client may enumerate other
    windows" restriction to work around, so this is available whenever
    `sys.platform == "win32"`, no external tool required.
    """

    def test_is_available_only_on_windows(self, monkeypatch):
        provider = WindowsWindowGeometryProvider()

        monkeypatch.setattr(sys, "platform", "win32")
        assert provider.is_available() is True

        monkeypatch.setattr(sys, "platform", "linux")
        assert provider.is_available() is False

    def test_list_windows_uses_extended_frame_bounds_not_get_window_rect(
        self, monkeypatch
    ):
        # The invisible resize border GetWindowRect would include: its
        # rect (0,0,120,120) is padded 10px past what DWM's own extended
        # frame bounds (10,10,100,100) report as actually visible.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False,
              "rect": (0, 0, 120, 120), "title": "Notepad"}]
        )
        dwmapi = FakeDwmapi(frame_bounds={1: (10, 10, 100, 100)})
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = WindowsWindowGeometryProvider().list_windows()

        assert windows == [("Notepad", QRectF(10, 10, 90, 90))]

    def test_list_windows_falls_back_to_get_window_rect_when_dwm_fails(
        self, monkeypatch
    ):
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False,
              "rect": (0, 0, 50, 50), "title": "Old-style window"}]
        )
        # No entry for hwnd 1 in frame_bounds -- DwmGetWindowAttribute
        # reports failure, same as a pre-DWM window.
        dwmapi = FakeDwmapi()
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = WindowsWindowGeometryProvider().list_windows()

        assert windows == [("Old-style window", QRectF(0, 0, 50, 50))]

    def test_list_windows_skips_hidden_minimised_and_cloaked_windows(
        self, monkeypatch
    ):
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows([
            {"hwnd": 1, "visible": False, "iconic": False,
             "rect": (0, 0, 50, 50), "title": "Hidden"},
            {"hwnd": 2, "visible": True, "iconic": True,
             "rect": (0, 0, 50, 50), "title": "Minimised"},
            {"hwnd": 3, "visible": True, "iconic": False,
             "rect": (0, 0, 50, 50), "title": "Cloaked"},
            {"hwnd": 4, "visible": True, "iconic": False,
             "rect": (0, 0, 50, 50), "title": "Visible"},
        ])
        dwmapi = FakeDwmapi(
            cloaked={3: True},
            frame_bounds={
                1: (0, 0, 50, 50), 2: (0, 0, 50, 50),
                3: (0, 0, 50, 50), 4: (0, 0, 50, 50),
            },
        )
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = WindowsWindowGeometryProvider().list_windows()

        assert [title for title, _rect in windows] == ["Visible"]

    def test_list_windows_skips_the_shells_desktop_and_workspace_windows(
        self, monkeypatch
    ):
        # SNX-94: Progman/WorkerW are real, visible, non-minimised
        # top-level windows -- small ones here, deliberately well within
        # their monitor, to prove class name alone (not size) is what
        # excludes them.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows([
            {"hwnd": 1, "visible": True, "iconic": False, "class_name": "Progman",
             "rect": (0, 0, 50, 50), "title": ""},
            {"hwnd": 2, "visible": True, "iconic": False, "class_name": "WorkerW",
             "rect": (0, 0, 50, 50), "title": ""},
            {"hwnd": 3, "visible": True, "iconic": False, "class_name": "Notepad",
             "rect": (0, 0, 50, 50), "title": "Notepad"},
        ])
        dwmapi = FakeDwmapi(
            frame_bounds={1: (0, 0, 50, 50), 2: (0, 0, 50, 50), 3: (0, 0, 50, 50)}
        )
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = WindowsWindowGeometryProvider().list_windows()

        assert [title for title, _rect in windows] == ["Notepad"]

    def test_list_windows_skips_the_taskbar(self, monkeypatch):
        # SNX-94's other named case: hovering the taskbar must not offer
        # it as a window either. Shell_SecondaryTrayWnd covers a
        # secondary monitor's taskbar, the same way Shell_TrayWnd covers
        # the primary one.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows([
            {"hwnd": 1, "visible": True, "iconic": False, "class_name": "Shell_TrayWnd",
             "rect": (0, 1040, 1920, 1080), "title": ""},
            {"hwnd": 2, "visible": True, "iconic": False,
             "class_name": "Shell_SecondaryTrayWnd",
             "rect": (1920, 1040, 3840, 1080), "title": ""},
            {"hwnd": 3, "visible": True, "iconic": False, "class_name": "Notepad",
             "rect": (0, 0, 50, 50), "title": "Notepad"},
        ])
        dwmapi = FakeDwmapi(
            frame_bounds={
                1: (0, 1040, 1920, 1080), 2: (1920, 1040, 3840, 1080), 3: (0, 0, 50, 50),
            }
        )
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = WindowsWindowGeometryProvider().list_windows()

        assert [title for title, _rect in windows] == ["Notepad"]

    def test_list_windows_cuts_a_window_larger_than_its_monitor_to_it(self, monkeypatch):
        # SNX-94: probing empty desktop returned a rect the size of the
        # whole virtual desktop (every monitor combined), as though it
        # were a window. The shell's own are refused by class; anything
        # else sized past its monitor comes back as its part of that
        # monitor, never wider than one.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False, "class_name": "",
              "rect": (0, 0, 5120, 2880), "title": "Spans every monitor"}],
            monitors={1: (0, 0, 1920, 1080)},
        )
        dwmapi = FakeDwmapi(frame_bounds={1: (0, 0, 5120, 2880)})
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = WindowsWindowGeometryProvider().list_windows()

        assert windows == [("Spans every monitor", QRectF(0, 0, 1920, 1080))]

    def test_list_windows_keeps_a_genuine_full_screen_window(self, monkeypatch):
        # The counterpart to the previous test: a window exactly the size
        # of the monitor it's on (a borderless-fullscreen game, say) is
        # not "larger than" that monitor and must still be offered.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False, "class_name": "",
              "rect": (0, 0, 1920, 1080), "title": "Fullscreen game"}],
            monitors={1: (0, 0, 1920, 1080)},
        )
        dwmapi = FakeDwmapi(frame_bounds={1: (0, 0, 1920, 1080)})
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = WindowsWindowGeometryProvider().list_windows()

        assert windows == [("Fullscreen game", QRectF(0, 0, 1920, 1080))]

    def test_window_at_returns_none_when_only_the_desktop_is_under_the_point(
        self, monkeypatch
    ):
        # The actual bug report: hovering an empty area of the desktop
        # must offer no window, not the whole virtual desktop.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False, "class_name": "Progman",
              "rect": (0, 0, 5120, 2880), "title": ""}]
        )
        dwmapi = FakeDwmapi(frame_bounds={1: (0, 0, 5120, 2880)})
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        assert WindowsWindowGeometryProvider().window_at(QPointF(2500, 1400)) is None

    def test_window_at_picks_an_ordinary_window_on_a_negative_coordinate_monitor(
        self, monkeypatch
    ):
        # A monitor placed above/left of the primary has a negative
        # origin; an ordinary window on it must still be picked, and must
        # not be mistaken for spanning past its own (also
        # negative-origin) monitor.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False, "class_name": "Notepad",
              "rect": (-1920, 0, -920, 1080), "title": "Notepad"}],
            monitors={1: (-1920, 0, 0, 1080)},
        )
        dwmapi = FakeDwmapi(frame_bounds={1: (-1920, 0, -920, 1080)})
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        rect = WindowsWindowGeometryProvider().window_at(QPointF(-1500, 500))

        assert rect == QRectF(-1920, 0, 1000, 1080)

    def test_window_at_returns_the_topmost_of_several_overlapping_windows(
        self, monkeypatch
    ):
        # EnumWindows visits windows front-to-back, so the first (not
        # last) match in enumeration order must win -- unlike
        # XwininfoWindowGeometryProvider, this needs no reversal to get
        # there.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows([
            {"hwnd": 1, "visible": True, "iconic": False,
             "rect": (0, 0, 100, 100), "title": "Front"},
            {"hwnd": 2, "visible": True, "iconic": False,
             "rect": (0, 0, 200, 200), "title": "Back"},
        ])
        dwmapi = FakeDwmapi(
            frame_bounds={1: (0, 0, 100, 100), 2: (0, 0, 200, 200)}
        )
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)
        provider = WindowsWindowGeometryProvider()

        assert provider.window_at(QPointF(50, 50)) == QRectF(0, 0, 100, 100)
        assert provider.window_at(QPointF(150, 150)) == QRectF(0, 0, 200, 200)
        assert provider.window_at(QPointF(500, 500)) is None

    def test_window_named_at_names_the_window_under_the_point(self, monkeypatch):
        # overlay's Window-mode hover calls this on every mouse move to
        # label what it is about to take. It is not defaulted in from the
        # ABC -- this class duck-types it -- so its absence was an
        # AttributeError per move, not a missing title.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows([
            {"hwnd": 1, "visible": True, "iconic": False,
             "rect": (0, 0, 100, 100), "title": "Front"},
        ])
        dwmapi = FakeDwmapi(frame_bounds={1: (0, 0, 100, 100)})
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)
        provider = WindowsWindowGeometryProvider()

        assert provider.window_named_at(QPointF(50, 50)) == (
            "Front",
            QRectF(0, 0, 100, 100),
        )
        assert provider.window_named_at(QPointF(500, 500)) is None

    def test_list_windows_reuses_cached_list_within_the_cache_window(
        self, monkeypatch
    ):
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False,
              "rect": (0, 0, 50, 50), "title": "W"}]
        )
        dwmapi = FakeDwmapi(frame_bounds={1: (0, 0, 50, 50)})
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)
        enum_windows = Mock(wraps=user32.EnumWindows)
        monkeypatch.setattr(user32, "EnumWindows", enum_windows)
        clock = [100.0]
        monkeypatch.setattr(time, "monotonic", lambda: clock[0])
        provider = WindowsWindowGeometryProvider()

        provider.window_at(QPointF(10, 10))
        clock[0] += 0.05
        provider.window_at(QPointF(10, 10))

        assert enum_windows.call_count == 1

    def test_list_windows_refetches_once_the_cache_expires(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False,
              "rect": (0, 0, 50, 50), "title": "W"}]
        )
        dwmapi = FakeDwmapi(frame_bounds={1: (0, 0, 50, 50)})
        patch_windows_geometry_dll(monkeypatch, user32, dwmapi)
        enum_windows = Mock(wraps=user32.EnumWindows)
        monkeypatch.setattr(user32, "EnumWindows", enum_windows)
        clock = [100.0]
        monkeypatch.setattr(time, "monotonic", lambda: clock[0])
        provider = WindowsWindowGeometryProvider()

        provider.list_windows()
        clock[0] += WindowsWindowGeometryProvider._CACHE_SECONDS + 0.01
        provider.list_windows()

        assert enum_windows.call_count == 2

    def test_list_windows_is_empty_off_windows(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")

        assert WindowsWindowGeometryProvider().list_windows() == []


class _FakeUser32Foreground(FakeUser32Windows):
    """`FakeUser32Windows` plus the two calls `active_window` adds: which
    window is in front, and which process owns a window."""

    OTHER_PID = 2000

    def __init__(self, windows, foreground, pids=None):
        super().__init__(windows)
        self._foreground = foreground
        self._pids = pids or {}

    def GetForegroundWindow(self):
        return self._foreground

    def GetWindowThreadProcessId(self, hwnd, pid_ref):
        target = ctypes.cast(pid_ref, ctypes.POINTER(ctypes.c_uint32)).contents
        target.value = self._pids.get(hwnd, self.OTHER_PID)
        return 1


class TestWindowsActiveWindow:
    """Active window on Windows: `GetForegroundWindow`, measured with the
    same DWM extended frame bounds a Window-mode pick uses."""

    OWN_PID = 1000

    def _provider(self, monkeypatch, windows, foreground, pids=None,
                  frame_bounds=None, cloaked=None):
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(
            ctypes,
            "windll",
            SimpleNamespace(
                user32=_FakeUser32Foreground(windows, foreground, pids),
                dwmapi=FakeDwmapi(cloaked=cloaked, frame_bounds=frame_bounds),
                kernel32=SimpleNamespace(GetCurrentProcessId=lambda: self.OWN_PID),
            ),
            raising=False,
        )
        return WindowsWindowGeometryProvider()

    @staticmethod
    def _window(hwnd=1, title="Notepad", rect=(0, 0, 120, 120), **extra):
        return {"hwnd": hwnd, "visible": True, "iconic": False,
                "rect": rect, "title": title, **extra}

    def test_it_is_the_foreground_windows_frame_without_its_resize_border(self, monkeypatch):
        provider = self._provider(
            monkeypatch, [self._window()], foreground=1,
            frame_bounds={1: (10, 10, 100, 100)},
        )

        assert provider.active_window() == ("Notepad", QRectF(10, 10, 90, 90))

    def test_it_is_converted_to_the_logical_space_the_contract_promises(self, monkeypatch):
        # Win32 answers in physical pixels; at 150% the difference is a
        # third of every coordinate, and invisible at 100%.
        provider = self._provider(
            monkeypatch, [self._window()], foreground=1,
            frame_bounds={1: (300, 150, 1500, 1050)},
        )
        monkeypatch.setattr(
            win32_screens, "monitor_map",
            lambda: [(QRectF(0, 0, 3840, 2160), QRectF(0, 0, 2560, 1440), 1.5)],
        )

        assert provider.active_window() == ("Notepad", QRectF(200, 100, 800, 600))

    def test_a_window_of_this_process_is_never_the_answer(self, monkeypatch):
        provider = self._provider(
            monkeypatch, [self._window(title="Snipux")], foreground=1,
            pids={1: self.OWN_PID}, frame_bounds={1: (10, 10, 100, 100)},
        )

        assert provider.active_window() is None

    @pytest.mark.parametrize("class_name", ["Progman", "WorkerW", "Shell_TrayWnd"])
    def test_the_shells_desktop_and_taskbar_are_not_windows_to_take(self, monkeypatch, class_name):
        provider = self._provider(
            monkeypatch, [self._window(title="", class_name=class_name)], foreground=1,
            frame_bounds={1: (0, 0, 1920, 1080)},
        )

        assert provider.active_window() is None

    def test_nothing_in_front_is_none(self, monkeypatch):
        provider = self._provider(monkeypatch, [], foreground=0)

        assert provider.active_window() is None

    @pytest.mark.parametrize("state", ["hidden", "minimised", "cloaked"])
    def test_a_window_nobody_can_see_is_not_taken(self, monkeypatch, state):
        window = self._window(visible=state != "hidden", iconic=state == "minimised")
        provider = self._provider(
            monkeypatch, [window], foreground=1,
            frame_bounds={1: (10, 10, 100, 100)}, cloaked={1: state == "cloaked"},
        )

        assert provider.active_window() is None

    def test_off_windows_it_asks_nothing(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")

        assert WindowsWindowGeometryProvider().active_window() is None
