"""Building, showing and revealing the overlay, over one screen or several."""

import gc
import weakref
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QMargins
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPixmap, qRgb
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux.capture.qt_native import QtNativeWindowsBackend
from snipux import platform
from snipux import setup_desktop
from snipux.capture import BackendRegistry, Frame
from snipux.design import tokens
from snipux.capture import UnsupportedGeometryProvider
from snipux.overlay import OverlayWindow, monitors, open_overlay

from overlay_support import (
    _FailingCaptureBackend,
    _FakeCaptureBackend,
    _FakeWindowProvider,
    _close_stray_toplevel_windows,
    _send_move,
    _wait_for_the_grab,
    make_frame,
    qapp,
)


class TestUnsupportedGeometryProvider:
    def test_is_unavailable_and_reports_no_windows(self):
        provider = UnsupportedGeometryProvider()

        assert provider.is_available() is False
        assert provider.window_at(QPointF(10, 10)) is None


class TestOverlayWindowOnDismissed:
    """`on_dismissed` ends the whole multi-output Wayland session.

    It is wired through `closeEvent`, deliberately not `hideEvent`, since
    `delayed.start` also plain-hides a surface mid-countdown and
    re-shows it moments later.
    """

    def test_close_calls_on_dismissed(self):
        calls = []
        overlay = OverlayWindow(make_frame(), on_dismissed=lambda: calls.append(1))

        overlay.close()

        assert calls == [1]

    def test_hide_alone_does_not_call_on_dismissed(self):
        calls = []
        overlay = OverlayWindow(make_frame(), on_dismissed=lambda: calls.append(1))

        overlay.hide()

        assert calls == []

    def test_on_dismissed_defaults_to_none_and_close_does_not_raise(self):
        overlay = OverlayWindow(make_frame())

        overlay.close()  # must not raise for lack of a callback


class TestOverlayWindowShowOnScreen:
    """SNX-58 AC: 'the overlay covers the whole screen on Wayland without
    relying on setting its own window position' and 'the overlay is above
    other windows and takes keyboard focus when it opens.'
    """

    def test_none_screen_falls_back_to_a_plain_show(self):
        overlay = OverlayWindow(make_frame())

        overlay.show_on_screen(None)

        assert overlay.isVisible()
        assert not overlay.isFullScreen()

    def test_a_real_screen_requests_fullscreen_instead_of_a_plain_show(self):
        overlay = OverlayWindow(make_frame())
        screen = QApplication.primaryScreen()
        assert screen is not None  # the offscreen platform still reports one

        overlay.show_on_screen(screen)

        assert overlay.isVisible()
        assert overlay.isFullScreen()


