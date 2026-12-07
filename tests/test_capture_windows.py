"""Capturing on Windows."""

import sys
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPointF, QRect, QRectF, QSizeF
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap, qRgb
from PySide6.QtWidgets import QApplication

from snipux import app
from snipux.capture import (
    build_windows_registry,
    Frame,
    screens as capture_screens,
    win32_blit,
    win32_screens,
    WindowsWindowGeometryProvider,
)
from snipux.capture.qt_native import QtNativeWindowsBackend
from snipux.capture.win32_gdi import Win32GdiBackend
from snipux.capture.win32_monitors import Win32MonitorsBackend

from capture_fakes import (
    FakeGdi32,
    FakeQGuiApplication,
    FakeScreen,
    FakeUser32,
    patch_win32_dll,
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


class TestQtNativeWindowsBackend:
    """SNX-88: verified against a real three-monitor Windows desktop (one
    screen to the right of the primary, one above-and-left of it) that
    `QScreen.grabWindow(0)`, grabbed per-screen and composited the same way
    `QtNativeX11Backend` already does, returns each monitor's real pixels
    rather than the black image Wayland hands back or a copy of just the
    primary display.
    """

    def test_is_available_only_on_windows(self, monkeypatch):
        backend = QtNativeWindowsBackend()

        monkeypatch.setattr(sys, "platform", "win32")
        assert backend.is_available() is True

        monkeypatch.setattr(sys, "platform", "linux")
        assert backend.is_available() is False

    def test_unavailable_reason_matches_availability(self, monkeypatch):
        backend = QtNativeWindowsBackend()

        monkeypatch.setattr(sys, "platform", "win32")
        assert backend.unavailable_reason() is None

        monkeypatch.setattr(sys, "platform", "darwin")
        assert backend.unavailable_reason() == "not running on Windows"

    def test_capture_covers_every_monitor_including_one_above_and_left(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        # Mirrors the real desktop this backend was verified against:
        # negative x *and* negative y in the same virtual desktop.
        screens = [
            FakeScreen(QRect(0, 0, 2560, 1440)),
            FakeScreen(QRect(2560, 0, 2560, 1440)),
            FakeScreen(QRect(1164, -1440, 2560, 1440)),
        ]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        frame = QtNativeWindowsBackend().capture()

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

        class _NullGrabScreen(FakeScreen):
            def grabWindow(self, window_id):
                return QPixmap()

        screens = [
            FakeScreen(QRect(0, 0, 100, 50)),
            _NullGrabScreen(QRect(100, 0, 100, 50)),
        ]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))

        with pytest.raises(RuntimeError):
            QtNativeWindowsBackend().capture()


