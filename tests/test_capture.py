import ctypes
import os
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

import jeepney
from jeepney import HeaderFields

from PyQt6.QtCore import QPointF, QRect, QRectF, QSizeF
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap, qRgb
from PyQt6.QtWidgets import QApplication

import pytest

import snipux.capture as capture
from snipux.app import registries
from snipux.capture import (
    BackendRegistry,
    CaptureBackend,
    CaptureError,
    Frame,
    WindowsWindowGeometryProvider,
    detect_session_type,
)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # QPixmap/QPainter (used by the Qt-native X11 backend and its test
    # doubles below) crash without a live QGuiApplication, even offscreen —
    # unlike plain QImage, which the rest of this file uses fine without one.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class _FakeScreen:
    """Stand-in for QScreen exposing only what capture.py's X11 backends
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
        # Built lazily (not in __init__) so a plain _FakeScreen used only
        # for geometry math (e.g. TestVirtualDesktopGeometry) never touches
        # QPixmap at all.
        if self._pixmap is None:
            self._pixmap = QPixmap(self._geometry.width(), self._geometry.height())
            self._pixmap.fill(QColor(9, 9, 9))
        return self._pixmap


class _FakeQGuiApplication:
    """Stand-in for the QGuiApplication class object itself.

    capture.py calls `QGuiApplication.screens()` / `.primaryScreen()`
    class-style, without instantiating; monkeypatching the module's
    `QGuiApplication` name to *an instance* of this class works the same
    way, since attribute lookup finds these bound methods either way.
    """

    def __init__(self, screens: list[_FakeScreen]):
        self._screens = screens

    def screens(self):
        return self._screens

    def primaryScreen(self):
        return self._screens[0]


def _placeholder_png_writer(color=(1, 2, 3)):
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


def _write_placeholder_png(path, color=(4, 5, 6)):
    """Writes a tiny real PNG straight to `path` — the Wayland D-Bus-based
    backends don't shell out to anything `_placeholder_png_writer` could
    intercept, so their tests need a file already sitting at the path/URI
    the fake D-Bus reply points at.
    """
    image = QImage(2, 2, QImage.Format.Format_RGB32)
    image.fill(qRgb(*color))
    image.save(path, "PNG")


class _FakeUser32:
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


class _FakeGdi32:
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
        # capture.py passes the header via ctypes.byref(), so it arrives
        # here as a CArgObject rather than the struct itself -- cast it
        # back to read biWidth/biHeight, the same way the real Win32 API
        # would after ctypes' own argument marshaling.
        header = ctypes.cast(
            header_ref, ctypes.POINTER(capture._BitmapInfoHeader)
        ).contents
        pixel_count = header.biWidth * abs(header.biHeight)
        pattern = self._pixel_bytes or bytes([10, 20, 30, 255])
        ctypes.memmove(buffer, pattern * pixel_count, pixel_count * 4)
        return 1

    def DeleteObject(self, obj):
        return 1

    def DeleteDC(self, dc):
        return 1


def _patch_win32_dll(monkeypatch, user32, gdi32):
    """Points `capture.ctypes.windll.user32`/`.gdi32` at the given fakes --
    `raising=False` because `ctypes.windll` doesn't exist at all off
    Windows, and this suite runs on both.
    """
    monkeypatch.setattr(
        capture.ctypes, "windll", SimpleNamespace(user32=user32, gdi32=gdi32), raising=False
    )


class _FakeUser32Windows:
    """Stand-in for `ctypes.windll.user32`, covering what
    `WindowsWindowGeometryProvider` calls: `EnumWindows`, `IsWindowVisible`,
    `IsIconic`, `GetWindowRect`, `GetWindowTextLengthW`, `GetWindowTextW`,
    `GetClassNameW`, `MonitorFromWindow`, `GetMonitorInfoW`.

    `windows` is the list of `hwnd`/`visible`/`iconic`/`rect`/`title` dicts
    `EnumWindows` should hand to the caller's callback, one at a time, in
    the order given -- tests put them in the Z-order (topmost first) the
    real API would visit them in. `class_name` is optional and defaults to
    `""` (an ordinary application window, never one of
    `WindowsWindowGeometryProvider._SHELL_CLASS_NAMES`).

    `monitors` maps a `hwnd` to the `(left, top, right, bottom)` rect of
    the monitor it sits on (SNX-94's "larger than its own monitor" check)
    -- a `hwnd` missing from it gets a monitor large enough to contain any
    rect a test doesn't care about, so every test written before that
    check existed keeps working unchanged.
    """

    _DEFAULT_MONITOR_RECT = (-1_000_000, -1_000_000, 1_000_000, 1_000_000)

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
        target = ctypes.cast(rect_ref, ctypes.POINTER(capture._RECT)).contents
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

    def MonitorFromWindow(self, hwnd, _flags):
        # The real API returns an opaque HMONITOR; the hwnd itself is a
        # perfectly good, distinguishable stand-in since this fake never
        # has two windows share a monitor rect by aliasing handles.
        return hwnd

    def GetMonitorInfoW(self, hmonitor, info_ref):
        left, top, right, bottom = self._monitors.get(hmonitor, self._DEFAULT_MONITOR_RECT)
        target = ctypes.cast(info_ref, ctypes.POINTER(capture._MonitorInfo)).contents
        target.rcMonitor.left, target.rcMonitor.top = left, top
        target.rcMonitor.right, target.rcMonitor.bottom = right, bottom
        return 1


class _FakeDwmapi:
    """Stand-in for `ctypes.windll.dwmapi`'s one entry point
    `WindowsWindowGeometryProvider` calls, `DwmGetWindowAttribute`, for both
    attributes it asks about: `DWMWA_CLOAKED` and
    `DWMWA_EXTENDED_FRAME_BOUNDS`.

    `cloaked` maps hwnd -> truthy/falsy. `frame_bounds` maps hwnd -> an
    (left, top, right, bottom) tuple; a hwnd missing from it makes the
    extended-frame-bounds call fail (a non-zero HRESULT), the same as DWM
    itself refusing to answer -- exactly the case
    `WindowsWindowGeometryProvider._frame_bounds` falls back to
    `GetWindowRect` for.
    """

    def __init__(self, cloaked=None, frame_bounds=None):
        self._cloaked = cloaked or {}
        self._frame_bounds = frame_bounds or {}

    def DwmGetWindowAttribute(self, hwnd, attribute, out_ref, _size):
        if attribute == capture.WindowsWindowGeometryProvider._DWMWA_CLOAKED:
            target = ctypes.cast(out_ref, ctypes.POINTER(ctypes.c_int)).contents
            target.value = 1 if self._cloaked.get(hwnd) else 0
            return 0
        if attribute == capture.WindowsWindowGeometryProvider._DWMWA_EXTENDED_FRAME_BOUNDS:
            bounds = self._frame_bounds.get(hwnd)
            if bounds is None:
                return 1  # a failing HRESULT: DWM couldn't answer
            left, top, right, bottom = bounds
            target = ctypes.cast(out_ref, ctypes.POINTER(capture._RECT)).contents
            target.left, target.top, target.right, target.bottom = left, top, right, bottom
            return 0
        raise AssertionError(f"unexpected DwmGetWindowAttribute attribute {attribute!r}")


def _patch_windows_geometry_dll(monkeypatch, user32, dwmapi):
    """Points `capture.ctypes.windll.user32`/`.dwmapi` at the given fakes,
    the `WindowsWindowGeometryProvider` counterpart of `_patch_win32_dll`
    above. Also stands `ctypes.WINFUNCTYPE` in for
    `capture.ctypes.WINFUNCTYPE` when the suite runs off Windows, where the
    real one doesn't exist at all (it's defined only under `sys.platform ==
    "win32"` in the stdlib itself) -- `ctypes.CFUNCTYPE` builds the same
    kind of Python-callable function pointer and is available everywhere,
    which is all `_list_windows_uncached`'s enum callback needs from it in
    a test that never actually crosses into real Win32 code.
    """
    monkeypatch.setattr(
        capture.ctypes,
        "windll",
        SimpleNamespace(user32=user32, dwmapi=dwmapi),
        raising=False,
    )
    monkeypatch.setattr(capture.ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)


def _set_session_type(monkeypatch, session_type):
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


class TestFrameCrop:
    def test_crop_returns_a_frame_matching_the_requested_rect(self):
        frame = make_frame()
        rect = QRectF(10, 20, 30, 40)

        cropped = frame.crop(rect)

        assert isinstance(cropped, Frame)
        assert cropped.logical_origin == QPointF(rect.x(), rect.y())
        assert cropped.logical_size == QSizeF(rect.width(), rect.height())

    def test_crop_scales_independently_on_each_axis(self):
        # image is 2x logical width and 3x logical height: a uniform-scalar
        # implementation would get one of these two axes wrong.
        frame = make_frame(image_size=(400, 300), logical_size=(200, 100))
        rect = QRectF(10, 10, 20, 20)

        cropped = frame.crop(rect)

        assert cropped.image.width() == 40  # 20 * scale_x (2)
        assert cropped.image.height() == 60  # 20 * scale_y (3)

    def test_crop_on_virtual_desktop_with_negative_origin(self):
        # A monitor positioned above/left of the primary produces a virtual
        # desktop origin like (-1920, 0). A logical rect expressed in
        # absolute virtual-desktop coordinates must still crop the correct
        # image-local pixels.
        image = QImage(200, 100, QImage.Format.Format_RGB32)
        image.fill(qRgb(0, 0, 0))
        # Paint a distinctive block at image-local (10, 10)-(30, 30) so we
        # can confirm the crop grabbed the right pixels, not just the right
        # size.
        for x in range(10, 30):
            for y in range(10, 30):
                image.setPixelColor(x, y, qRgb(255, 0, 0))

        frame = Frame(
            image=image,
            logical_origin=QPointF(-1920, 0),
            logical_size=QSizeF(200, 100),
        )
        # Absolute logical rect: origin (-1920,0) + local (10,10) = (-1910, 10)
        rect = QRectF(-1910, 10, 20, 20)

        cropped = frame.crop(rect)

        assert cropped.image.width() == 20
        assert cropped.image.height() == 20
        assert cropped.image.pixelColor(0, 0) == image.pixelColor(10, 10)
        assert cropped.image.pixelColor(0, 0).red() == 255

    def test_cropping_to_nothing_is_nothing_and_not_the_whole_desktop(self):
        image = QImage(200, 100, QImage.Format.Format_RGB32)
        image.fill(0)
        frame = Frame(image=image, logical_origin=QPointF(0, 0), logical_size=QSizeF(200, 100))

        assert frame.crop(QRectF(50, 50, 0, 0)).image.isNull()
        assert frame.crop(QRectF(50, 50, 40, 0)).image.isNull()

    def test_crop_tiles_exactly_under_fractional_scaling(self):
        # At a fractional scale (1.25x, GNOME's common case) rounding a
        # rect's width independently of its x can put its right edge a
        # pixel away from where an adjacent rect's left edge rounds to.
        # Cropping two side-by-side rects must produce pixel widths that
        # sum to exactly the width of cropping their union — i.e. the
        # crops tile with no gap and no overlap.
        frame = make_frame(image_size=(125, 125), logical_size=(100, 100))
        left_rect = QRectF(3, 0, 7, 10)
        right_rect = QRectF(10, 0, 10, 10)
        combined_rect = QRectF(3, 0, 17, 10)

        left_crop = frame.crop(left_rect)
        right_crop = frame.crop(right_rect)
        combined_crop = frame.crop(combined_rect)

        assert (
            left_crop.image.width() + right_crop.image.width()
            == combined_crop.image.width()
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


class TestBackendRegistry:
    def test_available_filters_to_available_backends_only(self):
        available_backend = FakeBackend("a", True)
        unavailable_backend = FakeBackend("b", False, reason="no display")
        registry = BackendRegistry([available_backend, unavailable_backend])

        assert registry.available() == [available_backend]

    def test_capture_skips_a_failing_backend_and_tries_the_next(self):
        good_frame = make_frame()
        failing = FakeBackend("failing", True, capture_error=RuntimeError("boom"))
        succeeding = FakeBackend("succeeding", True, capture_result=good_frame)
        registry = BackendRegistry([failing, succeeding])

        result = registry.capture()

        assert result is good_frame

    def test_capture_raises_with_all_failures_when_every_backend_fails(self):
        first_error = RuntimeError("first boom")
        second_error = RuntimeError("second boom")
        registry = BackendRegistry(
            [
                FakeBackend("first", True, capture_error=first_error),
                FakeBackend("second", True, capture_error=second_error),
            ]
        )

        with pytest.raises(CaptureError) as excinfo:
            registry.capture()

        failures = excinfo.value.failures
        assert failures == [("first", first_error), ("second", second_error)]
        assert str(excinfo.value) == "all capture backends failed: first: first boom; second: second boom"

    def test_capture_names_a_wayland_package_when_no_backend_is_available(self, monkeypatch):
        # Pinned off Windows: this suite runs there too, and the advice
        # branches on sys.platform before it ever looks at session type.
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        registry = BackendRegistry([FakeBackend("b", False, reason="not a Wayland session")])

        with pytest.raises(CaptureError) as excinfo:
            registry.capture()

        assert excinfo.value.failures == []
        message = str(excinfo.value)
        assert message.startswith("no capture backend is available:")
        assert not message.rstrip().endswith(":")
        assert "grim" in message

    def test_capture_names_an_x11_package_when_no_backend_is_available(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        registry = BackendRegistry([FakeBackend("b", False, reason="not an X11 session")])

        with pytest.raises(CaptureError) as excinfo:
            registry.capture()

        assert excinfo.value.failures == []
        message = str(excinfo.value)
        assert message.startswith("no capture backend is available:")
        assert not message.rstrip().endswith(":")
        assert "maim" in message

    def test_capture_still_names_a_package_when_session_type_is_unknown(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.delenv("XDG_SESSION_TYPE", raising=False)
        registry = BackendRegistry([])

        with pytest.raises(CaptureError) as excinfo:
            registry.capture()

        message = str(excinfo.value)
        assert message.startswith("no capture backend is available:")
        assert not message.rstrip().endswith(":")
        assert "grim" in message and "maim" in message

    def test_capture_names_windows_not_grim_maim_or_apt_when_no_backend_is_available(
        self, monkeypatch
    ):
        # SNX-88: before this, a Windows failure fell through to
        # session-type-based advice (which always reads "unknown" there,
        # since XDG_SESSION_TYPE is a Linux/X11/Wayland concept) and told a
        # Windows user to `sudo apt install grim maim` -- advice for a
        # different OS entirely.
        monkeypatch.setattr(sys, "platform", "win32")
        registry = BackendRegistry([FakeBackend("b", False, reason="not running on Windows")])

        with pytest.raises(CaptureError) as excinfo:
            registry.capture()

        message = str(excinfo.value)
        assert message.startswith("no capture backend is available:")
        assert "Windows" in message
        assert "grim" not in message
        assert "maim" not in message
        assert "apt install" not in message


class TestDetectSessionType:
    def test_wayland(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert detect_session_type() == "wayland"

    def test_x11(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert detect_session_type() == "x11"

    def test_unset(self, monkeypatch):
        monkeypatch.delenv("XDG_SESSION_TYPE", raising=False)
        assert detect_session_type() == "unknown"

    def test_other_value(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "tty")
        assert detect_session_type() == "unknown"


class TestVirtualDesktopGeometry:
    def test_returns_union_of_screen_geometries(self, monkeypatch):
        screens = [
            _FakeScreen(QRect(0, 0, 800, 600)),
            _FakeScreen(QRect(800, 0, 1024, 768)),
        ]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        result = capture._virtual_desktop_geometry()

        assert result == QRectF(0, 0, 1824, 768)

    def test_qt_native_and_shell_out_backends_agree_on_the_geometry(self, monkeypatch):
        # Per PLAN.md review point 3: both backend families must derive
        # their logical origin/size from the same helper, not two
        # independently-written union loops that could drift apart.
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(capture.shutil, "which", lambda binary: f"/usr/bin/{binary}")
        screens = [_FakeScreen(QRect(-100, 0, 300, 200))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        monkeypatch.setattr(capture.subprocess, "run", _placeholder_png_writer())

        qt_frame = capture.QtNativeX11Backend().capture()
        maim_frame = capture.MaimBackend().capture()

        assert qt_frame.logical_origin == maim_frame.logical_origin == QPointF(-100, 0)
        assert qt_frame.logical_size == maim_frame.logical_size == QSizeF(300, 200)


class TestQtNativeX11Backend:
    def test_is_available_only_under_x11(self, monkeypatch):
        backend = capture.QtNativeX11Backend()

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.is_available() is True

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.is_available() is False

    def test_unavailable_reason_matches_availability(self, monkeypatch):
        backend = capture.QtNativeX11Backend()

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.unavailable_reason() is None

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.unavailable_reason() == "not an X11 session"

    def test_capture_covers_the_union_of_all_screens(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        screens = [
            _FakeScreen(QRect(0, 0, 100, 50)),
            _FakeScreen(QRect(100, 0, 80, 50)),
        ]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        frame = capture.QtNativeX11Backend().capture()

        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(180, 50)
        assert frame.image.width() == 180
        assert frame.image.height() == 50
        assert not frame.image.isNull()

    def test_capture_uses_the_primary_screens_ratio_not_each_screens_own(self, monkeypatch):
        # Locks in the "one session-wide ratio" design from PLAN.md's
        # review point 1: the second screen's own 1x ratio must not leak
        # into compositing just because it differs from the primary's.
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        screens = [
            _FakeScreen(QRect(0, 0, 100, 50), ratio=2.0),
            _FakeScreen(QRect(100, 0, 100, 50), ratio=1.0),
        ]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        frame = capture.QtNativeX11Backend().capture()

        # Virtual desktop is 200x50 logical; at the primary's 2x ratio the
        # composited image should be uniformly 400x100.
        assert frame.image.width() == 400
        assert frame.image.height() == 100


class TestShellOutX11Backends:
    BACKENDS = [
        (capture.MaimBackend, "maim"),
        (capture.ImportBackend, "import"),
        (capture.ScrotBackend, "scrot"),
    ]

    @pytest.mark.parametrize("backend_cls,binary", BACKENDS)
    def test_unavailable_when_binary_missing(self, monkeypatch, backend_cls, binary):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(capture.shutil, "which", lambda b: None)

        backend = backend_cls()

        assert backend.is_available() is False
        assert binary in backend.unavailable_reason()

    @pytest.mark.parametrize("backend_cls,binary", BACKENDS)
    def test_unavailable_off_x11_even_with_binary_present(self, monkeypatch, backend_cls, binary):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(capture.shutil, "which", lambda b: f"/usr/bin/{b}")

        backend = backend_cls()

        assert backend.is_available() is False
        assert backend.unavailable_reason() == "not an X11 session"

    @pytest.mark.parametrize("backend_cls,binary", BACKENDS)
    def test_available_when_x11_and_binary_present(self, monkeypatch, backend_cls, binary):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(capture.shutil, "which", lambda b: f"/usr/bin/{b}")

        assert backend_cls().is_available() is True
        assert backend_cls().unavailable_reason() is None

    @pytest.mark.parametrize("backend_cls,binary", BACKENDS)
    def test_capture_invokes_the_expected_binary_and_returns_a_frame(
        self, monkeypatch, backend_cls, binary
    ):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        recorded_argv = []

        def fake_run(argv, **kwargs):
            recorded_argv.append(argv)
            return _placeholder_png_writer()(argv, **kwargs)

        monkeypatch.setattr(capture.subprocess, "run", fake_run)

        frame = backend_cls().capture()

        assert recorded_argv[0][0] == binary
        assert recorded_argv[0][-1] != binary  # a real path argument, not just the binary
        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(50, 40)
        assert not frame.image.isNull()

    @pytest.mark.parametrize("backend_cls,binary", BACKENDS)
    def test_capture_raises_when_the_tool_exits_nonzero(self, monkeypatch, backend_cls, binary):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        def raising_run(argv, **kwargs):
            raise subprocess.CalledProcessError(1, argv)

        monkeypatch.setattr(capture.subprocess, "run", raising_run)

        with pytest.raises(subprocess.CalledProcessError):
            backend_cls().capture()

    def test_capture_cleans_up_its_temp_file_even_on_failure(self, monkeypatch):
        # Regression guard for the finally-block cleanup: a failing run
        # must not leave the temp path behind.
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        seen_paths = []

        def raising_run(argv, **kwargs):
            seen_paths.append(argv[-1])
            raise subprocess.CalledProcessError(1, argv)

        monkeypatch.setattr(capture.subprocess, "run", raising_run)

        with pytest.raises(subprocess.CalledProcessError):
            capture.MaimBackend().capture()

        assert not os.path.exists(seen_paths[0])


class TestX11RegistryOrdering:
    def test_registers_backends_in_the_required_order(self):
        registry = capture.build_x11_registry()

        assert [backend.name() for backend in registry] == [
            "qt-native",
            "maim",
            "import",
            "scrot",
        ]


class TestX11RegistryFailover:
    def test_capture_falls_through_past_failing_backends(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(capture.shutil, "which", lambda b: f"/usr/bin/{b}")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        monkeypatch.setattr(
            capture.QtNativeX11Backend,
            "capture",
            Mock(side_effect=RuntimeError("qt-native boom")),
        )
        monkeypatch.setattr(
            capture.MaimBackend, "capture", Mock(side_effect=RuntimeError("maim boom"))
        )
        monkeypatch.setattr(capture.subprocess, "run", _placeholder_png_writer())

        registry = capture.build_x11_registry()
        frame = registry.capture()

        assert isinstance(frame, Frame)


class TestHyprlandWindowGeometryProvider:
    CLIENTS = """[
      {"mapped":true,"hidden":false,"at":[1920,38],"size":[1200,800],
       "title":"Terminal","class":"ghostty","focusHistoryID":0},
      {"mapped":true,"hidden":false,"at":[4480,180],"size":[900,700],
       "title":"Browser","class":"chromium","focusHistoryID":1},
      {"mapped":true,"hidden":false,"at":[0,0],"size":[100,100],
       "title":"snipux","class":"snipux","focusHistoryID":2},
      {"mapped":true,"hidden":false,"visible":false,"at":[0,0],"size":[100,100],
       "title":"Hidden","class":"hidden","focusHistoryID":3},
      {"mapped":true,"hidden":false,"visible":true,"at":[0,0],"size":[1920,1080],
       "title":"omarchy-screensaver","class":"org.omarchy.screensaver","focusHistoryID":4}
    ]"""

    def _provider(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
        monkeypatch.setattr(capture.shutil, "which", lambda name: "/usr/bin/hyprctl")
        return capture.HyprlandWindowGeometryProvider()

    def test_lists_real_clients_in_stacking_order_and_excludes_snipux(self, monkeypatch):
        provider = self._provider(monkeypatch)
        monkeypatch.setattr(
            capture.subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(stdout=self.CLIENTS, returncode=0),
        )

        assert provider.list_windows() == [
            ("Terminal", QRectF(1920, 38, 1200, 800)),
            ("Browser", QRectF(4480, 180, 900, 700)),
        ]
        assert provider.window_named_at(QPointF(2000, 100)) == (
            "Terminal",
            QRectF(1920, 38, 1200, 800),
        )

    def test_reads_the_active_window(self, monkeypatch):
        provider = self._provider(monkeypatch)
        monkeypatch.setattr(
            capture.subprocess,
            "run",
            lambda *args, **kwargs: SimpleNamespace(
                stdout='{"at":[10,20],"size":[800,600],"title":"Editor"}',
                returncode=0,
            ),
        )

        assert provider.active_window() == ("Editor", QRectF(10, 20, 800, 600))

    def test_is_only_available_in_a_hyprland_wayland_session(self, monkeypatch):
        provider = self._provider(monkeypatch)
        assert provider.is_available()
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
        monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
        assert not provider.is_available()


class TestX11WindowGeometryProvider:
    WMCTRL_STDOUT = (
        "0x02c00003  0 1920 0   1024 768 host1 Firefox\n"
        "0x02c00007  0 100  200 640  480 host1 Terminal — bash\n"
    )

    def test_list_windows_parses_titles_and_geometry(self, monkeypatch):
        monkeypatch.setattr(capture.shutil, "which", lambda b: "/usr/bin/wmctrl")
        monkeypatch.setattr(
            capture.subprocess,
            "run",
            lambda *a, **k: Mock(stdout=self.WMCTRL_STDOUT, returncode=0),
        )

        windows = capture.X11WindowGeometryProvider().list_windows()

        assert windows == [
            ("Firefox", QRectF(1920, 0, 1024, 768)),
            ("Terminal — bash", QRectF(100, 200, 640, 480)),
        ]

    def test_list_windows_is_empty_when_wmctrl_missing(self, monkeypatch):
        monkeypatch.setattr(capture.shutil, "which", lambda b: None)

        assert capture.X11WindowGeometryProvider().list_windows() == []

    def test_list_windows_is_empty_when_wmctrl_fails(self, monkeypatch):
        monkeypatch.setattr(capture.shutil, "which", lambda b: "/usr/bin/wmctrl")

        def raising_run(*a, **k):
            raise subprocess.CalledProcessError(1, ["wmctrl"])

        monkeypatch.setattr(capture.subprocess, "run", raising_run)

        assert capture.X11WindowGeometryProvider().list_windows() == []

    def test_window_at_returns_the_containing_rect_or_none(self, monkeypatch):
        monkeypatch.setattr(capture.shutil, "which", lambda b: "/usr/bin/wmctrl")
        monkeypatch.setattr(
            capture.subprocess,
            "run",
            lambda *a, **k: Mock(stdout=self.WMCTRL_STDOUT, returncode=0),
        )
        provider = capture.X11WindowGeometryProvider()

        assert provider.window_at(QPointF(200, 300)) == QRectF(100, 200, 640, 480)
        assert provider.window_at(QPointF(5, 5)) is None

    def test_window_at_reuses_cached_list_within_the_cache_window(self, monkeypatch):
        # overlay.py's window mode calls window_at() once per mouseMoveEvent
        # — far more often than a process can be spawned and reaped — so a
        # burst of calls close together in time must not spawn `wmctrl`
        # more than once, or hover-highlight would stutter behind the
        # cursor (see REVIEW.md).
        monkeypatch.setattr(capture.shutil, "which", lambda b: "/usr/bin/wmctrl")
        run = Mock(return_value=Mock(stdout=self.WMCTRL_STDOUT, returncode=0))
        monkeypatch.setattr(capture.subprocess, "run", run)
        clock = [100.0]
        monkeypatch.setattr(capture.time, "monotonic", lambda: clock[0])
        provider = capture.X11WindowGeometryProvider()

        provider.window_at(QPointF(200, 300))
        clock[0] += 0.05
        provider.window_at(QPointF(5, 5))
        clock[0] += 0.05
        provider.window_at(QPointF(1920, 0))

        assert run.call_count == 1

    def test_list_windows_refetches_once_the_cache_expires(self, monkeypatch):
        monkeypatch.setattr(capture.shutil, "which", lambda b: "/usr/bin/wmctrl")
        run = Mock(return_value=Mock(stdout=self.WMCTRL_STDOUT, returncode=0))
        monkeypatch.setattr(capture.subprocess, "run", run)
        clock = [100.0]
        monkeypatch.setattr(capture.time, "monotonic", lambda: clock[0])
        provider = capture.X11WindowGeometryProvider()

        provider.list_windows()
        clock[0] += capture.X11WindowGeometryProvider._CACHE_SECONDS + 0.01
        provider.list_windows()

        assert run.call_count == 2

    def test_is_available_requires_x11_and_the_binary(self, monkeypatch):
        provider = capture.X11WindowGeometryProvider()

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(capture.shutil, "which", lambda b: "/usr/bin/wmctrl")
        assert provider.is_available() is True

        monkeypatch.setattr(capture.shutil, "which", lambda b: None)
        assert provider.is_available() is False

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(capture.shutil, "which", lambda b: "/usr/bin/wmctrl")
        assert provider.is_available() is False


WAYLAND_ONLY_BACKENDS = [
    capture.GrimBackend,
    capture.PortalScreenshotBackend,
    capture.GnomeShellHelperBackend,
]

NOT_WAYLAND_SESSION_TYPES = ["x11", None]  # None means XDG_SESSION_TYPE unset


class TestWaylandBackendsRequireWaylandSession:
    """Covers "Wayland backends report unavailable when detect_session_type()
    is not 'wayland'" directly for each backend, rather than relying on one
    shared assumption — with grim/D-Bus mocked as present so the session
    type is provably the only thing gating availability here.
    """

    @pytest.mark.parametrize("backend_cls", WAYLAND_ONLY_BACKENDS)
    @pytest.mark.parametrize("session_type", NOT_WAYLAND_SESSION_TYPES)
    def test_unavailable_when_not_wayland(self, monkeypatch, backend_cls, session_type):
        _set_session_type(monkeypatch, session_type)
        monkeypatch.setattr(capture.shutil, "which", lambda b: f"/usr/bin/{b}")

        assert backend_cls().is_available() is False


class TestGrimBackend:
    def test_unavailable_when_binary_missing(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(capture.shutil, "which", lambda b: None)

        backend = capture.GrimBackend()

        assert backend.is_available() is False
        assert "grim" in backend.unavailable_reason()

    def test_unavailable_off_wayland_even_with_binary_present(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(capture.shutil, "which", lambda b: f"/usr/bin/{b}")

        backend = capture.GrimBackend()

        assert backend.is_available() is False
        assert backend.unavailable_reason() == "not a Wayland session"

    def test_available_when_wayland_and_binary_present(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(capture.shutil, "which", lambda b: f"/usr/bin/{b}")

        backend = capture.GrimBackend()

        assert backend.is_available() is True
        assert backend.unavailable_reason() is None

    def test_capture_invokes_grim_and_returns_a_frame(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        recorded = []

        def fake_run(argv, **kwargs):
            recorded.append((argv, kwargs))
            # 2x2 raw PPM: the header, then three bytes per pixel.
            return Mock(returncode=0, stdout=b"P6\n2 2\n255\n" + bytes(range(12)))

        monkeypatch.setattr(capture.subprocess, "run", fake_run)

        frame = capture.GrimBackend().capture()

        argv, kwargs = recorded[0]
        # Raw PPM to stdout: no PNG compression and no temp file per snip.
        assert argv == ["grim", "-t", "ppm", "-"]
        assert kwargs["capture_output"] is True
        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(50, 40)
        assert frame.image.size().width() == 2 and frame.image.size().height() == 2

    def test_capture_reports_a_failing_grim(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        def raising_run(argv, **kwargs):
            raise subprocess.CalledProcessError(1, argv)

        monkeypatch.setattr(capture.subprocess, "run", raising_run)

        with pytest.raises(subprocess.CalledProcessError):
            capture.GrimBackend().capture()

    def test_capture_rejects_output_qt_cannot_read(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        monkeypatch.setattr(
            capture.subprocess, "run", lambda argv, **kw: Mock(returncode=0, stdout=b"junk")
        )

        with pytest.raises(RuntimeError, match="unreadable"):
            capture.GrimBackend().capture()


class _NamedScreen(_FakeScreen):
    def __init__(self, name: str, geometry: QRect):
        super().__init__(geometry)
        self._name = name

    def name(self) -> str:
        return self._name


def _ppm(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    return f"P6\n{width} {height}\n255\n".encode() + bytes(rgb) * (width * height)


class _FakeGrim:
    """What `subprocess.Popen(["grim", ..., "-o", NAME, "-"])` hands back."""

    def __init__(self, data: bytes, returncode: int = 0):
        self._data = data
        self._returncode = returncode
        self.returncode = None

    def communicate(self, timeout=None):
        self.returncode = self._returncode
        return self._data, None

    def poll(self):
        return self.returncode


class TestGrimPerOutput:
    """Several monitors are grabbed by one grim each, at once, and laid out
    here -- about half the time of one grim compositing them itself."""

    def _two_screens(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        # A monitor at (0, 10) and a taller one to its right, as on a real
        # desk: the layout has a hole above the first.
        screens = [
            _NamedScreen("DP-1", QRect(0, 10, 4, 2)),
            _NamedScreen("HDMI-A-1", QRect(4, 0, 6, 4)),
        ]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

    def test_each_output_is_grabbed_and_placed_where_its_screen_is(self, monkeypatch):
        self._two_screens(monkeypatch)
        outputs = {"DP-1": _ppm(4, 2, (200, 0, 0)), "HDMI-A-1": _ppm(6, 4, (0, 0, 200))}
        started = []

        def popen(argv, **kwargs):
            started.append(argv)
            return _FakeGrim(outputs[argv[argv.index("-o") + 1]])

        monkeypatch.setattr(capture.subprocess, "Popen", popen)
        monkeypatch.setattr(
            capture.subprocess, "run", Mock(side_effect=AssertionError("single grab used"))
        )

        frame = capture.GrimBackend().capture()

        assert sorted(started) == [
            ["grim", "-t", "ppm", "-o", "DP-1", "-"],
            ["grim", "-t", "ppm", "-o", "HDMI-A-1", "-"],
        ]
        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(10, 12)
        assert (frame.image.width(), frame.image.height()) == (10, 12)
        assert QColor(frame.image.pixel(1, 10)).red() == 200
        assert QColor(frame.image.pixel(5, 1)).blue() == 200
        # Where no monitor is: black, as grim's own composite has it.
        assert QColor(frame.image.pixel(1, 1)) == QColor(0, 0, 0)

    def test_a_scaled_desktop_is_laid_out_in_physical_pixels(self, monkeypatch):
        self._two_screens(monkeypatch)
        outputs = {"DP-1": _ppm(8, 4, (200, 0, 0)), "HDMI-A-1": _ppm(12, 8, (0, 0, 200))}
        monkeypatch.setattr(
            capture.subprocess,
            "Popen",
            lambda argv, **kw: _FakeGrim(outputs[argv[argv.index("-o") + 1]]),
        )

        frame = capture.GrimBackend().capture()

        assert frame.logical_size == QSizeF(10, 12)
        assert (frame.image.width(), frame.image.height()) == (20, 24)
        assert QColor(frame.image.pixel(2, 21)).red() == 200

    def _single_grab(self, monkeypatch):
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            return Mock(returncode=0, stdout=_ppm(10, 12, (0, 200, 0)))

        monkeypatch.setattr(capture.subprocess, "run", run)
        return calls

    def test_one_failed_output_falls_back_to_the_single_grab(self, monkeypatch):
        self._two_screens(monkeypatch)
        started = []

        def popen(argv, **kwargs):
            started.append(argv)
            failed = argv[argv.index("-o") + 1] == "DP-1"
            return _FakeGrim(b"" if failed else _ppm(6, 4, (0, 0, 200)), 1 if failed else 0)

        monkeypatch.setattr(capture.subprocess, "Popen", popen)
        calls = self._single_grab(monkeypatch)
        backend = capture.GrimBackend()

        frame = backend.capture()

        assert calls == [["grim", "-t", "ppm", "-"]]
        assert QColor(frame.image.pixel(1, 1)).green() == 200

        # And that layout is not tried per output again on the next snip.
        started.clear()
        backend.capture()
        assert started == []

    def test_screens_at_different_scales_fall_back_to_the_single_grab(self, monkeypatch):
        self._two_screens(monkeypatch)
        outputs = {"DP-1": _ppm(8, 4, (200, 0, 0)), "HDMI-A-1": _ppm(6, 4, (0, 0, 200))}
        monkeypatch.setattr(
            capture.subprocess,
            "Popen",
            lambda argv, **kw: _FakeGrim(outputs[argv[argv.index("-o") + 1]]),
        )
        calls = self._single_grab(monkeypatch)

        capture.GrimBackend().capture()

        assert calls == [["grim", "-t", "ppm", "-"]]

    def test_a_grim_that_cannot_start_falls_back_to_the_single_grab(self, monkeypatch):
        self._two_screens(monkeypatch)
        monkeypatch.setattr(
            capture.subprocess, "Popen", Mock(side_effect=OSError("no grim"))
        )
        calls = self._single_grab(monkeypatch)

        capture.GrimBackend().capture()

        assert calls == [["grim", "-t", "ppm", "-"]]

    def test_unnamed_screens_use_the_single_grab(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [_FakeScreen(QRect(0, 0, 4, 2)), _FakeScreen(QRect(4, 0, 6, 4))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        monkeypatch.setattr(
            capture.subprocess, "Popen", Mock(side_effect=AssertionError("per output"))
        )
        calls = self._single_grab(monkeypatch)

        capture.GrimBackend().capture()

        assert calls == [["grim", "-t", "ppm", "-"]]


class TestHyprlandActiveWindowCache:
    def test_overlays_built_together_share_one_hyprctl_query(self, monkeypatch):
        provider = capture.HyprlandWindowGeometryProvider()
        clock = [10.0]
        monkeypatch.setattr(capture.time, "monotonic", lambda: clock[0])
        calls = []

        def query(command):
            calls.append(command)
            return {"title": "term", "class": "kitty", "at": [0, 0], "size": [100, 50]}

        monkeypatch.setattr(provider, "_query", query)

        # One overlay per screen, all built before snipux is on screen.
        answers = [provider.active_window() for _ in range(3)]
        assert calls == ["activewindow"]
        assert answers[0] == ("term", QRectF(0, 0, 100, 50))

        # The next snip asks again: focus will have moved by then.
        clock[0] += 3.0
        provider.active_window()
        assert calls == ["activewindow", "activewindow"]


class TestPortalScreenshotBackend:
    def test_is_available_only_under_wayland(self, monkeypatch):
        backend = capture.PortalScreenshotBackend()

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.is_available() is True

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.is_available() is False

    def test_unavailable_reason_matches_availability(self, monkeypatch):
        backend = capture.PortalScreenshotBackend()

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.unavailable_reason() is None

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.unavailable_reason() == "not a Wayland session"

    def test_subscribe_happens_before_send_request(self, monkeypatch, tmp_path):
        # The acceptance criterion this backend exists for: a fast-replying
        # portal's Response signal must never be able to arrive before this
        # backend has started listening for it.
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        order = []

        fake_filter_handle = Mock()
        fake_filter_handle.queue = Mock()

        def fake_subscribe(self, connection, request_path):
            order.append("subscribe")
            return fake_filter_handle

        def fake_send_request(self, connection, handle_token):
            order.append("send_request")

        monkeypatch.setattr(capture.PortalScreenshotBackend, "_subscribe", fake_subscribe)
        monkeypatch.setattr(
            capture.PortalScreenshotBackend, "_send_request", fake_send_request
        )

        image_path = tmp_path / "shot.png"
        _write_placeholder_png(str(image_path))
        response = Mock(body=(0, {"uri": ("s", image_path.as_uri())}))
        fake_connection = Mock(unique_name=":1.23")
        fake_connection.recv_until_filtered = Mock(return_value=response)
        monkeypatch.setattr(capture, "open_dbus_connection", lambda bus: fake_connection)

        frame = capture.PortalScreenshotBackend().capture()

        assert order == ["subscribe", "send_request"]
        assert isinstance(frame, Frame)

    def test_capture_builds_a_frame_from_the_response_signal(self, monkeypatch, tmp_path):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        image_path = tmp_path / "shot.png"
        _write_placeholder_png(str(image_path))
        response = Mock(body=(0, {"uri": ("s", image_path.as_uri())}))

        fake_connection = Mock(unique_name=":1.42")
        fake_filter_handle = Mock()
        fake_filter_handle.queue = Mock()
        fake_connection.filter = Mock(return_value=fake_filter_handle)
        fake_connection.recv_until_filtered = Mock(return_value=response)
        monkeypatch.setattr(capture, "open_dbus_connection", lambda bus: fake_connection)

        frame = capture.PortalScreenshotBackend().capture()

        assert fake_connection.filter.called
        assert fake_connection.send.called
        assert fake_connection.close.called
        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(50, 40)
        assert not frame.image.isNull()

    def _answer_with(self, monkeypatch, path):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        connection = Mock(unique_name=":1.42")
        connection.filter = Mock(return_value=Mock(queue=Mock()))
        connection.recv_until_filtered = Mock(
            return_value=Mock(body=(0, {"uri": ("s", path.as_uri())}))
        )
        monkeypatch.setattr(capture, "open_dbus_connection", lambda bus: connection)

    def test_the_file_the_portal_left_behind_is_removed_once_read(self, monkeypatch, tmp_path):
        path = tmp_path / "Screenshot.png"
        _write_placeholder_png(str(path))
        self._answer_with(monkeypatch, path)

        frame = capture.PortalScreenshotBackend().capture()

        assert not frame.image.isNull()
        assert not path.exists()

    def test_a_file_older_than_the_request_is_left_alone(self, monkeypatch, tmp_path):
        path = tmp_path / "holiday.png"
        _write_placeholder_png(str(path))
        hour_ago = time.time() - 3600
        os.utime(path, (hour_ago, hour_ago))
        self._answer_with(monkeypatch, path)

        assert not capture.PortalScreenshotBackend().capture().image.isNull()
        assert path.exists()

    @pytest.mark.skipif(sys.platform == "win32", reason="making a link needs a privilege")
    def test_a_link_is_left_alone_and_so_is_what_it_points_at(self, monkeypatch, tmp_path):
        real = tmp_path / "real.png"
        _write_placeholder_png(str(real))
        link = tmp_path / "link.png"
        link.symlink_to(real)
        self._answer_with(monkeypatch, link)

        assert not capture.PortalScreenshotBackend().capture().image.isNull()
        assert link.is_symlink() and real.exists()

    def test_a_file_that_cannot_be_removed_costs_the_capture_nothing(
        self, monkeypatch, tmp_path
    ):
        path = tmp_path / "Screenshot.png"
        _write_placeholder_png(str(path))
        self._answer_with(monkeypatch, path)
        monkeypatch.setattr(capture.os, "remove", Mock(side_effect=PermissionError("no")))
        monkeypatch.setattr(capture.log, "note", lambda text: None)

        assert not capture.PortalScreenshotBackend().capture().image.isNull()

    def test_capture_sends_modal_false_so_a_windowless_caller_still_gets_a_dialog(
        self, monkeypatch, tmp_path
    ):
        # SNX-67: a process the keybinding just spawned has no window yet,
        # so it has no parent to hand the portal for a *modal* dialog. If
        # the request leaves `modal` at the spec default (true), GNOME's
        # portal backend refuses without ever showing the dialog. Asserting
        # the actual option sent is what pins this down, rather than just
        # trusting a comment.
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        image_path = tmp_path / "shot.png"
        _write_placeholder_png(str(image_path))
        response = Mock(body=(0, {"uri": ("s", image_path.as_uri())}))

        fake_connection = Mock(unique_name=":1.42")
        fake_filter_handle = Mock()
        fake_filter_handle.queue = Mock()
        fake_connection.filter = Mock(return_value=fake_filter_handle)
        fake_connection.recv_until_filtered = Mock(return_value=response)
        monkeypatch.setattr(capture, "open_dbus_connection", lambda bus: fake_connection)

        capture.PortalScreenshotBackend().capture()

        sent_message = fake_connection.send.call_args[0][0]
        _parent_window, options = sent_message.body
        assert options["modal"] == ("b", False)
        assert options["interactive"] == ("b", False)

    @pytest.mark.parametrize(
        "response_code,expected_text",
        [
            (1, "cancelled"),
            (2, "response code 2"),
            (3, "response code 3"),
        ],
    )
    def test_capture_raises_when_response_code_is_nonzero(
        self, monkeypatch, response_code, expected_text
    ):
        # response code 1 = user cancelled, 2 = other error (and anything
        # else the spec doesn't define falls in with 2). Either way
        # `results` carries no "uri", so this must fail with a clear
        # RuntimeError rather than a bare KeyError on results["uri"] — and
        # cancelled vs. error must read as distinct messages, each telling
        # the user what to do about it, not a real portal being involved.
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")

        response = Mock(body=(response_code, {}))
        fake_connection = Mock(unique_name=":1.42")
        fake_filter_handle = Mock()
        fake_filter_handle.queue = Mock()
        fake_connection.filter = Mock(return_value=fake_filter_handle)
        fake_connection.recv_until_filtered = Mock(return_value=response)
        monkeypatch.setattr(capture, "open_dbus_connection", lambda bus: fake_connection)

        with pytest.raises(RuntimeError, match=expected_text):
            capture.PortalScreenshotBackend().capture()

        assert fake_connection.close.called

    def test_cancelled_and_error_messages_are_distinct_and_actionable(self, monkeypatch):
        # Belt-and-braces on top of the parametrized test above: cancelled
        # tells the user to retry and approve the prompt, while an error
        # points at the portal installation instead — mixing those up would
        # send a cancelled user chasing a package install that isn't broken.
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")

        def make_connection(response_code):
            response = Mock(body=(response_code, {}))
            fake_connection = Mock(unique_name=":1.42")
            fake_filter_handle = Mock()
            fake_filter_handle.queue = Mock()
            fake_connection.filter = Mock(return_value=fake_filter_handle)
            fake_connection.recv_until_filtered = Mock(return_value=response)
            return fake_connection

        monkeypatch.setattr(
            capture, "open_dbus_connection", lambda bus: make_connection(1)
        )
        with pytest.raises(RuntimeError) as cancelled_excinfo:
            capture.PortalScreenshotBackend().capture()

        monkeypatch.setattr(
            capture, "open_dbus_connection", lambda bus: make_connection(2)
        )
        with pytest.raises(RuntimeError) as error_excinfo:
            capture.PortalScreenshotBackend().capture()

        cancelled_message = str(cancelled_excinfo.value)
        error_message = str(error_excinfo.value)
        assert cancelled_message != error_message
        assert "press the shortcut again" in cancelled_message
        assert "xdg-desktop-portal" in error_message


class TestGnomeShellHelperBackend:
    @staticmethod
    def _shell_owner_connection(monkeypatch, owned=True):
        reply = Mock(body=(owned,))
        reply.header.message_type = jeepney.MessageType.method_return
        connection = Mock()
        connection.send_and_get_reply.return_value = reply
        monkeypatch.setattr(capture, "open_dbus_connection", lambda bus: connection)
        return connection

    def test_is_available_only_under_wayland(self, monkeypatch):
        backend = capture.GnomeShellHelperBackend()
        self._shell_owner_connection(monkeypatch)

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.is_available() is True

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.is_available() is False

    def test_unavailable_reason_matches_availability(self, monkeypatch):
        backend = capture.GnomeShellHelperBackend()
        self._shell_owner_connection(monkeypatch)

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert backend.unavailable_reason() is None

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.unavailable_reason() == "not a Wayland session"

    def test_unavailable_when_gnome_shell_has_no_session_bus_owner(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        self._shell_owner_connection(monkeypatch, owned=False)

        backend = capture.GnomeShellHelperBackend()

        assert backend.is_available() is False
        assert "not running" in backend.unavailable_reason()

    def test_capture_returns_a_frame_when_screenshot_succeeds(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        def fake_send_and_get_reply(message):
            # The filename this backend supplied is the call's last arg;
            # write the placeholder there so the backend's own QImage load
            # succeeds, exactly like the shell-out backends' fake_run does.
            path = message.body[-1]
            _write_placeholder_png(path)
            return Mock(body=(True, path))

        fake_connection = Mock()
        fake_connection.send_and_get_reply = Mock(side_effect=fake_send_and_get_reply)
        monkeypatch.setattr(capture, "open_dbus_connection", lambda bus: fake_connection)

        frame = capture.GnomeShellHelperBackend().capture()

        assert frame.logical_origin == QPointF(0, 0)
        assert frame.logical_size == QSizeF(50, 40)
        assert not frame.image.isNull()
        assert fake_connection.close.called

    def test_capture_raises_when_screenshot_reports_failure(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        fake_connection = Mock()
        fake_connection.send_and_get_reply = Mock(return_value=Mock(body=(False, "")))
        monkeypatch.setattr(capture, "open_dbus_connection", lambda bus: fake_connection)

        with pytest.raises(RuntimeError):
            capture.GnomeShellHelperBackend().capture()

    def test_capture_cleans_up_its_temp_file_on_success_and_on_failure(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        screens = [_FakeScreen(QRect(0, 0, 50, 40))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        seen_paths = []

        def fake_send_and_get_reply_success(message):
            path = message.body[-1]
            seen_paths.append(path)
            _write_placeholder_png(path)
            return Mock(body=(True, path))

        fake_connection = Mock()
        fake_connection.send_and_get_reply = Mock(side_effect=fake_send_and_get_reply_success)
        monkeypatch.setattr(capture, "open_dbus_connection", lambda bus: fake_connection)

        capture.GnomeShellHelperBackend().capture()

        assert not os.path.exists(seen_paths[0])

        def fake_send_and_get_reply_failure(message):
            path = message.body[-1]
            seen_paths.append(path)
            return Mock(body=(False, path))

        fake_connection.send_and_get_reply = Mock(side_effect=fake_send_and_get_reply_failure)

        with pytest.raises(RuntimeError):
            capture.GnomeShellHelperBackend().capture()

        assert not os.path.exists(seen_paths[1])


class TestGnomeShellHelperBackendAnswers:
    """What current GNOME Shells actually answer, measured on GNOME 46: the
    Screenshot service refuses callers not on its allowlist, and the old
    address has no such method at all."""

    @staticmethod
    def _error(text):
        reply = Mock(body=(text,))
        reply.header.message_type = jeepney.MessageType.error
        return reply

    def _backend(self, monkeypatch, replies):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(
            capture, "QGuiApplication", _FakeQGuiApplication([_FakeScreen(QRect(0, 0, 50, 40))])
        )
        sent = []

        def reply(message):
            sent.append(message)
            answer = replies[len(sent) - 1]
            return answer if isinstance(answer, Mock) else answer(message)

        connection = Mock()
        connection.send_and_get_reply = Mock(side_effect=reply)
        monkeypatch.setattr(capture, "open_dbus_connection", lambda bus: connection)
        return capture.GnomeShellHelperBackend(), sent

    def test_a_refusal_is_read_as_one_and_every_answer_is_named(self, monkeypatch):
        backend, _sent = self._backend(monkeypatch, [
            self._error("Screenshot is not allowed"),
            self._error("No such method \u201cScreenshot\u201d"),
        ])

        with pytest.raises(RuntimeError) as raised:
            backend.capture()

        message = str(raised.value)
        assert "Screenshot is not allowed" in message
        assert "No such method" in message
        assert "unpack" not in message

    def test_the_current_address_is_asked_first(self, monkeypatch):
        backend, sent = self._backend(monkeypatch, [
            self._error("Screenshot is not allowed"),
            self._error("No such method"),
        ])

        with pytest.raises(RuntimeError):
            backend.capture()

        assert sent[0].header.fields[HeaderFields.destination] == "org.gnome.Shell.Screenshot"
        assert sent[0].header.fields[HeaderFields.path] == "/org/gnome/Shell/Screenshot"

    def test_an_older_shell_that_answers_the_old_address_still_works(self, monkeypatch):
        def succeed(message):
            path = message.body[-1]
            _write_placeholder_png(path)
            return Mock(body=(True, path))

        backend, _sent = self._backend(
            monkeypatch, [self._error("The name is not activatable"), succeed]
        )

        frame = backend.capture()

        assert not frame.image.isNull()


class TestPortalRefusalSaysWhatToDo:
    def test_a_refused_request_points_at_the_permission_prompt_first(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(
            capture, "QGuiApplication", _FakeQGuiApplication([_FakeScreen(QRect(0, 0, 50, 40))])
        )
        connection = Mock(unique_name=":1.23")
        connection.recv_until_filtered = Mock(return_value=Mock(body=(2, {})))
        monkeypatch.setattr(capture, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError) as raised:
            capture.PortalScreenshotBackend().capture()

        assert "allow" in str(raised.value)


class TestWaylandRegistryOrdering:
    def test_registers_backends_in_the_required_order(self):
        registry = capture.build_wayland_registry()

        assert [backend.name() for backend in registry] == [
            "grim",
            "portal",
            "gnome-shell-helper",
        ]


class TestWaylandRegistryFailover:
    def test_capture_falls_through_past_failing_backends(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(capture.shutil, "which", lambda b: f"/usr/bin/{b}")
        good_frame = make_frame()
        monkeypatch.setattr(
            capture.GrimBackend, "capture", Mock(side_effect=RuntimeError("grim boom"))
        )
        monkeypatch.setattr(
            capture.PortalScreenshotBackend,
            "capture",
            Mock(side_effect=RuntimeError("portal boom")),
        )
        monkeypatch.setattr(
            capture.GnomeShellHelperBackend, "capture", Mock(return_value=good_frame)
        )
        monkeypatch.setattr(
            capture.GnomeShellHelperBackend, "is_available", lambda self: True
        )

        registry = capture.build_wayland_registry()
        frame = registry.capture()

        assert frame is good_frame


class TestXwininfoWindowGeometryProvider:
    """Window mode's fallback for X11 sessions without `wmctrl`.

    `wmctrl` is not installed by default on Ubuntu, so without this the mode
    was in the menu, picking it did nothing visible, and the only clue was a
    toast -- indistinguishable from the feature being broken.
    """

    SAMPLE = (
        '  0x3400011 "Terminal": ("terminal" "Terminal")  866x629+10+20  +504+215\n'
        '  0x400007 "mutter guard window": ()  6400x1440+0+0  +0+0\n'
        '  0x2200004 "tiny": ()  1x1+0+0  +0+0\n'
        '  0x2200005 "Brave": ("brave" "Brave")  1920x1080+0+0  +0+201\n'
    )

    def _provider(self, monkeypatch, stdout=SAMPLE):
        provider = capture.XwininfoWindowGeometryProvider()
        monkeypatch.setattr(capture.shutil, "which", lambda name: "/usr/bin/xwininfo")
        monkeypatch.setattr(
            capture.subprocess, "run",
            lambda *a, **k: SimpleNamespace(stdout=stdout, returncode=0),
        )
        return provider

    def test_it_reads_absolute_geometry(self, monkeypatch):
        provider = self._provider(monkeypatch)

        windows = dict(provider.list_windows())

        assert windows["Terminal"] == QRectF(504, 215, 866, 629)

    def test_the_compositors_backdrop_is_not_a_window(self, monkeypatch):
        # It spans the whole desktop and sits above everything, so left in
        # the list it would be the answer to every hover.
        provider = self._provider(monkeypatch)

        assert "mutter guard window" not in dict(provider.list_windows())

    def test_helper_windows_are_dropped(self, monkeypatch):
        provider = self._provider(monkeypatch)

        assert "tiny" not in dict(provider.list_windows())

    # -- what counts as a window ----------------------------------------
    #
    # `xwininfo -root -children` is every direct child of the root, which is
    # a far wider net than "windows a user might capture". On a stock GNOME
    # desktop it returns three `Desktop Icons` windows -- one per monitor,
    # each covering its whole monitor *including* the shell bar -- so
    # hovering empty desktop offered the entire monitor as a window to
    # record. Reported as "why is it showing this region as a window? its
    # not a window".

    CLIENTS = "_NET_CLIENT_LIST(WINDOW): window id # 0x3400011, 0x2200005\n"

    def _routed(self, monkeypatch, *, children, clients=CLIENTS, types=None):
        """A `subprocess.run` that answers per command, so a test can tell
        the window list apart from the two `xprop` queries -- the existing
        fixture answers every call with the same stdout, which would let
        either filter pass without doing anything.
        """
        types = types or {}

        def run(argv, *a, **k):
            if argv[0] == "xwininfo":
                return SimpleNamespace(stdout=children, returncode=0)
            if argv[:2] == ["xprop", "-root"]:
                return SimpleNamespace(stdout=clients, returncode=0)
            if argv[:2] == ["xprop", "-id"]:
                kind = types.get(argv[2], "_NET_WM_WINDOW_TYPE_NORMAL")
                return SimpleNamespace(
                    stdout=f"_NET_WM_WINDOW_TYPE(ATOM) = {kind}\n", returncode=0
                )
            raise AssertionError(f"unexpected command {argv!r}")

        monkeypatch.setattr(capture.shutil, "which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr(capture.subprocess, "run", run)
        return capture.XwininfoWindowGeometryProvider()

    def test_a_window_the_manager_does_not_list_is_not_offered(self, monkeypatch):
        # 200x200 helpers named after their app are real X children and are
        # not applications.
        children = self.SAMPLE + (
            '  0x9900001 "brave": ("brave" "Brave")  200x200+0+0  +0+0\n'
        )
        provider = self._routed(monkeypatch, children=children)

        assert "brave" not in dict(provider.list_windows())
        assert "Terminal" in dict(provider.list_windows())

    def test_the_desktop_is_not_a_window_even_though_it_is_managed(self, monkeypatch):
        # GNOME's desktop is a genuine managed window, so the client list
        # alone does not exclude it -- `_NET_WM_WINDOW_TYPE` does.
        children = self.SAMPLE + (
            '  0x2600003 "Desktop Icons 1": ("gjs" "Gjs")  1920x1080+0+0  +0+201\n'
        )
        provider = self._routed(
            monkeypatch,
            children=children,
            clients="_NET_CLIENT_LIST(WINDOW): window id # 0x3400011, 0x2600003\n",
            types={"0x2600003": "_NET_WM_WINDOW_TYPE_DESKTOP"},
        )

        assert "Desktop Icons 1" not in dict(provider.list_windows())

    def test_a_windows_type_is_asked_once_not_once_per_hover(self, monkeypatch):
        # `list_windows()` runs on every pointer move in Window mode, and a
        # window's type never changes.
        asked = []

        def run(argv, *a, **k):
            if argv[0] == "xwininfo":
                return SimpleNamespace(stdout=self.SAMPLE, returncode=0)
            if argv[:2] == ["xprop", "-root"]:
                return SimpleNamespace(stdout=self.CLIENTS, returncode=0)
            asked.append(argv[2])
            return SimpleNamespace(
                stdout="_NET_WM_WINDOW_TYPE(ATOM) = _NET_WM_WINDOW_TYPE_NORMAL\n",
                returncode=0,
            )

        monkeypatch.setattr(capture.shutil, "which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr(capture.subprocess, "run", run)
        provider = capture.XwininfoWindowGeometryProvider()

        provider.list_windows()
        first = len(asked)
        provider._cache = None
        provider.list_windows()

        assert first > 0
        assert len(asked) == first

    def test_ids_are_compared_on_value_not_spelling(self, monkeypatch):
        # xprop pads to 0x03400011 where xwininfo prints 0x3400011, and
        # comparing the two spellings finds nothing at all.
        provider = self._routed(
            monkeypatch,
            children=self.SAMPLE,
            clients="_NET_CLIENT_LIST(WINDOW): window id # 0x03400011\n",
        )

        assert "Terminal" in dict(provider.list_windows())

    def test_without_xprop_the_old_weaker_filtering_still_applies(self, monkeypatch):
        # A window manager that publishes no client list is not one where
        # every window is unmanaged -- offering nothing would be worse than
        # offering too much.
        monkeypatch.setattr(
            capture.shutil, "which",
            lambda name: None if name == "xprop" else f"/usr/bin/{name}",
        )
        monkeypatch.setattr(
            capture.subprocess, "run",
            lambda *a, **k: SimpleNamespace(stdout=self.SAMPLE, returncode=0),
        )
        provider = capture.XwininfoWindowGeometryProvider()

        windows = dict(provider.list_windows())

        assert "Terminal" in windows
        assert "tiny" not in windows  # the size floor still runs

    def test_the_topmost_window_wins_a_hover(self, monkeypatch):
        # xwininfo lists children bottom-of-stack first, so the list has to
        # be reversed or a hover resolves to whatever is underneath.
        provider = self._provider(monkeypatch)

        assert provider.list_windows()[0][0] == "Brave"

    def test_a_miss_returns_none(self, monkeypatch):
        provider = self._provider(monkeypatch)

        assert provider.window_at(QPointF(99999, 99999)) is None

    def test_a_failing_xwininfo_yields_no_windows_rather_than_raising(self, monkeypatch):
        provider = capture.XwininfoWindowGeometryProvider()
        monkeypatch.setattr(capture.shutil, "which", lambda name: "/usr/bin/xwininfo")

        def boom(*args, **kwargs):
            raise OSError("nope")

        monkeypatch.setattr(capture.subprocess, "run", boom)

        assert provider.list_windows() == []

    def test_it_is_unavailable_without_xwininfo(self, monkeypatch):
        monkeypatch.setattr(capture.shutil, "which", lambda name: None)

        assert not capture.XwininfoWindowGeometryProvider().is_available()


class TestBuildLinuxRegistry:
    """SNX-86: `platform.linux.LinuxPlatform.build_capture_registry()`
    forwards here -- this is where the session-type branching that used to
    live in `registries.build_default_registry()` actually lives now.
    """

    def test_returns_wayland_registry_on_a_wayland_session(self, monkeypatch):
        _set_session_type(monkeypatch, "wayland")

        registry = capture.build_linux_registry()

        assert [b.name() for b in registry] == [
            b.name() for b in capture.build_wayland_registry()
        ]

    def test_returns_x11_registry_on_an_x11_session(self, monkeypatch):
        _set_session_type(monkeypatch, "x11")

        registry = capture.build_linux_registry()

        assert [b.name() for b in registry] == [
            b.name() for b in capture.build_x11_registry()
        ]

    def test_returns_both_registries_concatenated_on_an_unknown_session(self, monkeypatch):
        # Neither registry is preferred: every backend gates itself with its
        # own is_available(), so offering both is how an unrecognised
        # session type still finds whatever is actually installed instead
        # of failing outright.
        _set_session_type(monkeypatch, None)

        registry = capture.build_linux_registry()

        expected = [b.name() for b in capture.build_wayland_registry()] + [
            b.name() for b in capture.build_x11_registry()
        ]
        assert [b.name() for b in registry] == expected


class TestQtNativeWindowsBackend:
    """SNX-88: verified against a real three-monitor Windows desktop (one
    screen to the right of the primary, one above-and-left of it) that
    `QScreen.grabWindow(0)`, grabbed per-screen and composited the same way
    `QtNativeX11Backend` already does, returns each monitor's real pixels
    rather than the black image Wayland hands back or a copy of just the
    primary display.
    """

    def test_is_available_only_on_windows(self, monkeypatch):
        backend = capture.QtNativeWindowsBackend()

        monkeypatch.setattr(sys, "platform", "win32")
        assert backend.is_available() is True

        monkeypatch.setattr(sys, "platform", "linux")
        assert backend.is_available() is False

    def test_unavailable_reason_matches_availability(self, monkeypatch):
        backend = capture.QtNativeWindowsBackend()

        monkeypatch.setattr(sys, "platform", "win32")
        assert backend.unavailable_reason() is None

        monkeypatch.setattr(sys, "platform", "darwin")
        assert backend.unavailable_reason() == "not running on Windows"

    def test_capture_covers_every_monitor_including_one_above_and_left(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        # Mirrors the real desktop this backend was verified against:
        # negative x *and* negative y in the same virtual desktop.
        screens = [
            _FakeScreen(QRect(0, 0, 2560, 1440)),
            _FakeScreen(QRect(2560, 0, 2560, 1440)),
            _FakeScreen(QRect(1164, -1440, 2560, 1440)),
        ]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        frame = capture.QtNativeWindowsBackend().capture()

        assert frame.logical_origin == QPointF(0, -1440)
        assert frame.logical_size == QSizeF(5120, 2880)
        assert frame.image.width() == 5120
        assert frame.image.height() == 2880
        assert not frame.image.isNull()

    def test_capture_raises_when_a_screens_grab_comes_back_empty(self, monkeypatch):
        # The "only returns the primary display" failure mode the ticket
        # warns about must not be silently painted as black -- it has to
        # raise, so BackendRegistry.capture() falls through to the Win32
        # GDI backend instead of handing back a frame missing a monitor.
        monkeypatch.setattr(sys, "platform", "win32")

        class _NullGrabScreen(_FakeScreen):
            def grabWindow(self, window_id):
                return QPixmap()

        screens = [
            _FakeScreen(QRect(0, 0, 100, 50)),
            _NullGrabScreen(QRect(100, 0, 100, 50)),
        ]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))

        with pytest.raises(RuntimeError):
            capture.QtNativeWindowsBackend().capture()


class TestWin32GdiBackend:
    """SNX-88: the fallback for when qt-native doesn't cover the whole
    virtual desktop -- a single BitBlt of the region GetSystemMetrics
    reports as the virtual screen, via ctypes (no new dependency).
    """

    def test_is_available_only_on_windows(self, monkeypatch):
        backend = capture.Win32GdiBackend()

        monkeypatch.setattr(sys, "platform", "win32")
        assert backend.is_available() is True

        monkeypatch.setattr(sys, "platform", "linux")
        assert backend.is_available() is False

    def test_unavailable_reason_matches_availability(self, monkeypatch):
        backend = capture.Win32GdiBackend()

        monkeypatch.setattr(sys, "platform", "win32")
        assert backend.unavailable_reason() is None

        monkeypatch.setattr(sys, "platform", "darwin")
        assert backend.unavailable_reason() == "not running on Windows"

    def test_capture_blits_the_gsm_reported_region_in_one_call(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        # A monitor left of the primary, like _virtual_desktop_geometry()
        # sees on X11's equivalent test -- the logical rect this backend
        # reports must still come from Qt, not from GDI's own numbers.
        screens = [_FakeScreen(QRect(-100, 0, 300, 200))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        user32 = _FakeUser32({76: -100, 77: 0, 78: 300, 79: 200})
        gdi32 = _FakeGdi32()
        _patch_win32_dll(monkeypatch, user32, gdi32)

        frame = capture.Win32GdiBackend().capture()

        assert gdi32.blit_args is not None
        _dest_dc, dest_x, dest_y, width, height, _src_dc, src_x, src_y, _rop = gdi32.blit_args
        assert (dest_x, dest_y) == (0, 0)
        assert (width, height) == (300, 200)
        assert (src_x, src_y) == (-100, 0)
        assert frame.image.width() == 300
        assert frame.image.height() == 200
        assert not frame.image.isNull()
        assert frame.logical_origin == QPointF(-100, 0)
        assert frame.logical_size == QSizeF(300, 200)

    def test_capture_releases_the_screen_dc_even_when_bitblt_fails(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        screens = [_FakeScreen(QRect(0, 0, 100, 50))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        user32 = _FakeUser32({76: 0, 77: 0, 78: 100, 79: 50})
        gdi32 = _FakeGdi32(bitblt_ok=False)
        _patch_win32_dll(monkeypatch, user32, gdi32)

        with pytest.raises(RuntimeError, match="BitBlt"):
            capture.Win32GdiBackend().capture()

        assert user32.released == [user32._dc]

    def test_capture_raises_when_get_dibits_fails(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        screens = [_FakeScreen(QRect(0, 0, 100, 50))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        user32 = _FakeUser32({76: 0, 77: 0, 78: 100, 79: 50})
        gdi32 = _FakeGdi32(getdibits_ok=False)
        _patch_win32_dll(monkeypatch, user32, gdi32)

        with pytest.raises(RuntimeError, match="GetDIBits"):
            capture.Win32GdiBackend().capture()

    def test_capture_raises_when_the_reported_virtual_screen_is_empty(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32({76: 0, 77: 0, 78: 0, 79: 0})
        gdi32 = _FakeGdi32()
        _patch_win32_dll(monkeypatch, user32, gdi32)

        with pytest.raises(RuntimeError, match="GetSystemMetrics"):
            capture.Win32GdiBackend().capture()


def _patterned_image(width: int, height: int, blue: int) -> QImage:
    """Every pixel distinct within a 256 block, plus a per-screen `blue`
    tag: any resample or misplacement shows up as a pixel that differs."""
    image = QImage(width, height, QImage.Format.Format_RGB32)
    for x in range(width):
        for y in range(height):
            image.setPixel(x, y, qRgb(x % 256, y % 256, blue))
    return image


def _same_pixels(a: QImage, b: QImage) -> bool:
    return a.convertToFormat(QImage.Format.Format_RGB32) == b.convertToFormat(
        QImage.Format.Format_RGB32
    )


class _GrabbingScreen(_FakeScreen):
    """A screen whose grab is a given native-resolution image, the way
    Qt6's `grabWindow(0)` returns physical pixels tagged with the
    screen's devicePixelRatio."""

    def __init__(self, geometry: QRect, ratio: float, native: QImage):
        super().__init__(geometry, ratio)
        self.native = native

    def grabWindow(self, window_id):
        pixmap = QPixmap.fromImage(self.native)
        pixmap.setDevicePixelRatio(self._ratio)
        return pixmap