class TestOpenOverlay:
    """SNX-58: `open_overlay` is where the session type app already
    detected (never assumed, per CLAUDE.md) turns into either a single
    `OverlayWindow` (X11, or a single-monitor Wayland session) or a
    Wayland multi-monitor group -- see its own docstring for the split.
    """

    def test_x11_shows_one_overlay_window_spanning_every_monitor(self):
        frame = make_frame(image_size=(400, 200), logical_size=(400, 200))
        geometries = [QRectF(0, 0, 200, 200), QRectF(200, 0, 200, 200)]

        result = open_overlay(frame, geometries, wayland=False)

        assert isinstance(result, OverlayWindow)
        assert result.isVisible()
        assert not result.isFullScreen()
        assert result.desk.frame is frame
        assert result.desk.monitors == geometries

    def test_wayland_single_monitor_uses_the_frame_uncropped(self):
        frame = make_frame(image_size=(200, 200), logical_size=(200, 200))
        geometries = [QRectF(0, 0, 200, 200)]

        result = open_overlay(frame, geometries, wayland=True)

        assert result.desk.frame is frame
        assert result.desk.monitors == geometries
        assert result.session.on_dismissed is None

    def test_wayland_multi_monitor_crops_the_primary_window_to_its_own_monitor(self):
        frame = make_frame(image_size=(400, 200), logical_size=(400, 200))
        geometries = [QRectF(0, 0, 200, 200), QRectF(200, 0, 200, 200)]

        result = open_overlay(frame, geometries, wayland=True)

        assert result.desk.frame.logical_origin == geometries[0].topLeft()
        assert result.desk.frame.logical_size == geometries[0].size()
        assert result.desk.monitors == geometries
        assert result.session.on_dismissed is not None

    def test_wayland_multi_monitor_builds_one_stationary_overlay_per_output(self):
        frame = make_frame(image_size=(600, 200), logical_size=(600, 200))
        geometries = [
            QRectF(0, 0, 200, 200),
            QRectF(200, 0, 200, 200),
            QRectF(400, 0, 200, 200),
        ]

        result = open_overlay(frame, geometries, wayland=True)
        members = [
            widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, OverlayWindow) and widget.session.on_dismissed == result.session.on_dismissed
        ]

        assert sorted(
            (
                member.desk.frame.logical_origin.x(),
                member.desk.frame.logical_origin.y(),
                member.desk.frame.logical_size.width(),
                member.desk.frame.logical_size.height(),
            )
            for member in members
        ) == sorted(
            (rect.x(), rect.y(), rect.width(), rect.height()) for rect in geometries
        )
        assert all(member.isVisible() for member in members)

    def test_closing_any_wayland_surface_closes_the_whole_session(self):
        dismissed = []
        frame = make_frame(image_size=(400, 200), logical_size=(400, 200))
        geometries = [QRectF(0, 0, 200, 200), QRectF(200, 0, 200, 200)]

        result = open_overlay(
            frame, geometries, wayland=True, on_dismissed=lambda: dismissed.append(True)
        )
        members = [
            widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, OverlayWindow) and widget.session.on_dismissed == result.session.on_dismissed
        ]
        next(member for member in members if member is not result).close()

        assert members and all(not member.isVisible() for member in members)
        assert dismissed == [True]

    def test_the_initially_interactive_window_is_shown_last(self, monkeypatch):
        # A compositor gives the keyboard to the window it maps last. Shown
        # first, the initial surface can lose it to a peer: on two monitors
        # under Wayland, Enter and Esc then do nothing until it is clicked.
        shown = []

        real_show = OverlayWindow.show_on_screen

        def recording_show(self, screen):
            shown.append(self.desk.span)
            real_show(self, screen)

        monkeypatch.setattr(OverlayWindow, "show_on_screen", recording_show)
        frame = make_frame(image_size=(600, 200), logical_size=(600, 200))
        geometries = [QRectF(0, 0, 200, 200), QRectF(200, 0, 200, 200), QRectF(400, 0, 200, 200)]

        open_overlay(frame, geometries, wayland=True)

        assert shown == [geometries[1], geometries[2], geometries[0]]

    def test_moving_to_another_surface_continues_window_mode_without_remapping(self):
        activated = []
        frame = make_frame(image_size=(400, 200), logical_size=(400, 200))
        geometries = [QRectF(0, 0, 200, 200), QRectF(200, 0, 200, 200)]
        result = open_overlay(
            frame,
            geometries,
            wayland=True,
            geometry_provider=_FakeWindowProvider(QRectF(0, 0, 400, 200)),
            on_active_changed=activated.append,
        )
        members = [
            widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, OverlayWindow) and widget.session.on_dismissed == result.session.on_dismissed
        ]
        other = next(member for member in members if member is not result)
        assert result.chooser.row.isVisible()
        assert not other.chooser.row.isVisible()
        result.choosing.on_mode("Window")

        other.mouseMoveEvent(
            QMouseEvent(
                QEvent.Type.MouseMove,
                QPointF(10, 10),
                QPointF(210, 10),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )

        assert activated == [other]
        assert other.picking.window_armed is True
        assert other.chooser.row.isVisible()
        assert not result.chooser.row.isVisible()
        assert other.desk.frame.logical_origin == geometries[1].topLeft()
        assert result.desk.frame.logical_origin == geometries[0].topLeft()

    def test_a_press_on_another_output_replaces_an_unannotated_region(self):
        activated = []
        frame = make_frame(image_size=(400, 200), logical_size=(400, 200))
        geometries = [QRectF(0, 0, 200, 200), QRectF(200, 0, 200, 200)]
        result = open_overlay(
            frame, geometries, wayland=True, on_active_changed=activated.append
        )
        members = [
            widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, OverlayWindow) and widget.session.on_dismissed == result.session.on_dismissed
        ]
        other = next(member for member in members if member is not result)
        result.set_selection(QRect(20, 20, 100, 80))

        other.mouseMoveEvent(
            QMouseEvent(
                QEvent.Type.MouseMove,
                QPointF(10, 10),
                QPointF(210, 10),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        assert activated == []
        assert result.selection.rect == QRect(20, 20, 100, 80)
        assert not other.chooser.row.isVisible()

        other.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                QPointF(10, 10),
                QPointF(210, 10),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )

        assert activated == [other]
        assert result.selection.rect is None
        assert other.selection.rect == QRect(10, 10, 0, 0)
        assert other.chooser.phase == "collapsed"
        assert not other.chooser.row.isVisible()
        assert not result.chooser.row.isVisible()

    def test_an_armed_recording_can_be_redrawn_on_another_output(self):
        requested = []
        reselections = []
        frame = make_frame(image_size=(400, 200), logical_size=(400, 200))
        geometries = [QRectF(0, 0, 200, 200), QRectF(200, 0, 200, 200)]
        result = open_overlay(
            frame,
            geometries,
            wayland=True,
            on_recording_requested=lambda *args: requested.append(args),
            on_recording_reselect=lambda: reselections.append(True),
        )
        members = [
            widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, OverlayWindow) and widget.session.on_dismissed == result.session.on_dismissed
        ]
        other = next(member for member in members if member is not result)
        result.chooser.set_kind("record")
        result.commit_selection(QRect(20, 20, 100, 80))
        assert result.recording.armed is True

        other.mousePressEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonPress,
                QPointF(10, 10),
                QPointF(210, 10),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        other.mouseMoveEvent(
            QMouseEvent(
                QEvent.Type.MouseMove,
                QPointF(50, 50),
                QPointF(250, 50),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        other.mouseReleaseEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                QPointF(50, 50),
                QPointF(250, 50),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )

        assert reselections == [True]
        assert result.recording.armed is False
        assert other.recording.armed is True
        assert len(requested) == 2
        assert requested[-1][0] == QRectF(210, 10, 40, 40)

    def test_a_delayed_capture_hides_and_restores_every_output(self):
        frame = make_frame(image_size=(400, 200), logical_size=(400, 200))
        geometries = [QRectF(0, 0, 200, 200), QRectF(200, 0, 200, 200)]
        result = open_overlay(frame, geometries, wayland=True)
        members = [
            widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, OverlayWindow) and widget.session.on_dismissed == result.session.on_dismissed
        ]
        result.delayed.delay = "3s"

        result.delayed.start("Region")

        assert all(not member.isVisible() for member in members)
        result.delayed.timer.stop()
        refreshed = make_frame(image_size=(400, 200), logical_size=(400, 200))
        active_crop = result.session._on_restore(result, refreshed)
        result.replace_frame(active_crop)
        result.show()
        assert all(member.isVisible() for member in members)
        assert sorted(member.desk.frame.image.width() for member in members) == [200, 200]

    def _delayed_pair(self):
        frame = make_frame(image_size=(400, 200), logical_size=(400, 200))
        geometries = [QRectF(0, 0, 200, 200), QRectF(200, 0, 200, 200)]
        dismissed = []
        result = open_overlay(
            frame, geometries, wayland=True, on_dismissed=lambda: dismissed.append(True)
        )
        [other] = [
            widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, OverlayWindow)
            and widget is not result
            and widget.session.on_dismissed == result.session.on_dismissed
        ]
        result.delayed.delay = "3s"
        result.delayed.start("Region")
        for _ in range(3):
            result.delayed.timer.timeout.emit()
        return result, other, dismissed

    def test_a_monitor_unplugged_during_the_wait_loses_its_window_alone(self):
        result, other, dismissed = self._delayed_pair()
        left = QRectF(result.desk.frame.logical_origin, result.desk.frame.logical_size)
        result.delayed.registry = BackendRegistry([_FakeCaptureBackend(make_frame(
            image_size=(200, 200), logical_size=(200, 200),
            logical_origin=(left.x(), left.y()),
        ))])

        _wait_for_the_grab(result)

        assert result.isVisible()
        assert not other.isVisible()
        assert dismissed == []
        result.close()
        assert dismissed == [True]

    def test_losing_the_monitor_the_snip_is_on_ends_it(self):
        result, other, dismissed = self._delayed_pair()
        gone = QRectF(result.desk.frame.logical_origin, result.desk.frame.logical_size)
        result.delayed.registry = BackendRegistry([_FakeCaptureBackend(make_frame(
            image_size=(200, 200), logical_size=(200, 200),
            logical_origin=(200 - gone.x(), 0),
        ))])

        _wait_for_the_grab(result)

        assert dismissed == [True]
        assert not result.isVisible() and not other.isVisible()


