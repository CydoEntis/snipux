"""The frozen frame, and the registry that tries the backends in order."""

import os
import shutil
import subprocess
import sys

import jeepney
import pytest
from PySide6.QtCore import QPointF, QRect, QRectF, QSizeF
from PySide6.QtGui import QImage, qRgb
from PySide6.QtWidgets import QApplication

from snipux import dbus
from snipux.capture import (
    BackendRegistry,
    build_linux_registry,
    CaptureError,
    detect_session_type,
    Frame,
    screens as capture_screens,
    UnsupportedPlatformBackend,
)
from snipux.capture.builders import build_wayland_registry, build_x11_registry
from snipux.capture.qt_native import QtNativeX11Backend
from snipux.capture.x11_tools import MaimBackend

from capture_fakes import (
    FakeBackend,
    FakeQGuiApplication,
    FakeScreen,
    make_frame,
    placeholder_png_writer,
    set_session_type,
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
            FakeScreen(QRect(0, 0, 800, 600)),
            FakeScreen(QRect(800, 0, 1024, 768)),
        ]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        result = capture_screens.virtual_desktop_geometry()

        assert result == QRectF(0, 0, 1824, 768)

    def test_qt_native_and_shell_out_backends_agree_on_the_geometry(self, monkeypatch):
        # Per PLAN.md review point 3: both backend families must derive
        # their logical origin/size from the same helper, not two
        # independently-written union loops that could drift apart.
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")
        screens = [FakeScreen(QRect(-100, 0, 300, 200))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        monkeypatch.setattr(subprocess, "run", placeholder_png_writer())

        qt_frame = QtNativeX11Backend().capture()
        maim_frame = MaimBackend().capture()

        assert qt_frame.logical_origin == maim_frame.logical_origin == QPointF(-100, 0)
        assert qt_frame.logical_size == maim_frame.logical_size == QSizeF(300, 200)


class TestBuildLinuxRegistry:
    """SNX-86: `platform.linux.LinuxPlatform.build_capture_registry()`
    forwards here -- this is where the session-type branching that used to
    live in `registries.build_default_registry()` actually lives now.
    """

    def test_returns_wayland_registry_on_a_wayland_session(self, monkeypatch):
        set_session_type(monkeypatch, "wayland")

        registry = build_linux_registry()

        assert [b.name() for b in registry] == [
            b.name() for b in build_wayland_registry()
        ]

    def test_returns_x11_registry_on_an_x11_session(self, monkeypatch):
        set_session_type(monkeypatch, "x11")

        registry = build_linux_registry()

        assert [b.name() for b in registry] == [
            b.name() for b in build_x11_registry()
        ]

    def test_returns_both_registries_concatenated_on_an_unknown_session(self, monkeypatch):
        # Neither registry is preferred: every backend gates itself with its
        # own is_available(), so offering both is how an unrecognised
        # session type still finds whatever is actually installed instead
        # of failing outright.
        set_session_type(monkeypatch, None)

        registry = build_linux_registry()

        expected = [b.name() for b in build_wayland_registry()] + [
            b.name() for b in build_x11_registry()
        ]
        assert [b.name() for b in registry] == expected


class TestUnsupportedPlatformBackend:
    """SNX-86: what `platform.darwin.DarwinPlatform.build_capture_registry()`
    registers in place of a real backend, until one exists (SNX-88 gave
    Windows a real one, so it no longer uses this placeholder).
    """

    def test_is_never_available(self):
        assert UnsupportedPlatformBackend("Windows").is_available() is False

    def test_unavailable_reason_names_the_platform(self):
        backend = UnsupportedPlatformBackend("Windows")

        assert "Windows" in backend.unavailable_reason()

    def test_capture_raises_rather_than_pretending_to_work(self):
        backend = UnsupportedPlatformBackend("Windows")

        with pytest.raises(NotImplementedError):
            backend.capture()

    def test_registry_capture_reports_it_as_a_true_failure_not_silence(self):
        # is_available() is always False, so BackendRegistry.capture() skips
        # it entirely and CaptureError ends up with an empty failures list --
        # the same "no backend was even available to try" case a fresh
        # install with no tooling hits, which still has to produce a clear
        # message rather than a bare, empty-summary exception.
        registry = BackendRegistry([UnsupportedPlatformBackend("Windows")])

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

        assert dbus.open_dbus_connection(bus="SESSION") == "the connection"
        assert asked == ["SESSION"]
