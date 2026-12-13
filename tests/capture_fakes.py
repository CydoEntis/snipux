"""Stand-ins for the screens, the display servers and Win32, shared by the
capture tests."""

import ctypes
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import QPointF, QRect, QSizeF
from PySide6.QtGui import QColor, QImage, QPixmap, qRgb

from snipux.capture import CaptureBackend, Frame
from snipux.capture.geometry import win32_window
from snipux.capture.win32_blit import BitmapInfoHeader
from snipux.capture.win32_structs import MonitorInfo, RECT


class FakeScreen:
    """Stand-in for QScreen exposing only what capture's X11 backends
    call: geometry(), devicePixelRatio(), and grabWindow().
    """

    def __init__(self, geometry: QRect, ratio: float = 1.0):
        self._geometry = geometry
        self._ratio = ratio
        self._pixmap = None

    def geometry(self) -> QRect:
        return self._geometry

    def devicePixelRatio(self) -> float:
        return self._ratio

    def grabWindow(self, window_id):
        # Built lazily (not in __init__) so a plain FakeScreen used only
        # for geometry math (e.g. TestVirtualDesktopGeometry) never touches
        # QPixmap at all.
        if self._pixmap is None:
            self._pixmap = QPixmap(self._geometry.width(), self._geometry.height())
            self._pixmap.fill(QColor(9, 9, 9))
        return self._pixmap


class FakeQGuiApplication:
    """Stand-in for the QGuiApplication class object itself.

    capture calls `QGuiApplication.screens()` / `.primaryScreen()`
    class-style, without instantiating; monkeypatching the module's
    `QGuiApplication` name to *an instance* of this class works the same
    way, since attribute lookup finds these bound methods either way.
    """

    def __init__(self, screens: list[FakeScreen]):
        self._screens = screens

    def screens(self):
        return self._screens

    def primaryScreen(self):
        return self._screens[0]


def placeholder_png_writer(color=(1, 2, 3)):
    """A `subprocess.run` replacement for the shell-out backends: instead
    of actually running a binary, writes a tiny real PNG to the path the
    backend passed so the backend's own `QImage(path)` load succeeds.
    """

    def fake_run(argv, **kwargs):
        path = argv[-1]
        image = QImage(2, 2, QImage.Format.Format_RGB32)
        image.fill(qRgb(*color))
        image.save(path, "PNG")
        return Mock(returncode=0)

    return fake_run


def write_placeholder_png(path, color=(4, 5, 6)):
    """Writes a tiny real PNG straight to `path` — the Wayland D-Bus-based
    backends don't shell out to anything `placeholder_png_writer` could
    intercept, so their tests need a file already sitting at the path/URI
    the fake D-Bus reply points at.
    """
    image = QImage(2, 2, QImage.Format.Format_RGB32)
    image.fill(qRgb(*color))
    image.save(path, "PNG")


class FakeUser32:
    """Stand-in for `ctypes.windll.user32`, covering only what
    `Win32GdiBackend` calls: `GetSystemMetrics`, `GetDC`, `ReleaseDC`.
    `metrics` maps a `GetSystemMetrics` index straight to the value the
    test wants it to report.
    """

    def __init__(self, metrics, dc=123):
        self._metrics = metrics
        self._dc = dc
        self.released = []

    def GetSystemMetrics(self, index):
        return self._metrics[index]

    def GetDC(self, hwnd):
        return self._dc

    def ReleaseDC(self, hwnd, dc):
        self.released.append(dc)
        return 1


class FakeGdi32:
    """Stand-in for `ctypes.windll.gdi32`, covering only what
    `Win32GdiBackend._blit_to_image` calls. `pixel_bytes`, if given, is
    what `GetDIBits` fills the caller's buffer with; otherwise a small
    non-uniform BGRA pattern so a test can tell real pixels came back
    rather than a zeroed buffer.
    """

    def __init__(self, pixel_bytes=None, bitblt_ok=True, getdibits_ok=True):
        self._pixel_bytes = pixel_bytes
        self._bitblt_ok = bitblt_ok
        self._getdibits_ok = getdibits_ok
        self.blit_args = None

    def CreateCompatibleDC(self, dc):
        return 111

    def CreateCompatibleBitmap(self, dc, width, height):
        return 222

    def SelectObject(self, dc, obj):
        return 333

    def BitBlt(self, dest_dc, x, y, width, height, src_dc, src_x, src_y, rop):
        self.blit_args = (dest_dc, x, y, width, height, src_dc, src_x, src_y, rop)
        return 1 if self._bitblt_ok else 0

    def GetDIBits(self, dc, bitmap, start, lines, buffer, header_ref, usage):
        if not self._getdibits_ok:
            return 0
        # capture passes the header via ctypes.byref(), so it arrives
        # here as a CArgObject rather than the struct itself -- cast it
        # back to read biWidth/biHeight, the same way the real Win32 API
        # would after ctypes' own argument marshaling.
        header = ctypes.cast(
            header_ref, ctypes.POINTER(BitmapInfoHeader)
        ).contents
        pixel_count = header.biWidth * abs(header.biHeight)
        pattern = self._pixel_bytes or bytes([10, 20, 30, 255])
        ctypes.memmove(buffer, pattern * pixel_count, pixel_count * 4)
        return 1

    def DeleteObject(self, obj):
        return 1

    def DeleteDC(self, dc):
        return 1