def _tagged_image(width: int, height: int, blue: int) -> QImage:
    """Distinct pixels, tagged per screen in blue -- a black gap reads as
    blue 0, a resample as a pixel that no longer matches its source."""
    image = QImage(width, height, QImage.Format.Format_RGB32)
    for x in range(width):
        for y in range(height):
            image.setPixel(x, y, qRgb(x % 256, y % 256, blue))
    return image


class _MixedScaleScreen:
    """Just what `capture.QtNativeWindowsBackend` asks of a QScreen."""

    def __init__(self, geometry: QRect, ratio: float, native: QImage):
        self._geometry = geometry
        self._ratio = ratio
        self.native = native

    def geometry(self) -> QRect:
        return self._geometry

    def devicePixelRatio(self) -> float:
        return self._ratio

    def grabWindow(self, window_id):
        pixmap = QPixmap.fromImage(self.native)
        pixmap.setDevicePixelRatio(self._ratio)
        return pixmap


def _capture_on(monkeypatch, screens: list[_MixedScaleScreen]) -> Frame:
    """A frame from the real Windows Qt backend, grabbing `screens`."""
    monkeypatch.setattr(
        "snipux.capture.screens.QGuiApplication",
        SimpleNamespace(screens=lambda: screens, primaryScreen=lambda: screens[0]),
    )
    return QtNativeWindowsBackend().capture()