def _mixed_scale_screens() -> list[_GrabbingScreen]:
    """A 150% laptop as primary with a 100% monitor to its right, laid out
    the way Qt6 on Windows reports it: the laptop's 300x150 physical pixels
    become a 200x100 logical rect at its native top-left, and the monitor
    keeps its native x of 300 -- leaving logical x 200..300 owned by no
    screen at all."""
    return [
        _GrabbingScreen(QRect(0, 0, 200, 100), 1.5, _patterned_image(300, 150, blue=10)),
        _GrabbingScreen(QRect(300, 0, 200, 100), 1.0, _patterned_image(200, 100, blue=200)),
    ]


class TestMixedScaleWindowsCapture:
    """Monitors at different scale factors on Windows: one image at one
    ratio cannot hold both at their own resolution, so each screen's own
    grab must survive into the Frame, and a crop on one screen must come
    back as that screen's real pixels."""

    def _capture(self, monkeypatch, screens):
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        return capture.QtNativeWindowsBackend().capture()

    def test_a_crop_on_the_150_percent_screen_is_its_native_pixels(self, monkeypatch):
        screens = _mixed_scale_screens()
        frame = self._capture(monkeypatch, screens)

        cropped = frame.crop(QRectF(20, 10, 100, 60))

        assert cropped.image.size().width() == 150
        assert cropped.image.size().height() == 90
        assert _same_pixels(cropped.image, screens[0].native.copy(QRect(30, 15, 150, 90)))

    def test_each_whole_screen_crops_to_its_own_grab_unresampled(self, monkeypatch):
        screens = _mixed_scale_screens()
        frame = self._capture(monkeypatch, screens)

        laptop = frame.crop(QRectF(0, 0, 200, 100))
        monitor = frame.crop(QRectF(300, 0, 200, 100))

        assert _same_pixels(laptop.image, screens[0].native)
        assert _same_pixels(monitor.image, screens[1].native)
        assert monitor.logical_origin == QPointF(300, 0)

    def test_the_composite_keeps_the_densest_screens_detail(self, monkeypatch):
        # The 100% monitor as primary: its ratio alone would shrink the
        # laptop's 300x150 pixels into 200x100 and lose a third of them.
        laptop, monitor = _mixed_scale_screens()
        frame = self._capture(monkeypatch, [monitor, laptop])

        # Union 500x100 logical at the laptop's 1.5.
        assert frame.logical_size == QSizeF(500, 100)
        assert (frame.image.width(), frame.image.height()) == (750, 150)
        # The 100% monitor lands at its own logical x (300 -> 450 pixels).
        assert QColor(frame.image.pixel(460, 75)).blue() == 200
        assert QColor(frame.image.pixel(10, 75)).blue() == 10

    def test_a_uniform_scale_desktop_carries_no_per_screen_images(self, monkeypatch):
        screens = [
            _FakeScreen(QRect(-2560, -1440, 2560, 1440)),
            _FakeScreen(QRect(0, 0, 2560, 1440)),
        ]
        frame = self._capture(monkeypatch, screens)

        assert frame.screen_frames == ()

    def test_gdi_splits_its_physical_blit_into_each_monitor(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        screens = _mixed_scale_screens()
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        # One physical virtual screen: laptop 300x150 at 0, monitor 200x100
        # at native x 300.
        blit = QImage(500, 150, QImage.Format.Format_RGB32)
        blit.fill(0)
        painter = QPainter(blit)
        painter.drawImage(0, 0, screens[0].native)
        painter.drawImage(300, 0, screens[1].native)
        painter.end()
        monkeypatch.setattr(
            capture.Win32GdiBackend, "_blit_to_image", lambda self, *args: blit
        )
        monkeypatch.setattr(
            WindowsWindowGeometryProvider,
            "monitor_map",
            lambda self: [
                (QRectF(0, 0, 300, 150), QRectF(0, 0, 200, 100), 1.5),
                (QRectF(300, 0, 200, 100), QRectF(300, 0, 200, 100), 1.0),
            ],
        )
        _patch_win32_dll(
            monkeypatch, _FakeUser32({76: 0, 77: 0, 78: 500, 79: 150}), _FakeGdi32()
        )

        frame = capture.Win32GdiBackend().capture()

        assert _same_pixels(frame.crop(QRectF(0, 0, 200, 100)).image, screens[0].native)
        assert _same_pixels(frame.crop(QRectF(300, 0, 200, 100)).image, screens[1].native)

    def test_gdi_refuses_mixed_scale_it_cannot_map(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(
            capture, "QGuiApplication", _FakeQGuiApplication(_mixed_scale_screens())
        )
        monkeypatch.setattr(WindowsWindowGeometryProvider, "monitor_map", lambda self: [])
        _patch_win32_dll(
            monkeypatch, _FakeUser32({76: 0, 77: 0, 78: 500, 79: 150}), _FakeGdi32()
        )

        with pytest.raises(RuntimeError, match="differ in scale"):
            capture.Win32GdiBackend().capture()


def _bgrx_bytes(image: QImage) -> bytes:
    """An RGB32 image as the top-down BGRX bytes a GDI blit hands back."""
    image = image.convertToFormat(QImage.Format.Format_RGB32)
    return image.constBits().asstring(image.sizeInBytes())


class TestWin32MonitorsBackend:
    """Every monitor is grabbed on its own thread and placed by its logical
    rect. The blit itself is faked: what is under test is which rect each
    grab asks for and where its pixels land."""

    def _fake_grabs(self, monkeypatch, by_physical_origin):
        asked = []

        def grab(x, y, width, height):
            asked.append((x, y, width, height))
            return _bgrx_bytes(by_physical_origin[(x, y)])

        monkeypatch.setattr(capture, "_gdi_grab_rect", grab)
        return asked

    def test_each_monitor_lands_at_its_own_place_in_the_frame(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        # One monitor above the other two and offset, so the union has a
        # negative origin and corners no monitor covers.
        left = _patterned_image(40, 20, blue=10)
        right = _patterned_image(40, 20, blue=120)
        above = _patterned_image(40, 20, blue=240)
        rects = [QRect(0, 0, 40, 20), QRect(40, 0, 40, 20), QRect(19, -20, 40, 20)]
        monkeypatch.setattr(
            capture,
            "QGuiApplication",
            _FakeQGuiApplication([_FakeScreen(rect) for rect in rects]),
        )
        monkeypatch.setattr(
            WindowsWindowGeometryProvider,
            "monitor_map",
            lambda self: [(QRectF(rect), QRectF(rect), 1.0) for rect in rects],
        )
        asked = self._fake_grabs(
            monkeypatch, {(0, 0): left, (40, 0): right, (19, -20): above}
        )

        frame = capture.Win32MonitorsBackend().capture()

        assert sorted(asked) == [(0, 0, 40, 20), (19, -20, 40, 20), (40, 0, 40, 20)]
        assert frame.logical_origin == QPointF(0, -20)
        assert frame.logical_size == QSizeF(80, 40)
        assert _same_pixels(frame.crop(QRectF(0, 0, 40, 20)).image, left)
        assert _same_pixels(frame.crop(QRectF(40, 0, 40, 20)).image, right)
        assert _same_pixels(frame.crop(QRectF(19, -20, 40, 20)).image, above)

    def test_mixed_scale_keeps_each_monitor_at_native_resolution(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        screens = _mixed_scale_screens()
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        monkeypatch.setattr(
            WindowsWindowGeometryProvider,
            "monitor_map",
            lambda self: [
                (QRectF(0, 0, 300, 150), QRectF(0, 0, 200, 100), 1.5),
                (QRectF(300, 0, 200, 100), QRectF(300, 0, 200, 100), 1.0),
            ],
        )
        self._fake_grabs(
            monkeypatch, {(0, 0): screens[0].native, (300, 0): screens[1].native}
        )

        frame = capture.Win32MonitorsBackend().capture()

        assert len(frame.screen_frames) == 2
        assert _same_pixels(frame.crop(QRectF(0, 0, 200, 100)).image, screens[0].native)
        assert _same_pixels(frame.crop(QRectF(300, 0, 200, 100)).image, screens[1].native)

    def test_refuses_when_the_monitors_cannot_be_mapped(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(WindowsWindowGeometryProvider, "monitor_map", lambda self: [])

        with pytest.raises(RuntimeError, match="could not be matched"):
            capture.Win32MonitorsBackend().capture()

    def test_one_failed_monitor_fails_the_whole_capture(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        rects = [QRect(0, 0, 40, 20), QRect(40, 0, 40, 20)]
        monkeypatch.setattr(
            capture,
            "QGuiApplication",
            _FakeQGuiApplication([_FakeScreen(rect) for rect in rects]),
        )
        monkeypatch.setattr(
            WindowsWindowGeometryProvider,
            "monitor_map",
            lambda self: [(QRectF(rect), QRectF(rect), 1.0) for rect in rects],
        )

        def grab(x, y, width, height):
            if x == 40:
                raise RuntimeError("win32-monitors: BitBlt failed")
            return _bgrx_bytes(_patterned_image(width, height, blue=1))

        monkeypatch.setattr(capture, "_gdi_grab_rect", grab)

        with pytest.raises(RuntimeError, match="BitBlt failed"):
            capture.Win32MonitorsBackend().capture()


class TestBuildWindowsRegistry:
    """SNX-88: `platform.windows.WindowsPlatform.build_capture_registry()`
    forwards here, the same way Linux's does to `build_linux_registry()`.
    """

    def test_registers_backends_in_the_required_order(self):
        registry = capture.build_windows_registry()

        assert [backend.name() for backend in registry] == [
            "win32-monitors",
            "qt-native",
            "win32-gdi",
        ]

    def test_capture_falls_through_from_qt_native_to_the_gdi_backend(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        screens = [_FakeScreen(QRect(0, 0, 100, 50))]
        monkeypatch.setattr(capture, "QGuiApplication", _FakeQGuiApplication(screens))
        monkeypatch.setattr(
            capture.QtNativeWindowsBackend,
            "capture",
            Mock(side_effect=RuntimeError("qt-native boom")),
        )
        user32 = _FakeUser32({76: 0, 77: 0, 78: 100, 79: 50})
        gdi32 = _FakeGdi32()
        _patch_win32_dll(monkeypatch, user32, gdi32)

        registry = capture.build_windows_registry()
        frame = registry.capture()

        assert isinstance(frame, Frame)
        assert not frame.image.isNull()


class TestWindowsWindowGeometryProvider:
    """SNX-90: `EnumWindows`/`GetWindowRect`/`DwmGetWindowAttribute` via
    ctypes -- Windows' counterpart to `TestX11WindowGeometryProvider`
    above. Unlike X11, Windows has no "no client may enumerate other
    windows" restriction to work around, so this is available whenever
    `sys.platform == "win32"`, no external tool required.
    """

    def test_is_available_only_on_windows(self, monkeypatch):
        provider = capture.WindowsWindowGeometryProvider()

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
        user32 = _FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False,
              "rect": (0, 0, 120, 120), "title": "Notepad"}]
        )
        dwmapi = _FakeDwmapi(frame_bounds={1: (10, 10, 100, 100)})
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = capture.WindowsWindowGeometryProvider().list_windows()

        assert windows == [("Notepad", QRectF(10, 10, 90, 90))]

    def test_list_windows_falls_back_to_get_window_rect_when_dwm_fails(
        self, monkeypatch
    ):
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False,
              "rect": (0, 0, 50, 50), "title": "Old-style window"}]
        )
        # No entry for hwnd 1 in frame_bounds -- DwmGetWindowAttribute
        # reports failure, same as a pre-DWM window.
        dwmapi = _FakeDwmapi()
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = capture.WindowsWindowGeometryProvider().list_windows()

        assert windows == [("Old-style window", QRectF(0, 0, 50, 50))]

    def test_list_windows_skips_hidden_minimised_and_cloaked_windows(
        self, monkeypatch
    ):
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows([
            {"hwnd": 1, "visible": False, "iconic": False,
             "rect": (0, 0, 50, 50), "title": "Hidden"},
            {"hwnd": 2, "visible": True, "iconic": True,
             "rect": (0, 0, 50, 50), "title": "Minimised"},
            {"hwnd": 3, "visible": True, "iconic": False,
             "rect": (0, 0, 50, 50), "title": "Cloaked"},
            {"hwnd": 4, "visible": True, "iconic": False,
             "rect": (0, 0, 50, 50), "title": "Visible"},
        ])
        dwmapi = _FakeDwmapi(
            cloaked={3: True},
            frame_bounds={
                1: (0, 0, 50, 50), 2: (0, 0, 50, 50),
                3: (0, 0, 50, 50), 4: (0, 0, 50, 50),
            },
        )
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = capture.WindowsWindowGeometryProvider().list_windows()

        assert [title for title, _rect in windows] == ["Visible"]

    def test_list_windows_skips_the_shells_desktop_and_workspace_windows(
        self, monkeypatch
    ):
        # SNX-94: Progman/WorkerW are real, visible, non-minimised
        # top-level windows -- small ones here, deliberately well within
        # their monitor, to prove class name alone (not size) is what
        # excludes them.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows([
            {"hwnd": 1, "visible": True, "iconic": False, "class_name": "Progman",
             "rect": (0, 0, 50, 50), "title": ""},
            {"hwnd": 2, "visible": True, "iconic": False, "class_name": "WorkerW",
             "rect": (0, 0, 50, 50), "title": ""},
            {"hwnd": 3, "visible": True, "iconic": False, "class_name": "Notepad",
             "rect": (0, 0, 50, 50), "title": "Notepad"},
        ])
        dwmapi = _FakeDwmapi(
            frame_bounds={1: (0, 0, 50, 50), 2: (0, 0, 50, 50), 3: (0, 0, 50, 50)}
        )
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = capture.WindowsWindowGeometryProvider().list_windows()

        assert [title for title, _rect in windows] == ["Notepad"]

    def test_list_windows_skips_the_taskbar(self, monkeypatch):
        # SNX-94's other named case: hovering the taskbar must not offer
        # it as a window either. Shell_SecondaryTrayWnd covers a
        # secondary monitor's taskbar, the same way Shell_TrayWnd covers
        # the primary one.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows([
            {"hwnd": 1, "visible": True, "iconic": False, "class_name": "Shell_TrayWnd",
             "rect": (0, 1040, 1920, 1080), "title": ""},
            {"hwnd": 2, "visible": True, "iconic": False,
             "class_name": "Shell_SecondaryTrayWnd",
             "rect": (1920, 1040, 3840, 1080), "title": ""},
            {"hwnd": 3, "visible": True, "iconic": False, "class_name": "Notepad",
             "rect": (0, 0, 50, 50), "title": "Notepad"},
        ])
        dwmapi = _FakeDwmapi(
            frame_bounds={
                1: (0, 1040, 1920, 1080), 2: (1920, 1040, 3840, 1080), 3: (0, 0, 50, 50),
            }
        )
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = capture.WindowsWindowGeometryProvider().list_windows()

        assert [title for title, _rect in windows] == ["Notepad"]

    def test_list_windows_drops_a_window_larger_than_its_monitor(self, monkeypatch):
        # SNX-94: probing empty desktop returned a rect the size of the
        # whole virtual desktop (every monitor combined), as though it
        # were a window -- this is the generic, class-name-independent
        # guard against exactly that, in case something other than
        # Progman/WorkerW is ever sized past its own monitor.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False, "class_name": "",
              "rect": (0, 0, 5120, 2880), "title": "Spans every monitor"}],
            monitors={1: (0, 0, 1920, 1080)},
        )
        dwmapi = _FakeDwmapi(frame_bounds={1: (0, 0, 5120, 2880)})
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = capture.WindowsWindowGeometryProvider().list_windows()

        assert windows == []

    def test_list_windows_keeps_a_genuine_full_screen_window(self, monkeypatch):
        # The counterpart to the previous test: a window exactly the size
        # of the monitor it's on (a borderless-fullscreen game, say) is
        # not "larger than" that monitor and must still be offered.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False, "class_name": "",
              "rect": (0, 0, 1920, 1080), "title": "Fullscreen game"}],
            monitors={1: (0, 0, 1920, 1080)},
        )
        dwmapi = _FakeDwmapi(frame_bounds={1: (0, 0, 1920, 1080)})
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        windows = capture.WindowsWindowGeometryProvider().list_windows()

        assert windows == [("Fullscreen game", QRectF(0, 0, 1920, 1080))]

    def test_window_at_returns_none_when_only_the_desktop_is_under_the_point(
        self, monkeypatch
    ):
        # The actual bug report: hovering an empty area of the desktop
        # must offer no window, not the whole virtual desktop.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False, "class_name": "Progman",
              "rect": (0, 0, 5120, 2880), "title": ""}]
        )
        dwmapi = _FakeDwmapi(frame_bounds={1: (0, 0, 5120, 2880)})
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        assert capture.WindowsWindowGeometryProvider().window_at(QPointF(2500, 1400)) is None

    def test_window_at_picks_an_ordinary_window_on_a_negative_coordinate_monitor(
        self, monkeypatch
    ):
        # A monitor placed above/left of the primary has a negative
        # origin; an ordinary window on it must still be picked, and must
        # not be mistaken for spanning past its own (also
        # negative-origin) monitor.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False, "class_name": "Notepad",
              "rect": (-1920, 0, -920, 1080), "title": "Notepad"}],
            monitors={1: (-1920, 0, 0, 1080)},
        )
        dwmapi = _FakeDwmapi(frame_bounds={1: (-1920, 0, -920, 1080)})
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)

        rect = capture.WindowsWindowGeometryProvider().window_at(QPointF(-1500, 500))

        assert rect == QRectF(-1920, 0, 1000, 1080)

    def test_window_at_returns_the_topmost_of_several_overlapping_windows(
        self, monkeypatch
    ):
        # EnumWindows visits windows front-to-back, so the first (not
        # last) match in enumeration order must win -- unlike
        # XwininfoWindowGeometryProvider, this needs no reversal to get
        # there.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows([
            {"hwnd": 1, "visible": True, "iconic": False,
             "rect": (0, 0, 100, 100), "title": "Front"},
            {"hwnd": 2, "visible": True, "iconic": False,
             "rect": (0, 0, 200, 200), "title": "Back"},
        ])
        dwmapi = _FakeDwmapi(
            frame_bounds={1: (0, 0, 100, 100), 2: (0, 0, 200, 200)}
        )
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)
        provider = capture.WindowsWindowGeometryProvider()

        assert provider.window_at(QPointF(50, 50)) == QRectF(0, 0, 100, 100)
        assert provider.window_at(QPointF(150, 150)) == QRectF(0, 0, 200, 200)
        assert provider.window_at(QPointF(500, 500)) is None

    def test_window_named_at_names_the_window_under_the_point(self, monkeypatch):
        # overlay.py's Window-mode hover calls this on every mouse move to
        # label what it is about to take. It is not defaulted in from the
        # ABC -- this class duck-types it -- so its absence was an
        # AttributeError per move, not a missing title.
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows([
            {"hwnd": 1, "visible": True, "iconic": False,
             "rect": (0, 0, 100, 100), "title": "Front"},
        ])
        dwmapi = _FakeDwmapi(frame_bounds={1: (0, 0, 100, 100)})
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)
        provider = capture.WindowsWindowGeometryProvider()

        assert provider.window_named_at(QPointF(50, 50)) == (
            "Front",
            QRectF(0, 0, 100, 100),
        )
        assert provider.window_named_at(QPointF(500, 500)) is None

    def test_list_windows_reuses_cached_list_within_the_cache_window(
        self, monkeypatch
    ):
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False,
              "rect": (0, 0, 50, 50), "title": "W"}]
        )
        dwmapi = _FakeDwmapi(frame_bounds={1: (0, 0, 50, 50)})
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)
        enum_windows = Mock(wraps=user32.EnumWindows)
        monkeypatch.setattr(user32, "EnumWindows", enum_windows)
        clock = [100.0]
        monkeypatch.setattr(capture.time, "monotonic", lambda: clock[0])
        provider = capture.WindowsWindowGeometryProvider()

        provider.window_at(QPointF(10, 10))
        clock[0] += 0.05
        provider.window_at(QPointF(10, 10))

        assert enum_windows.call_count == 1

    def test_list_windows_refetches_once_the_cache_expires(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = _FakeUser32Windows(
            [{"hwnd": 1, "visible": True, "iconic": False,
              "rect": (0, 0, 50, 50), "title": "W"}]
        )
        dwmapi = _FakeDwmapi(frame_bounds={1: (0, 0, 50, 50)})
        _patch_windows_geometry_dll(monkeypatch, user32, dwmapi)
        enum_windows = Mock(wraps=user32.EnumWindows)
        monkeypatch.setattr(user32, "EnumWindows", enum_windows)
        clock = [100.0]
        monkeypatch.setattr(capture.time, "monotonic", lambda: clock[0])
        provider = capture.WindowsWindowGeometryProvider()

        provider.list_windows()
        clock[0] += capture.WindowsWindowGeometryProvider._CACHE_SECONDS + 0.01
        provider.list_windows()

        assert enum_windows.call_count == 2

    def test_list_windows_is_empty_off_windows(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")

        assert capture.WindowsWindowGeometryProvider().list_windows() == []


class TestUnsupportedPlatformBackend:
    """SNX-86: what `platform.darwin.DarwinPlatform.build_capture_registry()`
    registers in place of a real backend, until one exists (SNX-88 gave
    Windows a real one, so it no longer uses this placeholder).
    """

    def test_is_never_available(self):
        assert capture.UnsupportedPlatformBackend("Windows").is_available() is False

    def test_unavailable_reason_names_the_platform(self):
        backend = capture.UnsupportedPlatformBackend("Windows")

        assert "Windows" in backend.unavailable_reason()

    def test_capture_raises_rather_than_pretending_to_work(self):
        backend = capture.UnsupportedPlatformBackend("Windows")

        with pytest.raises(NotImplementedError):
            backend.capture()

    def test_registry_capture_reports_it_as_a_true_failure_not_silence(self):
        # is_available() is always False, so BackendRegistry.capture() skips
        # it entirely and CaptureError ends up with an empty failures list --
        # the same "no backend was even available to try" case a fresh
        # install with no tooling hits, which still has to produce a clear
        # message rather than a bare, empty-summary exception.
        registry = BackendRegistry([capture.UnsupportedPlatformBackend("Windows")])

        with pytest.raises(CaptureError) as excinfo:
            registry.capture()

        assert excinfo.value.failures == []


class TestJeepneyIsLoadedOnlyWhenDBusIsUsed:
    """jeepney speaks a bus only Linux has, and this module is imported on
    every platform. Windows paid 5-6ms for the import at every start.
    """

    def test_importing_the_module_does_not_import_jeepney(self, tmp_path):
        import os
        import subprocess

        loaded = subprocess.run(
            [
                sys.executable, "-c",
                "import sys, snipux.capture; "
                "print(sorted(m for m in sys.modules if m.startswith('jeepney')))",
            ],
            capture_output=True, text=True, check=True,
            env={**os.environ, "XDG_CONFIG_HOME": str(tmp_path)},
        ).stdout.strip()

        assert loaded == "[]"

    def test_opening_a_connection_goes_to_jeepney_for_the_bus_asked_for(
        self, monkeypatch
    ):
        # The name the other tests here replace has to be the one that
        # reaches jeepney, or replacing it proves nothing.
        import jeepney.io.blocking

        asked = []
        def open_connection(bus):
            asked.append(bus)
            return "the connection"
        monkeypatch.setattr(jeepney.io.blocking, "open_dbus_connection", open_connection)

        assert capture.open_dbus_connection(bus="SESSION") == "the connection"
        assert asked == ["SESSION"]


class TestWin32RectsAreConvertedToLogicalCoordinates:
    """`GeometryProvider` promises absolute *logical* rects, and every Win32
    call the provider makes returns *physical* pixels -- Qt6 makes the
    process per-monitor DPI aware, so Windows does not virtualise them.

    At 100% scaling the two are numerically identical, which is why this
    went unnoticed: the development desk is three monitors at 96 DPI, so
    every rect was right by coincidence. Every test here therefore injects
    a mapping with a scale the machine running it does not have -- a test
    that could only run at 1.0 would prove nothing.
    """

    def _provider(self):
        return WindowsWindowGeometryProvider()

    # One monitor at 150%: 3840x2160 of real pixels presenting as 2560x1440.
    SCALED = [(QRectF(0, 0, 3840, 2160), QRectF(0, 0, 2560, 1440), 1.5)]

    def test_a_rect_is_divided_by_the_scale(self):
        provider = self._provider()

        got = provider._to_logical(QRectF(300, 600, 1200, 900), mapping=self.SCALED)

        assert got == QRectF(200, 400, 800, 600)

    def test_at_100_percent_nothing_moves(self):
        # The case the development machine has, and the reason the bug was
        # invisible: the conversion must be exactly the identity here.
        provider = self._provider()
        mapping = [(QRectF(0, 0, 2560, 1440), QRectF(0, 0, 2560, 1440), 1.0)]

        rect = QRectF(700, 1330, 1123, 74)

        assert provider._to_logical(rect, mapping=mapping) == rect

    def test_a_monitor_origin_is_mapped_not_just_the_size(self):
        # The half a naive `rect / scale` gets wrong. A second monitor sits
        # at a different origin in each space, so dividing the absolute
        # position by the scale lands somewhere that is on no monitor.
        provider = self._provider()
        mapping = [
            (QRectF(0, 0, 2560, 1440), QRectF(0, 0, 2560, 1440), 1.0),
            (QRectF(2560, 0, 3840, 2160), QRectF(2560, 0, 2560, 1440), 1.5),
        ]

        # Top-left corner of the scaled second monitor.
        got = provider._to_logical(QRectF(2560, 0, 1500, 900), mapping=mapping)

        assert got == QRectF(2560, 0, 1000, 600)

    def test_a_negative_origin_survives(self):
        # A monitor mounted above the primary has a negative y in both
        # spaces -- an abs() or a bare divide moves it a whole monitor.
        provider = self._provider()
        mapping = [(QRectF(1164, -2160, 3840, 2160), QRectF(1164, -1440, 2560, 1440), 1.5)]

        got = provider._to_logical(QRectF(1164, -2160, 1500, 900), mapping=mapping)

        assert got == QRectF(1164, -1440, 1000, 600)

    def test_mixed_scaling_uses_the_monitor_the_window_is_mostly_on(self):
        # Straddling two different scales has no single right answer; the
        # monitor holding the centre is the useful one.
        provider = self._provider()
        mapping = [
            (QRectF(0, 0, 2560, 1440), QRectF(0, 0, 2560, 1440), 1.0),
            (QRectF(2560, 0, 3840, 2160), QRectF(2560, 0, 2560, 1440), 1.5),
        ]

        mostly_second = QRectF(2400, 100, 800, 400)  # centre at x=2800
        assert provider._to_logical(mostly_second, mapping=mapping).width() == 800 / 1.5

    def test_no_verified_map_leaves_the_rect_exactly_as_it_was(self):
        # The safety property: when the monitors cannot be matched up, the
        # conversion is the identity -- which is precisely today's
        # behaviour, and already correct wherever the scales are 1.0. A
        # guess would be worse than doing nothing.
        provider = self._provider()
        rect = QRectF(10, 20, 300, 400)

        assert provider._to_logical(rect, mapping=[]) == rect

    def test_a_rect_on_no_known_monitor_is_left_alone(self):
        # A staggered desk leaves gaps inside the bounding box that no
        # display shows. Inventing a scale for one would be worse than
        # returning what Windows said.
        provider = self._provider()
        rect = QRectF(9000, 9000, 100, 100)

        assert provider._to_logical(rect, mapping=self.SCALED) == rect

    def test_the_map_is_empty_off_windows(self):
        # `monitor_map` is guarded by `is_available()`, so importing and
        # calling this on Linux -- where the rest of this file's tests run
        # -- must be a no-op rather than an AttributeError on ctypes.windll.
        provider = self._provider()

        if not provider.is_available():
            assert provider.monitor_map() == []


class TestGeometryProviderSurface:
    """Every concrete provider answers everything overlay.py calls on one.

    These providers duck-type `overlay.GeometryProvider` rather than
    subclass it -- overlay.py already imports `Frame` from this module, so
    importing the ABC back would be a cycle (see each class docstring).
    The cost is that the ABC's *defaulted* methods are not inherited:
    adding one there gives every provider written as a subclass a working
    default and every provider here nothing at all.

    That is not hypothetical. `browser_viewport` shipped on
    `WindowsWindowGeometryProvider` alone while
    `OverlayWindow.__init__` called it on every capture, so on X11 every
    snip raised AttributeError before the overlay was ever shown. The rest
    of the suite missed it because its provider doubles either subclass the
    ABC or stub the method, which is exactly what a real one does not do.
    """

    # The list the app really picks from, so a provider added there is held
    # to this without anyone adding it here as well.
    PROVIDERS = registries.geometry_provider_classes()

    @staticmethod
    def _overlay_calls() -> list[str]:
        # Taken from the ABC rather than hard-coded, so a method added to
        # `GeometryProvider` later is one this test starts demanding on
        # its own -- including from a macOS provider that does not exist
        # yet.
        from snipux.overlay import GeometryProvider

        return [
            name
            for name, value in vars(GeometryProvider).items()
            if not name.startswith("_") and callable(value)
        ]

    @pytest.mark.parametrize("provider_cls", PROVIDERS, ids=lambda c: c.__name__)
    def test_implements_everything_the_overlay_calls(self, provider_cls):
        missing = [
            name for name in self._overlay_calls() if not hasattr(provider_cls, name)
        ]

        assert missing == []

    @pytest.mark.parametrize(
        "provider_cls",
        (capture.X11WindowGeometryProvider, capture.XwininfoWindowGeometryProvider),
        ids=lambda c: c.__name__,
    )
    def test_the_linux_providers_report_no_browser_viewport(self, provider_cls):
        # None is the answer that greys Browser mode out. Neither `wmctrl`
        # nor `xwininfo` reports where a browser's chrome stops and its
        # page begins, so "cannot tell" is the truth here, and it has to be
        # said out loud rather than left to the ABC's default.
        assert provider_cls().browser_viewport() is None


def _xwininfo_output(win_id, title, x, y, width, height, map_state="IsViewable"):
    """`xwininfo -id` output, laid out line for line as the real tool
    prints it (captured on GNOME 46 X11), so the parser has to find its
    four numbers among all the lines it does not want."""
    return (
        f"\nxwininfo: Window id: {win_id} \"{title}\"\n\n"
        f"  Absolute upper-left X:  {x}\n"
        f"  Absolute upper-left Y:  {y}\n"
        f"  Relative upper-left X:  {x}\n"
        f"  Relative upper-left Y:  {y}\n"
        f"  Width: {width}\n"
        f"  Height: {height}\n"
        "  Depth: 32\n"
        "  Visual: 0x82\n"
        "  Visual Class: TrueColor\n"
        "  Border width: 0\n"
        "  Class: InputOutput\n"
        "  Colormap: 0x2800001 (not installed)\n"
        "  Bit Gravity State: NorthWestGravity\n"
        "  Window Gravity State: NorthWestGravity\n"
        "  Backing Store State: NotUseful\n"
        "  Save Under State: no\n"
        f"  Map State: {map_state}\n"
        "  Override Redirect State: no\n"
        f"  Corners:  +{x}+{y}  -0+{y}  -0-0  +{x}-0\n"
        f"  -geometry {width}x{height}+{x}+{y}\n\n"
    )


def _xprop_output(pid, state="", window_type="_NET_WM_WINDOW_TYPE_NORMAL",
                  frame=None, gtk_frame=None, title="Window"):
    """`xprop -id ... _NET_WM_PID _NET_WM_STATE _NET_WM_WINDOW_TYPE
    _NET_FRAME_EXTENTS _GTK_FRAME_EXTENTS _NET_WM_NAME`, in the real tool's
    format -- including the trailing space after an empty state and the
    `not found.` line for a property a window does not set."""
    lines = [
        f"_NET_WM_PID(CARDINAL) = {pid}",
        f"_NET_WM_STATE(ATOM) = {state}",
        f"_NET_WM_WINDOW_TYPE(ATOM) = {window_type}",
        "_NET_FRAME_EXTENTS:  not found." if frame is None
        else f"_NET_FRAME_EXTENTS(CARDINAL) = {frame}",
        "_GTK_FRAME_EXTENTS:  not found." if gtk_frame is None
        else f"_GTK_FRAME_EXTENTS(CARDINAL) = {gtk_frame}",
        f'_NET_WM_NAME(UTF8_STRING) = "{title}"',
    ]
    return "\n".join(lines) + "\n"


class TestX11ActiveWindow:
    """Active window on X11: `_NET_ACTIVE_WINDOW` names the window, `xprop`
    says whose it is and what frame it has, and `xwininfo -id` measures it.

    Every number below was read off a live GNOME 46 X11 desktop; only the
    window titles are made up. Driven through a fake `subprocess.run`, so
    nothing here depends on what is focused on the machine running it.
    """

    WIN_ID = "0x3800004"

    @pytest.fixture(autouse=True)
    def _x11_with_tools(self, monkeypatch):
        _set_session_type(monkeypatch, "x11")
        monkeypatch.setattr(capture.shutil, "which", lambda binary: f"/usr/bin/{binary}")

    def _answer(self, monkeypatch, props="", info="", active=WIN_ID, calls=None):
        def fake_run(argv, **kwargs):
            if calls is not None:
                calls.append(argv)
            if argv[:2] == ["xprop", "-root"]:
                stdout = f"_NET_ACTIVE_WINDOW(WINDOW): window id # {active}\n"
            elif argv[:3] == ["xprop", "-id", active]:
                stdout = props
            elif argv[:3] == ["xwininfo", "-id", active]:
                stdout = info
            else:
                raise AssertionError(f"unexpected command {argv!r}")
            return Mock(stdout=stdout, returncode=0)

        monkeypatch.setattr(capture.subprocess, "run", fake_run)

    def test_a_server_side_title_bar_is_part_of_the_frame(self, monkeypatch):
        # Slack, decorated by mutter: the client window starts below the
        # 37px title bar, and `_NET_FRAME_EXTENTS` is how much to add back.
        self._answer(
            monkeypatch,
            props=_xprop_output(11716, frame="0, 0, 37, 0", title="general - Slack"),
            info=_xwininfo_output(self.WIN_ID, "general - Slack", 2332, 327, 1199, 778),
        )

        assert capture._x11_active_window() == (
            "general - Slack", QRectF(2332, 290, 1199, 815)
        )

    def test_a_client_drawn_shadow_is_not_part_of_the_frame(self, monkeypatch):
        # Nautilus draws its own frame and shadow inside its own window, so
        # the X11 rect is 122px wider than anything anyone sees.
        self._answer(
            monkeypatch,
            props=_xprop_output(3314800, gtk_frame="61, 61, 55, 67", title="Trash"),
            info=_xwininfo_output(self.WIN_ID, "Trash", 1909, 27, 1351, 996),
        )

        assert capture._x11_active_window() == ("Trash", QRectF(1970, 82, 1229, 874))

    def test_a_maximised_window_is_taken_whole(self, monkeypatch):
        self._answer(
            monkeypatch,
            props=_xprop_output(
                3393719,
                state="_NET_WM_STATE_MAXIMIZED_HORZ, _NET_WM_STATE_MAXIMIZED_VERT",
                title="Example - Brave",
            ),
            info=_xwininfo_output(self.WIN_ID, "Example - Brave", 4480, 188, 1920, 1080),
        )

        assert capture._x11_active_window() == (
            "Example - Brave", QRectF(4480, 188, 1920, 1080)
        )

    def test_a_window_of_this_process_is_never_the_answer(self, monkeypatch):
        # Snipux's own windows, whichever is focused: the overlay asks
        # before it is shown, but Settings or a review window can be in
        # front when a snip starts.
        self._answer(
            monkeypatch,
            props=_xprop_output(os.getpid(), title="snipux"),
            info=_xwininfo_output(self.WIN_ID, "snipux", 0, 0, 800, 600),
        )

        assert capture._x11_active_window() is None

    def test_nothing_focused_asks_nothing_more(self, monkeypatch):
        calls = []
        self._answer(monkeypatch, active="0x0", calls=calls)

        assert capture._x11_active_window() is None
        assert calls == [["xprop", "-root", "_NET_ACTIVE_WINDOW"]]

    def test_a_window_manager_that_does_not_say_is_none(self, monkeypatch):
        monkeypatch.setattr(
            capture.subprocess, "run",
            lambda *a, **k: Mock(stdout="_NET_ACTIVE_WINDOW:  not found.\n", returncode=0),
        )

        assert capture._x11_active_window() is None

    def test_the_desktop_is_not_a_window_to_take(self, monkeypatch):
        # Clicking the desktop on GNOME focuses its desktop-icons window,
        # which covers the whole monitor, top bar included.
        self._answer(
            monkeypatch,
            props=_xprop_output(
                3861348,
                state="_NET_WM_STATE_SKIP_PAGER, _NET_WM_STATE_SKIP_TASKBAR, _NET_WM_STATE_STICKY",
                window_type="_NET_WM_WINDOW_TYPE_DESKTOP",
                title="Desktop Icons 1",
            ),
            info=_xwininfo_output(self.WIN_ID, "Desktop Icons 1", 4480, 188, 1920, 1080),
        )

        assert capture._x11_active_window() is None

    def test_a_minimised_window_is_not_taken_though_x11_calls_it_viewable(self, monkeypatch):
        self._answer(
            monkeypatch,
            props=_xprop_output(
                1232169, state="_NET_WM_STATE_HIDDEN, _NET_WM_STATE_STICKY",
                frame="0, 0, 37, 0", title="Software Updater",
            ),
            info=_xwininfo_output(self.WIN_ID, "Software Updater", 637, 674, 645, 208),
        )

        assert capture._x11_active_window() is None

    def test_an_unmapped_window_is_not_taken(self, monkeypatch):
        self._answer(
            monkeypatch,
            props=_xprop_output(4242),
            info=_xwininfo_output(self.WIN_ID, "Window", 0, 0, 800, 600, map_state="IsUnMapped"),
        )

        assert capture._x11_active_window() is None

    @pytest.mark.parametrize("missing", ["xprop", "xwininfo"])
    def test_a_missing_tool_is_none_rather_than_an_error(self, monkeypatch, missing):
        monkeypatch.setattr(
            capture.shutil, "which",
            lambda binary: None if binary == missing else f"/usr/bin/{binary}",
        )

        assert capture._x11_active_window() is None

    @pytest.mark.parametrize(
        "error",
        [subprocess.CalledProcessError(1, ["xprop"]), subprocess.TimeoutExpired(["xprop"], 2), OSError()],
        ids=["fails", "hangs", "cannot-run"],
    )
    def test_a_failing_query_is_none_rather_than_an_error(self, monkeypatch, error):
        def raising_run(*a, **k):
            raise error

        monkeypatch.setattr(capture.subprocess, "run", raising_run)

        assert capture._x11_active_window() is None

    def test_wayland_cannot_name_another_apps_window_and_does_not_try(self, monkeypatch):
        # Xwayland's `_NET_ACTIVE_WINDOW` only ever knows about other X11
        # clients, so an answer from it would be wrong, not partial.
        _set_session_type(monkeypatch, "wayland")
        calls = []
        self._answer(monkeypatch, calls=calls)

        assert capture._x11_active_window() is None
        assert calls == []

    @pytest.mark.parametrize(
        "provider_cls",
        (capture.X11WindowGeometryProvider, capture.XwininfoWindowGeometryProvider),
        ids=lambda c: c.__name__,
    )
    def test_both_x11_providers_answer_with_it(self, monkeypatch, provider_cls):
        self._answer(
            monkeypatch,
            props=_xprop_output(11716, frame="0, 0, 37, 0", title="general - Slack"),
            info=_xwininfo_output(self.WIN_ID, "general - Slack", 2332, 327, 1199, 778),
        )

        assert provider_cls().active_window() == (
            "general - Slack", QRectF(2332, 290, 1199, 815)
        )


class _FakeUser32Foreground(_FakeUser32Windows):
    """`_FakeUser32Windows` plus the two calls `active_window` adds: which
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
            capture.ctypes,
            "windll",
            SimpleNamespace(
                user32=_FakeUser32Foreground(windows, foreground, pids),
                dwmapi=_FakeDwmapi(cloaked=cloaked, frame_bounds=frame_bounds),
                kernel32=SimpleNamespace(GetCurrentProcessId=lambda: self.OWN_PID),
            ),
            raising=False,
        )
        return capture.WindowsWindowGeometryProvider()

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
            provider, "monitor_map",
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

        assert capture.WindowsWindowGeometryProvider().active_window() is None


class TestTheHoverPathQueriesCannotHang:
    """`window_at`/`window_named_at` run from mouseMoveEvent while Window
    mode is armed -- on the UI thread, on every cache miss. Without a
    timeout an X server that stops answering wedges the pointer mid-drag
    rather than merely finding no windows. Every other X11 query in the
    module already passed one.
    """

    def _run_recording(self, monkeypatch):
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command[0], kwargs.get("timeout")))
            raise OSError("not really running this")

        monkeypatch.setattr(capture.subprocess, "run", fake_run)
        monkeypatch.setattr(capture.shutil, "which", lambda name: f"/usr/bin/{name}")
        return calls

    def test_wmctrl_is_given_a_timeout(self, monkeypatch):
        calls = self._run_recording(monkeypatch)
        provider = capture.X11WindowGeometryProvider()

        provider.list_windows()

        assert calls, "wmctrl was never run"
        assert all(timeout is not None for _name, timeout in calls), calls

    def test_xwininfo_is_given_a_timeout(self, monkeypatch):
        calls = self._run_recording(monkeypatch)
        provider = capture.XwininfoWindowGeometryProvider()

        provider.list_windows()

        assert calls, "xwininfo was never run"
        assert all(timeout is not None for _name, timeout in calls), calls


class TestPairMonitorsWithScreens:
    """Which Win32 monitor's pixels belong on which Qt screen."""

    def test_same_sized_monitors_listed_in_another_order_are_paired_by_place(self):
        from snipux.capture import _pair_monitors_with_screens

        left = QRectF(0, 0, 1920, 1080)
        right = QRectF(1920, 0, 1920, 1080)
        # Qt lists the primary (here the right-hand one) first.
        mapping = _pair_monitors_with_screens(
            [(left, 1.0), (right, 1.0)], [QRectF(right), QRectF(left)]
        )
        assert [(physical, logical) for physical, logical, _ in mapping] == [
            (right, right), (left, left),
        ]

    def test_screens_whose_corners_do_not_line_up_are_paired_by_index(self):
        from snipux.capture import _pair_monitors_with_screens

        mapping = _pair_monitors_with_screens(
            [(QRectF(0, 0, 3840, 2160), 2.0), (QRectF(3840, 0, 1920, 1080), 1.0)],
            [QRectF(0, 0, 1920, 1080), QRectF(1920, 0, 1920, 1080)],
        )
        assert [scale for _, _, scale in mapping] == [2.0, 1.0]

    def test_a_pair_whose_sizes_disagree_gives_no_map(self):
        from snipux.capture import _pair_monitors_with_screens

        assert _pair_monitors_with_screens(
            [(QRectF(0, 0, 1920, 1080), 1.0)], [QRectF(0, 0, 2560, 1440)]
        ) == []