def patch_win32_dll(monkeypatch, user32, gdi32):
    """Points `ctypes.windll.user32`/`.gdi32` at the given fakes --
    `raising=False` because `ctypes.windll` doesn't exist at all off
    Windows, and this suite runs on both.
    """
    monkeypatch.setattr(
        ctypes, "windll", SimpleNamespace(user32=user32, gdi32=gdi32), raising=False
    )


class FakeUser32Windows:
    """Stand-in for `ctypes.windll.user32`, covering what
    `WindowsWindowGeometryProvider` calls: `EnumWindows`, `IsWindowVisible`,
    `IsIconic`, `GetWindowRect`, `GetWindowTextLengthW`, `GetWindowTextW`,
    `GetClassNameW`, `MonitorFromWindow`, `GetMonitorInfoW`.

    `windows` is the list of `hwnd`/`visible`/`iconic`/`rect`/`title` dicts
    `EnumWindows` should hand to the caller's callback, one at a time, in
    the order given -- tests put them in the Z-order (topmost first) the
    real API would visit them in. `class_name` is optional and defaults to
    `""` (an ordinary application window, never one of
    `win32_window.SHELL_CLASS_NAMES`). `pid` defaults to `OTHER_PID`,
    another process's, and `ex_style` to 0.

    `monitors` maps a `hwnd` to the `(left, top, right, bottom)` rect of
    the monitor it sits on (SNX-94's "larger than its own monitor" check)
    -- a `hwnd` missing from it gets a monitor large enough to contain any
    rect a test doesn't care about, so every test written before that
    check existed keeps working unchanged.
    """

    _DEFAULT_MONITOR_RECT = (-1_000_000, -1_000_000, 1_000_000, 1_000_000)
    OWN_PID = 1000
    OTHER_PID = 2000

    def __init__(self, windows, monitors=None):
        self._windows = {w["hwnd"]: w for w in windows}
        self._order = [w["hwnd"] for w in windows]
        self._monitors = monitors or {}

    def EnumWindows(self, callback, lparam):
        for hwnd in self._order:
            if not callback(hwnd, lparam):
                break
        return 1

    def IsWindowVisible(self, hwnd):
        return 1 if self._windows[hwnd]["visible"] else 0

    def IsIconic(self, hwnd):
        return 1 if self._windows[hwnd]["iconic"] else 0

    def GetWindowRect(self, hwnd, rect_ref):
        left, top, right, bottom = self._windows[hwnd]["rect"]
        target = ctypes.cast(rect_ref, ctypes.POINTER(RECT)).contents
        target.left, target.top, target.right, target.bottom = left, top, right, bottom
        return 1

    def GetWindowTextLengthW(self, hwnd):
        return len(self._windows[hwnd]["title"])

    def GetWindowTextW(self, hwnd, buffer, _size):
        buffer.value = self._windows[hwnd]["title"]
        return len(buffer.value)

    def GetClassNameW(self, hwnd, buffer, _size):
        class_name = self._windows[hwnd].get("class_name", "")
        buffer.value = class_name
        return len(class_name)

    def GetWindowThreadProcessId(self, hwnd, pid_ref):
        target = ctypes.cast(pid_ref, ctypes.POINTER(ctypes.c_uint32)).contents
        target.value = self._windows[hwnd].get("pid", self.OTHER_PID)
        return 1

    def GetWindowLongW(self, hwnd, index):
        assert index == win32_window.GWL_EXSTYLE
        return self._windows[hwnd].get("ex_style", 0)

    def MonitorFromWindow(self, hwnd, _flags):
        # The real API returns an opaque HMONITOR; the hwnd itself is a
        # perfectly good, distinguishable stand-in since this fake never
        # has two windows share a monitor rect by aliasing handles.
        return hwnd

    def GetMonitorInfoW(self, hmonitor, info_ref):
        left, top, right, bottom = self._monitors.get(hmonitor, self._DEFAULT_MONITOR_RECT)
        target = ctypes.cast(info_ref, ctypes.POINTER(MonitorInfo)).contents
        target.rcMonitor.left, target.rcMonitor.top = left, top
        target.rcMonitor.right, target.rcMonitor.bottom = right, bottom
        return 1