class TestOpenOverlayMixedScale:
    """Windows with a 150% laptop as primary and a 100% monitor to its
    right. Qt6 keeps each screen's native top-left as its logical position,
    so the laptop is logical 200x100 at 0 and the monitor starts at native
    x 300: logical x 200..300 is no screen's. One window over that union
    showed a black strip and could not sit on both monitors' pixels.

    The frame comes from the real capture backend over faked screens, so
    this is the path a snip takes, not a hand-built Frame.
    """

    LAPTOP = QRectF(0, 0, 200, 100)
    MONITOR = QRectF(300, 0, 200, 100)

    def _open(self, monkeypatch, **kwargs):
        screens = [
            _MixedScaleScreen(self.LAPTOP.toRect(), 1.5, _tagged_image(300, 150, blue=120)),
            _MixedScaleScreen(self.MONITOR.toRect(), 1.0, _tagged_image(200, 100, blue=240)),
        ]
        frame = _capture_on(monkeypatch, screens)
        result = open_overlay(frame, [self.LAPTOP, self.MONITOR], wayland=False, **kwargs)
        members = {
            (widget.desk.frame.logical_origin.x(), widget.desk.frame.logical_origin.y()): widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, OverlayWindow)
            and widget.isVisible()
            and widget.session.on_dismissed == result.session.on_dismissed
        }
        return screens, result, members

    def test_each_monitor_gets_its_own_window_over_its_own_rect(self, monkeypatch):
        _screens, _result, members = self._open(monkeypatch)

        assert sorted(members) == [(0, 0), (300, 0)]
        assert QRectF(members[(0, 0)].geometry()) == self.LAPTOP
        assert QRectF(members[(300, 0)].geometry()) == self.MONITOR

    def test_each_window_shows_its_own_screens_native_pixels(self, monkeypatch):
        screens, _result, members = self._open(monkeypatch)

        for screen, origin in zip(screens, [(0, 0), (300, 0)]):
            shown = members[origin].desk.frame.image.convertToFormat(QImage.Format.Format_RGB32)
            assert shown == screen.native.convertToFormat(QImage.Format.Format_RGB32)

    def test_no_window_paints_a_black_gap(self, monkeypatch):
        _screens, _result, members = self._open(monkeypatch)

        for origin, blue in [((0, 0), 120), ((300, 0), 240)]:
            painted = members[origin].grab().toImage()
            # The bottom row, clear of the chooser and the close button.
            row = painted.height() - 2
            blues = {QColor(painted.pixel(x, row)).blue() for x in range(painted.width())}
            assert 0 not in blues
            # Dimmed or not, every pixel is this screen's, not the other's.
            assert max(blues) <= blue

    def test_a_snip_on_the_150_percent_screen_has_its_native_pixels(self, monkeypatch):
        screens, _result, members = self._open(monkeypatch)
        laptop = members[(0, 0)]

        laptop.set_selection(QRect(20, 10, 100, 60))
        image = laptop.delivery.rendered_image().convertToFormat(QImage.Format.Format_RGB32)

        assert (image.width(), image.height()) == (150, 90)
        assert image == screens[0].native.copy(QRect(30, 15, 150, 90)).convertToFormat(
            QImage.Format.Format_RGB32
        )

    def test_a_uniform_scale_desktop_keeps_the_single_window(self, monkeypatch):
        screens = [
            _MixedScaleScreen(QRect(0, 0, 200, 100), 1.0, _tagged_image(200, 100, blue=120)),
            _MixedScaleScreen(QRect(200, 0, 200, 100), 1.0, _tagged_image(200, 100, blue=240)),
        ]
        frame = _capture_on(monkeypatch, screens)

        result = open_overlay(
            frame, [QRectF(0, 0, 200, 100), QRectF(200, 0, 200, 100)], wayland=False
        )

        assert result.desk.frame is frame
        assert QRectF(result.geometry()) == QRectF(0, 0, 400, 100)