class TestWin32GdiBackend:
    """SNX-88: the fallback for when qt-native doesn't cover the whole
    virtual desktop -- a single BitBlt of the region GetSystemMetrics
    reports as the virtual screen, via ctypes (no new dependency).
    """

    def test_is_available_only_on_windows(self, monkeypatch):
        backend = Win32GdiBackend()

        monkeypatch.setattr(sys, "platform", "win32")
        assert backend.is_available() is True

        monkeypatch.setattr(sys, "platform", "linux")
        assert backend.is_available() is False

    def test_unavailable_reason_matches_availability(self, monkeypatch):
        backend = Win32GdiBackend()

        monkeypatch.setattr(sys, "platform", "win32")
        assert backend.unavailable_reason() is None

        monkeypatch.setattr(sys, "platform", "darwin")
        assert backend.unavailable_reason() == "not running on Windows"

    def test_capture_blits_the_gsm_reported_region_in_one_call(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        # A monitor left of the primary, like _virtual_desktop_geometry()
        # sees on X11's equivalent test -- the logical rect this backend
        # reports must still come from Qt, not from GDI's own numbers.
        screens = [FakeScreen(QRect(-100, 0, 300, 200))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        user32 = FakeUser32({76: -100, 77: 0, 78: 300, 79: 200})
        gdi32 = FakeGdi32()
        patch_win32_dll(monkeypatch, user32, gdi32)

        frame = Win32GdiBackend().capture()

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
        screens = [FakeScreen(QRect(0, 0, 100, 50))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        user32 = FakeUser32({76: 0, 77: 0, 78: 100, 79: 50})
        gdi32 = FakeGdi32(bitblt_ok=False)
        patch_win32_dll(monkeypatch, user32, gdi32)

        with pytest.raises(RuntimeError, match="BitBlt"):
            Win32GdiBackend().capture()

        assert user32.released == [user32._dc]

    def test_capture_raises_when_get_dibits_fails(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        screens = [FakeScreen(QRect(0, 0, 100, 50))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        user32 = FakeUser32({76: 0, 77: 0, 78: 100, 79: 50})
        gdi32 = FakeGdi32(getdibits_ok=False)
        patch_win32_dll(monkeypatch, user32, gdi32)

        with pytest.raises(RuntimeError, match="GetDIBits"):
            Win32GdiBackend().capture()

    def test_capture_raises_when_the_reported_virtual_screen_is_empty(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        user32 = FakeUser32({76: 0, 77: 0, 78: 0, 79: 0})
        gdi32 = FakeGdi32()
        patch_win32_dll(monkeypatch, user32, gdi32)

        with pytest.raises(RuntimeError, match="GetSystemMetrics"):
            Win32GdiBackend().capture()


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


class _GrabbingScreen(FakeScreen):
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
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        return QtNativeWindowsBackend().capture()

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
            FakeScreen(QRect(-2560, -1440, 2560, 1440)),
            FakeScreen(QRect(0, 0, 2560, 1440)),
        ]
        frame = self._capture(monkeypatch, screens)

        assert frame.screen_frames == ()

    def test_gdi_splits_its_physical_blit_into_each_monitor(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        screens = _mixed_scale_screens()
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        # One physical virtual screen: laptop 300x150 at 0, monitor 200x100
        # at native x 300.
        blit = QImage(500, 150, QImage.Format.Format_RGB32)
        blit.fill(0)
        painter = QPainter(blit)
        painter.drawImage(0, 0, screens[0].native)
        painter.drawImage(300, 0, screens[1].native)
        painter.end()
        monkeypatch.setattr(
            Win32GdiBackend, "_blit_to_image", lambda self, *args: blit
        )
        monkeypatch.setattr(
            win32_screens,
            "monitor_map",
            lambda: [
                (QRectF(0, 0, 300, 150), QRectF(0, 0, 200, 100), 1.5),
                (QRectF(300, 0, 200, 100), QRectF(300, 0, 200, 100), 1.0),
            ],
        )
        patch_win32_dll(
            monkeypatch, FakeUser32({76: 0, 77: 0, 78: 500, 79: 150}), FakeGdi32()
        )

        frame = Win32GdiBackend().capture()

        assert _same_pixels(frame.crop(QRectF(0, 0, 200, 100)).image, screens[0].native)
        assert _same_pixels(frame.crop(QRectF(300, 0, 200, 100)).image, screens[1].native)

    def test_gdi_refuses_mixed_scale_it_cannot_map(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(
            capture_screens, "QGuiApplication", FakeQGuiApplication(_mixed_scale_screens())
        )
        monkeypatch.setattr(win32_screens, "monitor_map", lambda: [])
        patch_win32_dll(
            monkeypatch, FakeUser32({76: 0, 77: 0, 78: 500, 79: 150}), FakeGdi32()
        )

        with pytest.raises(RuntimeError, match="differ in scale"):
            Win32GdiBackend().capture()


def _bgrx_bytes(image: QImage) -> bytes:
    """An RGB32 image as the top-down BGRX bytes a GDI blit hands back."""
    image = image.convertToFormat(QImage.Format.Format_RGB32)
    return image.constBits()[:image.sizeInBytes()].tobytes()


class TestWin32MonitorsBackend:
    """Every monitor is grabbed on its own thread and placed by its logical
    rect. The blit itself is faked: what is under test is which rect each
    grab asks for and where its pixels land."""

    def _fake_grabs(self, monkeypatch, by_physical_origin):
        asked = []

        def grab(x, y, width, height):
            asked.append((x, y, width, height))
            return _bgrx_bytes(by_physical_origin[(x, y)])

        monkeypatch.setattr(win32_blit, "grab_rect", grab)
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
            capture_screens,
            "QGuiApplication",
            FakeQGuiApplication([FakeScreen(rect) for rect in rects]),
        )
        monkeypatch.setattr(
            win32_screens,
            "monitor_map",
            lambda: [(QRectF(rect), QRectF(rect), 1.0) for rect in rects],
        )
        asked = self._fake_grabs(
            monkeypatch, {(0, 0): left, (40, 0): right, (19, -20): above}
        )

        frame = Win32MonitorsBackend().capture()

        assert sorted(asked) == [(0, 0, 40, 20), (19, -20, 40, 20), (40, 0, 40, 20)]
        assert frame.logical_origin == QPointF(0, -20)
        assert frame.logical_size == QSizeF(80, 40)
        assert _same_pixels(frame.crop(QRectF(0, 0, 40, 20)).image, left)
        assert _same_pixels(frame.crop(QRectF(40, 0, 40, 20)).image, right)
        assert _same_pixels(frame.crop(QRectF(19, -20, 40, 20)).image, above)

    def test_mixed_scale_keeps_each_monitor_at_native_resolution(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        screens = _mixed_scale_screens()
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        monkeypatch.setattr(
            win32_screens,
            "monitor_map",
            lambda: [
                (QRectF(0, 0, 300, 150), QRectF(0, 0, 200, 100), 1.5),
                (QRectF(300, 0, 200, 100), QRectF(300, 0, 200, 100), 1.0),
            ],
        )
        self._fake_grabs(
            monkeypatch, {(0, 0): screens[0].native, (300, 0): screens[1].native}
        )

        frame = Win32MonitorsBackend().capture()

        assert len(frame.screen_frames) == 2
        assert _same_pixels(frame.crop(QRectF(0, 0, 200, 100)).image, screens[0].native)
        assert _same_pixels(frame.crop(QRectF(300, 0, 200, 100)).image, screens[1].native)

    def test_refuses_when_the_monitors_cannot_be_mapped(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(win32_screens, "monitor_map", lambda: [])

        with pytest.raises(RuntimeError, match="could not be matched"):
            Win32MonitorsBackend().capture()

    def test_one_failed_monitor_fails_the_whole_capture(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        rects = [QRect(0, 0, 40, 20), QRect(40, 0, 40, 20)]
        monkeypatch.setattr(
            capture_screens,
            "QGuiApplication",
            FakeQGuiApplication([FakeScreen(rect) for rect in rects]),
        )
        monkeypatch.setattr(
            win32_screens,
            "monitor_map",
            lambda: [(QRectF(rect), QRectF(rect), 1.0) for rect in rects],
        )

        def grab(x, y, width, height):
            if x == 40:
                raise RuntimeError("win32-monitors: BitBlt failed")
            return _bgrx_bytes(_patterned_image(width, height, blue=1))

        monkeypatch.setattr(win32_blit, "grab_rect", grab)

        with pytest.raises(RuntimeError, match="BitBlt failed"):
            Win32MonitorsBackend().capture()


class TestBuildWindowsRegistry:
    """SNX-88: `platform.windows.WindowsPlatform.build_capture_registry()`
    forwards here, the same way Linux's does to `build_linux_registry()`.
    """

    def test_registers_backends_in_the_required_order(self):
        registry = build_windows_registry()

        assert [backend.name() for backend in registry] == [
            "win32-monitors",
            "qt-native",
            "win32-gdi",
        ]

    def test_capture_falls_through_from_qt_native_to_the_gdi_backend(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        screens = [FakeScreen(QRect(0, 0, 100, 50))]
        monkeypatch.setattr(capture_screens, "QGuiApplication", FakeQGuiApplication(screens))
        monkeypatch.setattr(
            QtNativeWindowsBackend,
            "capture",
            Mock(side_effect=RuntimeError("qt-native boom")),
        )
        user32 = FakeUser32({76: 0, 77: 0, 78: 100, 79: 50})
        gdi32 = FakeGdi32()
        patch_win32_dll(monkeypatch, user32, gdi32)

        registry = build_windows_registry()
        frame = registry.capture()

        assert isinstance(frame, Frame)
        assert not frame.image.isNull()


class TestPairMonitorsWithScreens:
    """Which Win32 monitor's pixels belong on which Qt screen."""

    def test_same_sized_monitors_listed_in_another_order_are_paired_by_place(self):
        left = QRectF(0, 0, 1920, 1080)
        right = QRectF(1920, 0, 1920, 1080)
        # Qt lists the primary (here the right-hand one) first.
        mapping = win32_screens.pair_monitors_with_screens(
            [(left, 1.0), (right, 1.0)], [QRectF(right), QRectF(left)]
        )
        assert [(physical, logical) for physical, logical, _ in mapping] == [
            (right, right), (left, left),
        ]

    def test_screens_whose_corners_do_not_line_up_are_paired_by_index(self):
        mapping = win32_screens.pair_monitors_with_screens(
            [(QRectF(0, 0, 3840, 2160), 2.0), (QRectF(3840, 0, 1920, 1080), 1.0)],
            [QRectF(0, 0, 1920, 1080), QRectF(1920, 0, 1920, 1080)],
        )
        assert [scale for _, _, scale in mapping] == [2.0, 1.0]

    def test_a_pair_whose_sizes_disagree_gives_no_map(self):
        assert win32_screens.pair_monitors_with_screens(
            [(QRectF(0, 0, 1920, 1080), 1.0)], [QRectF(0, 0, 2560, 1440)]
        ) == []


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

        got = win32_screens.to_logical(QRectF(300, 600, 1200, 900), mapping=self.SCALED)

        assert got == QRectF(200, 400, 800, 600)

    def test_at_100_percent_nothing_moves(self):
        # The case the development machine has, and the reason the bug was
        # invisible: the conversion must be exactly the identity here.
        provider = self._provider()
        mapping = [(QRectF(0, 0, 2560, 1440), QRectF(0, 0, 2560, 1440), 1.0)]

        rect = QRectF(700, 1330, 1123, 74)

        assert win32_screens.to_logical(rect, mapping=mapping) == rect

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
        got = win32_screens.to_logical(QRectF(2560, 0, 1500, 900), mapping=mapping)

        assert got == QRectF(2560, 0, 1000, 600)

    def test_a_negative_origin_survives(self):
        # A monitor mounted above the primary has a negative y in both
        # spaces -- an abs() or a bare divide moves it a whole monitor.
        provider = self._provider()
        mapping = [(QRectF(1164, -2160, 3840, 2160), QRectF(1164, -1440, 2560, 1440), 1.5)]

        got = win32_screens.to_logical(QRectF(1164, -2160, 1500, 900), mapping=mapping)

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
        assert win32_screens.to_logical(mostly_second, mapping=mapping).width() == 800 / 1.5

    def test_no_verified_map_leaves_the_rect_exactly_as_it_was(self):
        # The safety property: when the monitors cannot be matched up, the
        # conversion is the identity -- which is precisely today's
        # behaviour, and already correct wherever the scales are 1.0. A
        # guess would be worse than doing nothing.
        provider = self._provider()
        rect = QRectF(10, 20, 300, 400)

        assert win32_screens.to_logical(rect, mapping=[]) == rect

    def test_a_rect_on_no_known_monitor_is_left_alone(self):
        # A staggered desk leaves gaps inside the bounding box that no
        # display shows. Inventing a scale for one would be worse than
        # returning what Windows said.
        provider = self._provider()
        rect = QRectF(9000, 9000, 100, 100)

        assert win32_screens.to_logical(rect, mapping=self.SCALED) == rect

    def test_the_map_is_empty_off_windows(self):
        # `monitor_map` is guarded by `is_available()`, so importing and
        # calling this on Linux -- where the rest of this file's tests run
        # -- must be a no-op rather than an AttributeError on ctypes.windll.
        provider = self._provider()

        if not provider.is_available():
            assert win32_screens.monitor_map() == []