class FakeDwmapi:
    """Stand-in for `ctypes.windll.dwmapi`'s one entry point
    `WindowsWindowGeometryProvider` calls, `DwmGetWindowAttribute`, for both
    attributes it asks about: `DWMWA_CLOAKED` and
    `DWMWA_EXTENDED_FRAME_BOUNDS`.

    `cloaked` maps hwnd -> truthy/falsy. `frame_bounds` maps hwnd -> an
    (left, top, right, bottom) tuple; a hwnd missing from it makes the
    extended-frame-bounds call fail (a non-zero HRESULT), the same as DWM
    itself refusing to answer -- exactly the case
    `win32_window.frame_bounds` falls back to
    `GetWindowRect` for.
    """

    def __init__(self, cloaked=None, frame_bounds=None):
        self._cloaked = cloaked or {}
        self._frame_bounds = frame_bounds or {}

    def DwmGetWindowAttribute(self, hwnd, attribute, out_ref, _size):
        if attribute == win32_window.DWMWA_CLOAKED:
            target = ctypes.cast(out_ref, ctypes.POINTER(ctypes.c_int)).contents
            target.value = 1 if self._cloaked.get(hwnd) else 0
            return 0
        if attribute == win32_window.DWMWA_EXTENDED_FRAME_BOUNDS:
            bounds = self._frame_bounds.get(hwnd)
            if bounds is None:
                return 1  # a failing HRESULT: DWM couldn't answer
            left, top, right, bottom = bounds
            target = ctypes.cast(out_ref, ctypes.POINTER(RECT)).contents
            target.left, target.top, target.right, target.bottom = left, top, right, bottom
            return 0
        raise AssertionError(f"unexpected DwmGetWindowAttribute attribute {attribute!r}")


def patch_windows_geometry_dll(monkeypatch, user32, dwmapi):
    """Points `ctypes.windll.user32`/`.dwmapi` at the given fakes,
    the `WindowsWindowGeometryProvider` counterpart of `patch_win32_dll`
    above. Also stands `ctypes.WINFUNCTYPE` in for
    `ctypes.WINFUNCTYPE` when the suite runs off Windows, where the
    real one doesn't exist at all (it's defined only under `sys.platform ==
    "win32"` in the stdlib itself) -- `ctypes.CFUNCTYPE` builds the same
    kind of Python-callable function pointer and is available everywhere,
    which is all `_list_windows_uncached`'s enum callback needs from it in
    a test that never actually crosses into real Win32 code.
    """
    kernel32 = SimpleNamespace(GetCurrentProcessId=lambda: FakeUser32Windows.OWN_PID)
    monkeypatch.setattr(
        ctypes,
        "windll",
        SimpleNamespace(user32=user32, dwmapi=dwmapi, kernel32=kernel32),
        raising=False,
    )
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)


def set_session_type(monkeypatch, session_type):
    """Sets or unsets XDG_SESSION_TYPE, matching detect_session_type()'s
    two ways of *not* being 'wayland': the env var set to something else,
    or not set at all.
    """
    if session_type is None:
        monkeypatch.delenv("XDG_SESSION_TYPE", raising=False)
    else:
        monkeypatch.setenv("XDG_SESSION_TYPE", session_type)


def make_frame(
    image_size=(200, 100), logical_size=(200, 100), logical_origin=(0, 0)
) -> Frame:
    image = QImage(*image_size, QImage.Format.Format_RGB32)
    image.fill(qRgb(10, 20, 30))
    return Frame(
        image=image,
        logical_origin=QPointF(*logical_origin),
        logical_size=QSizeF(*logical_size),
    )


class FakeBackend(CaptureBackend):
    def __init__(self, backend_name, available, reason=None, capture_result=None, capture_error=None):
        self._name = backend_name
        self._available = available
        self._reason = reason
        self._capture_result = capture_result
        self._capture_error = capture_error

    def name(self):
        return self._name

    def is_available(self):
        return self._available

    def unavailable_reason(self):
        return self._reason

    def capture(self):
        if self._capture_error is not None:
            raise self._capture_error
        return self._capture_result