class TestOverlayHoldsTheWholeVirtualDesktop:
    """The overlay must keep the exact size of the frame it is showing.

    `paintEvent` draws the frozen frame with
    `drawImage(QRectF(self.rect()), ...)`, so the window's size *is* the
    scale the whole capture is drawn at. GNOME/Mutter treats a plain
    managed window's geometry as a suggestion and shrinks one this large to
    a single monitor's work area -- a 6400x1440 request came back as
    2560x1337. Every monitor then got crushed into that, and every
    coordinate the user dragged in was off by the same factor.

    There is no window manager under the offscreen platform these tests run
    on, so the resize itself cannot be reproduced here; what is asserted is
    the mechanism that prevents it -- fixed (min == max) size hints, which
    is what a WM honours.
    """

    def test_size_hints_pin_the_window_to_the_frames_size(self):
        frame = make_frame(image_size=(6400, 1440), logical_size=(6400, 1440))

        overlay = OverlayWindow(frame)

        assert overlay.minimumSize() == QSize(6400, 1440)
        assert overlay.maximumSize() == QSize(6400, 1440)

    def test_a_resize_cannot_shrink_the_window(self):
        # What Mutter attempts: shrink it to one monitor's work area.
        frame = make_frame(image_size=(6400, 1440), logical_size=(6400, 1440))
        overlay = OverlayWindow(frame)

        overlay.resize(2560, 1337)

        assert overlay.size() == QSize(6400, 1440)

    def test_the_frozen_frame_is_drawn_at_one_to_one(self):
        # The consequence that matters: with the window pinned, the frame is
        # drawn unscaled, so a selection means what it says.
        frame = make_frame(image_size=(6400, 1440), logical_size=(6400, 1440))
        overlay = OverlayWindow(frame)
        overlay.resize(2560, 1337)

        assert overlay.width() == frame.image.width()
        assert overlay.height() == frame.image.height()


class TestWaylandPicksTheInteractiveMonitor:
    """SNX-58 left the one interactive Wayland window on
    `monitor_geometries[0]` -- whatever `QGuiApplication.screens()` listed
    first, which Qt does not promise is the primary screen.
    """

    def test_prefers_the_hyprland_active_screen_over_the_primary(self, monkeypatch):
        primary = QRectF(QApplication.primaryScreen().geometry())
        elsewhere = QRectF(primary.right() + 100, 0, 640, 480)
        monkeypatch.setattr(
            platform.current,
            "active_screen_geometry",
            lambda: elsewhere.toRect(),
        )

        assert monitors.interactive_geometry([primary, elsewhere]) == elsewhere

    def test_prefers_the_primary_screen_when_the_platform_has_no_active_answer(
        self, monkeypatch
    ):
        primary = QRectF(QApplication.primaryScreen().geometry())
        elsewhere = QRectF(primary.right() + 100, 0, 640, 480)
        monkeypatch.setattr(
            platform.current, "active_screen_geometry", lambda: None
        )

        assert monitors.interactive_geometry([elsewhere, primary]) == primary

    def test_falls_back_to_the_first_entry_when_no_active_or_primary_matches(
        self, monkeypatch
    ):
        # Synthetic geometries matching no real screen -- every other test
        # in this file, and the offscreen platform generally.
        first = QRectF(0, 0, 200, 200)
        second = QRectF(200, 0, 200, 200)
        monkeypatch.setattr(
            platform.current, "active_screen_geometry", lambda: None
        )
        assert monitors.interactive_geometry([first, second]) == first

    def test_handles_an_empty_geometry_list(self):
        assert monitors.interactive_geometry([]) == QRectF()

    def test_returns_the_active_monitor_but_builds_every_output(self, monkeypatch):
        first = QRectF(0, 0, 200, 200)
        chosen = QRectF(200, 0, 200, 200)
        third = QRectF(400, 0, 200, 200)
        monkeypatch.setattr(
            monitors, "interactive_geometry", lambda geometries: chosen
        )
        frame = make_frame(image_size=(600, 200), logical_size=(600, 200))

        result = open_overlay(frame, [first, chosen, third], wayland=True)
        members = [
            widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, OverlayWindow) and widget.session.on_dismissed == result.session.on_dismissed
        ]

        assert QRectF(result.desk.frame.logical_origin, result.desk.frame.logical_size) == chosen
        assert sorted(
            (
                member.desk.frame.logical_origin.x(),
                member.desk.frame.logical_origin.y(),
                member.desk.frame.logical_size.width(),
                member.desk.frame.logical_size.height(),
            )
            for member in members
        ) == sorted((rect.x(), rect.y(), rect.width(), rect.height()) for rect in [first, chosen, third])


class TestOverlayIsRevealedNotAnimatedOpen:
    """Mutter stages a newly mapped window by scaling it up into place. Over
    a frozen desktop that reads as a page expanding across the very area
    being captured, so the compositor is left to play that animation on
    something invisible.
    """

    def _overlay(self):
        frame = make_frame(image_size=(800, 600), logical_size=(800, 600))
        return OverlayWindow(frame)

    def test_it_maps_fully_transparent(self):
        overlay = self._overlay()

        overlay.show_on_screen(None)

        assert overlay.windowOpacity() == 0.0

    def test_where_the_platform_skips_the_animation_it_maps_at_full_opacity(self, monkeypatch):
        # Nothing to wait out, so nothing to hide: the reveal wait was nearly
        # half of the time a snip took to appear.
        monkeypatch.setattr(
            platform.current, "skip_map_animation", lambda widget: True
        )
        overlay = self._overlay()

        overlay.show_on_screen(None)

        assert overlay.windowOpacity() == 1.0

    def test_wayland_skips_the_unsupported_opacity_workaround_when_noanim_is_set(
        self, monkeypatch
    ):
        monkeypatch.setattr(
            platform.current, "skip_map_animation", lambda widget: True
        )
        overlay = self._overlay()
        screen = QApplication.primaryScreen()
        opacity_calls = []
        monkeypatch.setattr(
            overlay, "setWindowOpacity", opacity_calls.append
        )

        overlay.show_on_screen(screen)
        overlay.close()

        assert opacity_calls == []

    def test_wayland_uses_platform_placement_without_requesting_fullscreen(
        self, monkeypatch
    ):
        monkeypatch.setattr(
            platform.current, "skip_map_animation", lambda widget: True
        )
        monkeypatch.setattr(
            platform.current,
            "place_capture_overlay",
            lambda widget, screen: True,
        )
        overlay = self._overlay()
        fullscreen_calls = []
        monkeypatch.setattr(overlay, "showFullScreen", lambda: fullscreen_calls.append(True))

        overlay.show_on_screen(QApplication.primaryScreen())

        assert overlay.isVisible()
        assert fullscreen_calls == []

    def test_the_platform_is_asked_before_the_window_exists(self, monkeypatch):
        # A window type is read when the native window is created, so asking
        # any later would change nothing.
        created = []
        monkeypatch.setattr(
            platform.current,
            "skip_map_animation",
            lambda widget: created.append(widget.testAttribute(Qt.WidgetAttribute.WA_WState_Created))
            or False,
        )

        self._overlay()

        assert created == [False]

    def test_the_reveal_brings_it_to_full_opacity(self):
        overlay = self._overlay()
        overlay.show_on_screen(None)

        overlay.reveal()

        assert overlay.windowOpacity() == 1.0

    def test_closing_goes_transparent_before_unmapping(self):
        # Mutter stages an unmap the same way it stages a map -- scaling the
        # window down and away -- which is the expanding page in reverse.
        # The opacity has to be set before the window is withdrawn, or the
        # compositor shrinks something still visible.
        overlay = self._overlay()
        overlay.show_on_screen(None)
        overlay.reveal()
        assert overlay.windowOpacity() == 1.0

        overlay.close()

        assert overlay.windowOpacity() == 0.0

    def test_closing_is_synchronous(self):
        # Deferring the close a frame to fade would let a second shortcut
        # press inside that gap be refused as "an overlay is already open":
        # close() is what tells AppController the session is over.
        overlay = self._overlay()
        overlay.show_on_screen(None)

        overlay.close()

        assert not overlay.isVisible()

    def test_closing_still_reports_the_dismissal_exactly_once(self):
        frame = make_frame(image_size=(800, 600), logical_size=(800, 600))
        calls = []
        overlay = OverlayWindow(frame, on_dismissed=lambda: calls.append(True))
        overlay.show_on_screen(None)

        overlay.close()

        assert calls == [True]

    def test_a_reveal_after_it_closed_does_not_revive_it(self):
        # Esc, or a forwarded second request, can close the window inside
        # the delay; bringing it back by opacity alone would be worse than
        # the animation ever was.
        overlay = self._overlay()
        overlay.show_on_screen(None)
        overlay.close()

        overlay.reveal()

        assert not overlay.isVisible()


class TestTheOverlayTakesTheKeyboard:
    """Every shortcut in the overlay depends on the window actually being
    the one the keyboard is talking to, which `activateWindow()` only
    *asks* for -- and which Windows refuses to a process that is not
    already in front. The overlay is never in front: a global hotkey opens
    it over whatever the user was using.
    """

    def test_showing_it_asks_the_seam_for_the_keyboard(self, monkeypatch):
        asked = []
        monkeypatch.setattr(
            platform.current, "take_keyboard_focus",
            lambda widget: asked.append(widget) or True,
        )
        frame = make_frame(image_size=(120, 90), logical_size=(120, 90))
        overlay = OverlayWindow(frame)

        # show_on_screen, not show(): that is the path app opens a snip
        # through, and the one that raises and activates.
        overlay.show_on_screen(None)
        QTest.qWaitForWindowExposed(overlay)

        assert asked == [overlay]

    def test_a_platform_that_refuses_does_not_stop_the_snip(self, monkeypatch):
        # Best-effort: a snip whose keyboard shortcuts are unavailable is
        # still a snip, and the mouse works either way.
        monkeypatch.setattr(
            platform.current, "take_keyboard_focus", lambda widget: False
        )
        frame = make_frame(image_size=(120, 90), logical_size=(120, 90))
        overlay = OverlayWindow(frame)

        overlay.show_on_screen(None)
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(10, 10, 60, 40))

        assert overlay.selection.rect == QRect(10, 10, 60, 40)


class TestTheOverlayTakesTheKeyboardBackAfterADelay:
    """A delayed capture hides the overlay, counts down and shows it again.
    Coming back, it has to ask for the keyboard as it did when it opened:
    whatever the user set up during the countdown has the foreground by
    then, and on Windows the keys went on going to that."""

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _reopened_after_a_delay(self, monkeypatch, backend):
        asked = []
        monkeypatch.setattr(
            platform.current, "take_keyboard_focus",
            lambda widget: asked.append(widget) or True,
        )
        frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        overlay = OverlayWindow(frame, registry=BackendRegistry([backend]))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.delayed.set_delay(tokens.DELAYS[1])
        overlay.choosing.on_mode(tokens.CAPTURE_MODES[0][0])
        assert not overlay.isVisible() and asked == []

        for _ in range(int(tokens.DELAYS[1].rstrip("s"))):
            overlay.delayed.timer.timeout.emit()
        _wait_for_the_grab(overlay)

        assert overlay.isVisible()
        return overlay, asked

    def test_reopening_over_the_fresh_frame_asks_for_the_keyboard(self, monkeypatch):
        fresh = make_frame(image_size=(600, 600), logical_size=(600, 600))

        overlay, asked = self._reopened_after_a_delay(monkeypatch, _FakeCaptureBackend(fresh))

        assert asked == [overlay]

    def test_reopening_after_a_failed_grab_asks_for_it_too(self, monkeypatch):
        overlay, asked = self._reopened_after_a_delay(monkeypatch, _FailingCaptureBackend())

        assert asked == [overlay]


class TestOneWindowPerScreenKeepsToItsOwnScreen:
    """Where each monitor gets its own window -- several outputs on
    Wayland, or screens of different scale -- every window is told about
    every monitor but can only draw on its own."""

    FIRST = QRectF(0, 0, 1600, 1000)
    SECOND = QRectF(1600, 0, 1600, 1000)

    @pytest.fixture(autouse=True)
    def _clean_slate(self, monkeypatch):
        _close_stray_toplevel_windows()
        monkeypatch.setattr(
            platform.current, "reserved_margins", lambda screen: QMargins()
        )

    def _open(self):
        frame = make_frame(image_size=(3200, 1000), logical_size=(3200, 1000))
        active = open_overlay(
            frame,
            [self.FIRST, self.SECOND],
            wayland=True,
            geometry_provider=_FakeWindowProvider(QRectF(100, 400, 300, 200)),
        )
        members = {
            widget.desk.frame.logical_origin.x(): widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, OverlayWindow)
            and widget.session.on_dismissed == active.session.on_dismissed
        }
        assert active is members[0.0]
        return members[0.0], members[1600.0]

    def test_a_bar_remembered_on_the_other_monitor_stays_in_this_window(self):
        # Dragged to the next monitor on a desk where one window spanned
        # both. This window covers one, so the next monitor is nowhere it
        # can put a bar.
        setup_desktop.save_bar_position(
            setup_desktop.BarPosition(setup_desktop.BAR_ON_OTHER_MONITOR, (0.5, 0.5))
        )
        first, _second = self._open()

        first.set_selection(QRect(0, 0, 1600, 1000))  # no room beside it

        assert first.bar.isVisible()
        assert QRectF(first.rect()).contains(QRectF(first.bar.geometry()))

    def test_a_recalled_region_on_the_other_screen_survives_the_pointer_arriving(self):
        setup_desktop.save_last_region((1800, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)
        _first, second = self._open()
        assert second.selection.rect == QRect(200, 300, 640, 480)

        _send_move(second, QPoint(900, 900))

        assert second.selection.rect == QRect(200, 300, 640, 480)
        assert second.selection.recalled is True
        assert second.bar.isVisible()

    def test_a_tool_key_reaches_the_screen_being_worked_on(self):
        # The keyboard stays with the window that opened while the pointer
        # works on another; the key used to throw that one's selection away.
        setup_desktop.save_last_region((1800, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)
        first, second = self._open()
        _send_move(second, QPoint(900, 900))

        QTest.keyClick(first, Qt.Key.Key_A)

        assert second.selection.rect == QRect(200, 300, 640, 480)
        assert second.bar.active_tool == "arrow"
        assert first.selection.rect is None

    def test_a_mode_armed_on_the_first_screen_still_replaces_it(self):
        # Window mode chosen before crossing over: the pick is what the
        # user is doing now, and the offered rectangle gives way to it.
        setup_desktop.save_last_region((1800, 300, 640, 480))
        setup_desktop.save_reuse_last_region(True)
        first, second = self._open()
        first.choosing.on_mode("Window")
        assert first.picking.window_armed

        _send_move(second, QPoint(900, 900))

        assert second.selection.rect is None


class TestADroppedOverlayIsFreed:
    """Nothing the window owns may hold a Python reference back to it: a
    cycle leaves a closed overlay, frozen frame and all, waiting for a
    garbage collection pass that may be a long time coming.
    """

    @pytest.mark.parametrize("used", [False, True], ids=["unused", "used"])
    def test_closing_the_last_reference_frees_it(self, used):
        overlay = OverlayWindow(make_frame())
        if used:
            overlay.show()
            overlay.set_selection(QRect(20, 20, 120, 120))
            overlay.grab()
            QApplication.processEvents()
        overlay.close()
        gone = weakref.ref(overlay)

        gc.collect()
        gc.disable()
        try:
            del overlay
            assert gone() is None
        finally:
            gc.enable()
