"""Choosing a window, a monitor, a page or the active window."""

import ctypes
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import snipux.output as output_module
from snipux.capture import win32_structs
from snipux.capture.geometry import win32_window
from snipux import platform, setup_desktop
from snipux.capture import (
    BackendRegistry,
    WindowsWindowGeometryProvider,
    X11WindowGeometryProvider,
)
from snipux.design import tokens
from snipux.capture import GeometryProvider, UnsupportedGeometryProvider
from snipux.overlay import OverlayWindow
from snipux.overlay.selectionframe import Handle

from overlay_support import (
    ABOVE_MAIN,
    ABOVE_SECOND,
    ABOVE_TOP,
    BASE_COLOR,
    MOUNTED_ABOVE,
    MOUNTED_ABOVE_ORIGIN,
    MOUNTED_ABOVE_SIZE,
    _FakeBrowserProvider,
    _FakeCaptureBackend,
    _FakeFocusedWindowProvider,
    _FakeWindowProvider,
    _close_stray_toplevel_windows,
    _mark,
    _point_the_os_at,
    _send_move,
    _snipux_on_screen,
    _wait_for_the_grab,
    make_frame,
    qapp,
)


class _FakeWindowsUser32:
    """Just enough of `ctypes.windll.user32` for one `EnumWindows` pass
    reporting a single, visible, non-minimised window -- see
    `TestWindowsWindowGeometryProviderIntegration` below. An ordinary
    (non-shell) class name and a monitor large enough to contain any test
    rect, so SNX-94's class-name/monitor-size checks never trip it.
    """

    def __init__(self, hwnd=1, title="Some Window"):
        self._hwnd = hwnd
        self._title = title

    def EnumWindows(self, callback, lparam):
        callback(self._hwnd, lparam)
        return 1

    def IsWindowVisible(self, hwnd):
        return 1

    def IsIconic(self, hwnd):
        return 0

    def GetWindowTextLengthW(self, hwnd):
        return len(self._title)

    def GetWindowTextW(self, hwnd, buffer, _size):
        buffer.value = self._title
        return len(self._title)

    def GetClassNameW(self, hwnd, buffer, _size):
        buffer.value = "SomeAppWindow"
        return len(buffer.value)

    def MonitorFromWindow(self, hwnd, _flags):
        return hwnd

    def GetMonitorInfoW(self, hmonitor, info_ref):
        target = ctypes.cast(info_ref, ctypes.POINTER(win32_structs.MonitorInfo)).contents
        target.rcMonitor.left, target.rcMonitor.top = -1_000_000, -1_000_000
        target.rcMonitor.right, target.rcMonitor.bottom = 1_000_000, 1_000_000
        return 1


class _FakeWindowsDwmapi:
    """Reports one fixed extended-frame-bounds rect for every window, and
    "not cloaked" -- everything `TestWindowsWindowGeometryProviderIntegration`
    needs `DwmGetWindowAttribute` to answer.
    """

    def __init__(self, bounds):
        self._bounds = bounds  # (left, top, right, bottom)

    def DwmGetWindowAttribute(self, hwnd, attribute, out_ref, _size):
        if attribute == win32_window.DWMWA_CLOAKED:
            ctypes.cast(out_ref, ctypes.POINTER(ctypes.c_int)).contents.value = 0
            return 0
        target = ctypes.cast(out_ref, ctypes.POINTER(win32_structs.RECT)).contents
        target.left, target.top, target.right, target.bottom = self._bounds
        return 0

    def DwmSetWindowAttribute(self, hwnd, attribute, value_ref, _size):
        # The overlay turns its own open animation off as it is built.
        return 0


class TestCaptureModeWindowIntegration:
    """SNX-48 AC: picking Window in the popover arms hover-preview/click-
    to-snap picking on `OverlayWindow` itself -- sourced from a
    `GeometryProvider` -- producing a `selection.rect` that stays open for
    re-framing and in-place annotation instead of being confirmed into a
    separate editor.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    # y=90, not 30: while `picking.window_armed` is armed the chooser row stays
    # up (`choosing.sync`), and it and its hint pill take the top
    # BarMetric.ROW_H + HINT_GAP + the pill's 22px (71px) of the monitor's
    # centre. A rect/point inside that band never reaches
    # `OverlayWindow.mouseMoveEvent` at all (Qt delivers a bare hover to
    # whichever child sits under the cursor instead), silently turning a
    # hit into a no-op. 90 clears it with margin.
    WINDOW_RECT = QRectF(30, 90, 50, 50)
    HIT_POINT = QPoint(50, 110)
    # Outside WINDOW_RECT, and -- as important -- outside every child widget
    # `OverlayWindow` shows while a window is being picked: the chooser row
    # and its hint pill across the top centre, the floating bar and tool hint
    # under the previewed window, and the close button in the corner. A point
    # inside any of them never reaches `OverlayWindow.mouseMoveEvent` at all
    # (Qt delivers it to that child instead), silently turning a miss into a
    # no-op. The hint pill's width follows the UI font: (200, 70) was clear of
    # it in Ubuntu's font and inside it in DejaVu Sans, which is what CI has,
    # so the test checks the point is clear before relying on it. It also has
    # to be on the screen: the offscreen platform's is 533px wide at 1.5x,
    # and a move past its edge is never delivered.
    MISS_POINT = QPoint(500, 300)
    WINDOW_LABEL = tokens.CAPTURE_MODES[1][0]
    REGION_LABEL = tokens.CAPTURE_MODES[0][0]

    def _overlay(self, provider=None, size=(600, 600)):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame, geometry_provider=provider)
        # The popover is only reachable through the bar's own chip, and
        # the bar is only shown once a selection already exists -- so
        # every scenario below starts from an ordinary prior selection,
        # the same way a real capture would already have one (a default
        # Region selection, or an earlier drag) before the user ever
        # opens the mode chip.
        overlay.set_selection(QRect(400, 200, 100, 100))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        # A window's very first bare hover-only QTest.mouseMove (no button
        # held) can be dropped by the offscreen QPA platform even with a
        # clean slate (`_clean_slate` above); a throwaway move here, before
        # any test's own real one, reliably establishes hover delivery to
        # *this* window for the rest of the test.
        QTest.mouseMove(overlay, QPoint(0, 0))
        return overlay

    def _pick_window_mode(self, overlay):
        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        QTest.mouseClick(
            overlay.menus.capture._rows[self.WINDOW_LABEL], Qt.MouseButton.LeftButton
        )

    def test_picking_window_arms_picking_and_clears_the_prior_selection(self):
        overlay = self._overlay(_FakeWindowProvider(self.WINDOW_RECT))

        self._pick_window_mode(overlay)

        assert overlay.picking.window_armed
        assert overlay.selection.rect is None

    def test_hover_previews_the_window_under_the_cursor(self):
        overlay = self._overlay(_FakeWindowProvider(self.WINDOW_RECT))
        self._pick_window_mode(overlay)

        QTest.mouseMove(overlay, self.HIT_POINT)

        assert overlay.selection.rect == self.WINDOW_RECT.toRect()

    def test_hover_clears_on_a_miss(self):
        overlay = self._overlay(_FakeWindowProvider(self.WINDOW_RECT))
        self._pick_window_mode(overlay)
        QTest.mouseMove(overlay, self.HIT_POINT)
        assert overlay.selection.rect is not None
        assert overlay.childAt(self.MISS_POINT) is None, "the miss point is under chrome"

        QTest.mouseMove(overlay, self.MISS_POINT)

        assert overlay.selection.rect is None

    def test_click_snaps_the_selection_and_disarms_picking(self):
        overlay = self._overlay(_FakeWindowProvider(self.WINDOW_RECT))
        self._pick_window_mode(overlay)

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=self.HIT_POINT)

        assert overlay.selection.rect == self.WINDOW_RECT.toRect()
        assert not overlay.picking.window_armed

    def test_click_on_a_miss_leaves_picking_armed(self):
        overlay = self._overlay(_FakeWindowProvider(self.WINDOW_RECT))
        self._pick_window_mode(overlay)

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=self.MISS_POINT)

        assert overlay.picking.window_armed
        assert overlay.selection.rect is None

    def test_selection_from_window_mode_is_reframable_like_a_dragged_one(self):
        # Mirrors TestDimensionChipLiveUpdate's own pattern above: `press`
        # only needs to land inside the handle to grab it -- the resize
        # itself is driven entirely by the absolute `target` passed to the
        # move/release that follow, not by any delta from `press`.
        overlay = self._overlay(_FakeWindowProvider(self.WINDOW_RECT))
        self._pick_window_mode(overlay)
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=self.HIT_POINT)
        press = overlay.selection.edge_handle_rect(Handle.RIGHT).center().toPoint()
        target = QPoint(120, 115)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=press)
        QTest.mouseMove(overlay, target)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=target)

        # left/top/bottom stay anchored at the window-mode rect's own
        # edges (30, 90, 80); only the dragged right edge moves, to 120.
        assert overlay.selection.rect == QRect(30, 90, 90, 50)

    def test_selection_from_window_mode_can_be_annotated(self):
        overlay = self._overlay(_FakeWindowProvider(self.WINDOW_RECT))
        self._pick_window_mode(overlay)
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=self.HIT_POINT)

        overlay.ink.add(_mark())

        assert len(overlay.ink.marks) == 1

    def test_no_provider_toasts_and_falls_back_to_region(self):
        # `geometry_provider=None` -> `UnsupportedGeometryProvider`, per
        # `OverlayWindow`'s own default -- degrade rather than raise, and
        # tell the user rather than a silent no-op.
        overlay = self._overlay(provider=None)

        self._pick_window_mode(overlay)

        assert not overlay.picking.window_armed
        assert overlay.picking.mode == self.REGION_LABEL
        assert overlay.bar._chip._text_label.text() == self.REGION_LABEL
        assert overlay.menus.capture.mode == self.REGION_LABEL
        # The chooser is the third surface showing this value: leaving it
        # on "Window" would have its tab naming a mode that was just
        # refused while the chip below it read "Region".
        assert overlay.chooser.mode == self.REGION_LABEL
        assert overlay.notices.toast.isVisible()
        assert "window" in overlay.notices.toast._text_label.text().lower()

    def test_unavailable_provider_toasts_and_never_queries_window_at(self):
        provider = Mock(spec=GeometryProvider)
        provider.is_available.return_value = False
        overlay = self._overlay(provider=provider)

        self._pick_window_mode(overlay)

        assert not overlay.picking.window_armed
        assert overlay.picking.mode == self.REGION_LABEL
        assert overlay.notices.toast.isVisible()
        provider.window_at.assert_not_called()


    def test_the_real_x11_provider_snaps_a_listed_window(self, monkeypatch):
        # The real provider, not `_FakeWindowProvider`: a `wmctrl -lG` call,
        # mocked at the subprocess boundary, feeding straight into a click.
        # An X11 session too, faked: the provider offers nothing outside
        # one, and a CI runner has no session at all.
        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        monkeypatch.setattr("shutil.which", lambda binary: "/usr/bin/wmctrl")
        monkeypatch.setattr(
            "subprocess.run",
            lambda *a, **k: Mock(stdout="0x1  0 30 90 50 50 host1 Some Window\n", returncode=0),
        )
        overlay = self._overlay(X11WindowGeometryProvider())
        self._pick_window_mode(overlay)

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=self.HIT_POINT)

        assert overlay.selection.rect == self.WINDOW_RECT.toRect()

    def test_the_real_windows_provider_snaps_an_enumerated_window(self, monkeypatch):
        # The Windows counterpart: `EnumWindows`/`DwmGetWindowAttribute`,
        # mocked at the ctypes boundary.
        monkeypatch.setattr("sys.platform", "win32")
        monkeypatch.setattr(
            "ctypes.windll",
            SimpleNamespace(
                user32=_FakeWindowsUser32(),
                dwmapi=_FakeWindowsDwmapi(bounds=(30, 90, 80, 140)),
            ),
            raising=False,
        )
        # ctypes.WINFUNCTYPE is Windows-only in the stdlib; CFUNCTYPE builds
        # an equally callable function pointer everywhere, which is all the
        # enum callback needs in a test that never reaches real Win32.
        monkeypatch.setattr("ctypes.WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
        # Asked as the overlay opens, and the Linux answer searches `PATH`,
        # which `sys.platform` saying Windows breaks on Linux.
        monkeypatch.setattr(platform.current, "follows_scrolling", lambda: False)
        overlay = self._overlay(WindowsWindowGeometryProvider())
        self._pick_window_mode(overlay)

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=self.HIT_POINT)

        assert overlay.selection.rect == self.WINDOW_RECT.toRect()


class TestCaptureModeFullScreenIntegration:
    """SNX-48 AC: picking Full screen in the popover sets `selection.rect` to
    the whole display the cursor is on, immediately -- no drag or click
    needed past picking the row -- on a desk with one monitor. With more it
    arms, previews the monitor under the pointer and takes the one clicked
    (#53).
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    FULL_SCREEN_LABEL = tokens.CAPTURE_MODES[2][0]

    def _overlay(self, size=(600, 600), monitor_geometries=None):
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame, monitor_geometries=monitor_geometries)
        overlay.set_selection(QRect(400, 200, 100, 100))
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def _pick_full_screen(self, overlay):
        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        QTest.mouseClick(
            overlay.menus.capture._rows[self.FULL_SCREEN_LABEL], Qt.MouseButton.LeftButton
        )

    def test_selects_the_whole_window_on_a_single_monitor(self):
        overlay = self._overlay()

        self._pick_full_screen(overlay)

        assert overlay.selection.rect == QRect(0, 0, 600, 600)

    def test_with_two_monitors_it_previews_the_one_the_cursor_last_moved_over(self):
        left = QRectF(0, 0, 250, 600)
        right = QRectF(250, 0, 350, 600)
        overlay = self._overlay(monitor_geometries=[left, right])
        # Throwaway move before the real one -- see the identical comment
        # on TestCaptureModeWindowIntegration._overlay; not folded into
        # this class's own _overlay() because the fallback test right
        # below needs `placement.cursor_pos` to still be None when it starts.
        QTest.mouseMove(overlay, QPoint(590, 590))
        QTest.mouseMove(overlay, QPoint(100, 100))  # inside `left`

        self._pick_full_screen(overlay)

        assert overlay.selection.rect is None
        assert overlay.picking.monitor_armed
        assert overlay.picking.hovered_monitor == left

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(100, 300))

        assert overlay.selection.rect == left.toRect()

    def test_with_no_prior_cursor_move_the_preview_opens_where_the_os_has_the_pointer(
        self, monkeypatch
    ):
        # No move has reached the overlay, so the OS's own pointer decides:
        # the monitor the chooser row opened on. Deliberately the *left*
        # one -- the window's centre (300, 300) is inside `right`, which is
        # what this took before #49, wherever the pointer was.
        left = QRectF(0, 0, 250, 600)
        right = QRectF(250, 0, 350, 600)
        _point_the_os_at(monkeypatch, left)
        overlay = self._overlay(monitor_geometries=[left, right])

        self._pick_full_screen(overlay)

        assert overlay.picking.hovered_monitor == left

    def test_selection_from_full_screen_is_reframable_like_a_dragged_one(self):
        overlay = self._overlay()
        self._pick_full_screen(overlay)
        press = overlay.selection.edge_handle_rect(Handle.BOTTOM).center().toPoint()
        target = QPoint(300, 300)

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=press)
        QTest.mouseMove(overlay, target)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=target)

        assert overlay.selection.rect == QRect(0, 0, 600, 300)

    def test_selection_from_full_screen_can_be_annotated(self):
        overlay = self._overlay()
        self._pick_full_screen(overlay)

        overlay.ink.add(_mark())

        assert len(overlay.ink.marks) == 1


class TestTheTabModeCapturesTheBrowsersPage:
    """`Tab` selects the page area of the frontmost browser -- everything
    below the tab strip and toolbars -- with no rectangle to frame by hand.

    Driven entirely through a fake provider. Nothing here may pass or fail
    by whether a browser happens to be running on the machine.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    # A desktop whose origin is not (0, 0), so a local-for-absolute mix-up
    # is a whole monitor's error rather than an invisible one.
    LEFT = QRectF(-1920, 0, 1920, 1080)
    PRIMARY = QRectF(0, 0, 1920, 1080)
    ORIGIN = (-1920, 0)

    def _overlay(self, viewport=None, size=(3840, 1080), origin=None):
        origin = self.ORIGIN if origin is None else origin
        frame = make_frame(image_size=size, logical_size=size, logical_origin=origin)
        overlay = OverlayWindow(
            frame,
            monitor_geometries=[self.PRIMARY, self.LEFT],
            geometry_provider=_FakeBrowserProvider(viewport),
        )
        overlay.setGeometry(round(origin[0]), round(origin[1]), *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_it_selects_the_viewport(self):
        # Absolute (-1720, 300) is window-local (200, 300) against this
        # frame's origin.
        overlay = self._overlay(QRectF(-1720, 300, 1280, 700))

        overlay.picking.dispatch(tokens.BROWSER_MODE)

        assert overlay.selection.rect == QRect(200, 300, 1280, 700)

    def test_instant_finishes_the_moment_the_page_is_selected(self, monkeypatch):
        # `instant` means "no window, just do it", and for this mode the
        # selection *is* the whole decision -- there is nothing left to
        # choose once the page has been found. It was briefly otherwise:
        # while full-page capture was on the chooser, a browser selection
        # had a second question after it (visible or whole), so `instant`
        # had to be held back until that was answered. With that question
        # gone, holding back would just mean a mode that never finishes.
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda: False)
        overlay = self._overlay(QRectF(-1720, 300, 1280, 700))
        overlay.delivery.on_captured = lambda image, path: None
        overlay.chooser.set_after("instant")

        overlay.picking.dispatch(tokens.BROWSER_MODE)

        assert overlay.outcome == "instant"
        assert len(copied) == 1

    def test_the_row_is_offered_when_a_browser_is_found(self):
        assert self._overlay(QRectF(-1720, 300, 1280, 700)).chooser._choices.browser_available

    def test_the_row_is_greyed_when_there_is_none(self):
        assert not self._overlay(None).chooser._choices.browser_available

    def test_no_browser_selects_nothing(self):
        overlay = self._overlay(None)

        overlay.picking.dispatch(tokens.BROWSER_MODE)

        assert overlay.selection.rect is None

    def test_the_toolbar_lands_on_the_pages_own_monitor(self):
        # No drag means no anchor, so `placement.bounds` falls back to
        # largest overlap -- which must still be the left monitor.
        overlay = self._overlay(QRectF(-1720, 300, 1280, 600))

        overlay.picking.dispatch(tokens.BROWSER_MODE)

        assert overlay.selection.anchor is None
        bar = QRectF(overlay.bar.geometry()).translated(QPointF(*self.ORIGIN))
        assert self.LEFT.contains(bar), f"bar at {bar}"

    def test_a_viewport_reaching_past_the_desktop_is_clipped(self):
        # A maximised browser's frame extends past the monitor by the width
        # of its invisible resize border, and the frame is the only source
        # of pixels there is.
        overlay = self._overlay(QRectF(-2000, 300, 1280, 700))

        overlay.picking.dispatch(tokens.BROWSER_MODE)

        assert overlay.selection.rect == QRect(0, 300, 1200, 700)

    def test_a_viewport_entirely_off_the_desktop_selects_nothing(self):
        overlay = self._overlay(QRectF(9000, 9000, 800, 600))

        overlay.picking.dispatch(tokens.BROWSER_MODE)

        assert overlay.selection.rect is None

    def test_the_provider_is_asked_once_when_the_overlay_opens(self):
        # Enumerating windows walks the whole desktop, and the answer
        # cannot change while a frozen frame is on screen -- so asking
        # again at dispatch time would cost a desktop walk to re-learn what
        # is already known, against a desktop that no longer matches the
        # pixels being captured.
        calls = []

        class Counting(_FakeBrowserProvider):
            def browser_viewport(self):
                calls.append(1)
                return super().browser_viewport()

        frame = make_frame(image_size=(3840, 1080), logical_size=(3840, 1080),
                           logical_origin=self.ORIGIN)
        overlay = OverlayWindow(
            frame,
            monitor_geometries=[self.PRIMARY, self.LEFT],
            geometry_provider=Counting(QRectF(-1720, 300, 1280, 700)),
        )
        overlay.setGeometry(-1920, 0, 3840, 1080)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        overlay.picking.dispatch(tokens.BROWSER_MODE)
        overlay.picking.dispatch(tokens.BROWSER_MODE)

        assert calls == [1]

    def test_a_provider_that_knows_nothing_about_browsers_still_works(self):
        # The ABC defaults `browser_viewport` to None so an older provider
        # -- and every platform that cannot enumerate windows -- keeps
        # working rather than raising.
        assert UnsupportedGeometryProvider().browser_viewport() is None


class _WhateverHasFocusProvider(UnsupportedGeometryProvider):
    """Answers the way a platform's focus query does: with whatever has
    focus when it is asked. Once any snipux window is on screen, that is
    snipux itself -- `SNIPUX`, the whole overlay -- which is exactly the
    answer the overlay must never end up taking."""

    USERS_WINDOW = QRectF(-1720, 300, 1280, 700)
    SNIPUX = QRectF(-1920, 0, 3840, 1080)

    def is_available(self):
        return True

    def active_window(self):
        if _snipux_on_screen():
            return ("snipux", self.SNIPUX)
        return ("notes", self.USERS_WINDOW)


class TestActiveWindowTakesTheWindowTheUserWasIn:
    """Active window takes the focused application's window the moment it
    is chosen, with nothing to aim at.

    Driven entirely through fake providers, like the Browser tests above:
    nothing here may pass or fail by what is focused on the machine
    running it.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self, monkeypatch):
        _close_stray_toplevel_windows()
        # Nothing to pin: the side `set_kind("record")` picks below lasts
        # for this overlay alone and is never written anywhere.

    # A desktop whose origin is not (0, 0), so a local-for-absolute mix-up
    # is a whole monitor's error rather than an invisible one.
    LEFT = QRectF(-1920, 0, 1920, 1080)
    PRIMARY = QRectF(0, 0, 1920, 1080)
    ORIGIN = (-1920, 0)
    SIZE = (3840, 1080)
    # Absolute (-1720, 300) is window-local (200, 300) against ORIGIN.
    NOTES = ("notes", QRectF(-1720, 300, 1280, 700))
    NOTES_LOCAL = QRect(200, 300, 1280, 700)

    def _frame(self):
        return make_frame(image_size=self.SIZE, logical_size=self.SIZE, logical_origin=self.ORIGIN)

    def _overlay(self, provider, **kwargs):
        overlay = OverlayWindow(
            self._frame(),
            monitor_geometries=[self.PRIMARY, self.LEFT],
            geometry_provider=provider,
            **kwargs,
        )
        overlay.setGeometry(round(self.ORIGIN[0]), round(self.ORIGIN[1]), *self.SIZE)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_choosing_it_takes_the_window_without_arming(self):
        overlay = self._overlay(_FakeFocusedWindowProvider(self.NOTES))

        overlay.chooser.set_mode(tokens.ACTIVE_WINDOW_MODE)

        assert overlay.selection.rect == self.NOTES_LOCAL
        # Nothing to aim at, so it takes the window on the pick -- and a
        # selection is what folds the row down to its tab (#66).
        assert overlay.chooser.phase == "collapsed"

    def test_its_shortcut_takes_it_too(self):
        overlay = self._overlay(_FakeFocusedWindowProvider(self.NOTES))

        overlay.chooser.handle_key(ord("A"), "A")

        assert overlay.selection.rect == self.NOTES_LOCAL

    def test_its_key_is_not_taken_once_something_is_selected(self):
        # A is also Arrow on the stills bar. The chooser takes keys only
        # while nothing is selected, so the two never compete for it.
        overlay = self._overlay(_FakeFocusedWindowProvider(self.NOTES))
        overlay.set_selection(QRect(10, 10, 100, 100))

        QTest.keyClick(overlay, Qt.Key.Key_A)

        assert overlay.chooser.mode != tokens.ACTIVE_WINDOW_MODE
        assert overlay.selection.rect == QRect(10, 10, 100, 100)

    def test_snipux_is_never_the_window_it_takes(self):
        # The trap: by the time the row is picked the chooser is on screen
        # and is the focused window, so a provider asked then names snipux.
        # This one answers the way a real focus query does, and the snip
        # must still land on the window the user was in.
        overlay = self._overlay(_WhateverHasFocusProvider())
        assert _snipux_on_screen()

        overlay.chooser.set_mode(tokens.ACTIVE_WINDOW_MODE)

        assert overlay.selection.rect == self.NOTES_LOCAL

    def test_it_is_asked_once_before_snipux_is_on_screen(self):
        provider = _FakeFocusedWindowProvider(self.NOTES)
        overlay = self._overlay(provider)

        overlay.picking.dispatch(tokens.ACTIVE_WINDOW_MODE)
        overlay.picking.dispatch(tokens.ACTIVE_WINDOW_MODE)

        assert provider.asked_while_on_screen == [False]

    def test_the_row_is_offered_when_a_window_is_found(self):
        overlay = self._overlay(_FakeFocusedWindowProvider(self.NOTES))

        assert overlay.chooser._choices.unavailable_reason(tokens.ACTIVE_WINDOW_MODE) is None

    def test_the_row_is_greyed_when_there_is_nothing_to_take(self):
        overlay = self._overlay(_FakeFocusedWindowProvider(None))

        assert (
            overlay.chooser._choices.unavailable_reason(tokens.ACTIVE_WINDOW_MODE)
            == tokens.ACTIVE_WINDOW_UNAVAILABLE
        )

    def test_the_row_says_so_where_the_platform_cannot_name_one(self):
        # UnsupportedGeometryProvider is what Wayland gets.
        overlay = self._overlay(UnsupportedGeometryProvider())

        assert (
            overlay.chooser._choices.unavailable_reason(tokens.ACTIVE_WINDOW_MODE)
            == tokens.ACTIVE_WINDOW_UNSUPPORTED
        )

    def test_nothing_found_selects_nothing(self):
        overlay = self._overlay(_FakeFocusedWindowProvider(None))

        overlay.picking.dispatch(tokens.ACTIVE_WINDOW_MODE)

        assert overlay.selection.rect is None

    def test_a_window_across_two_monitors_comes_out_whole(self):
        overlay = self._overlay(_FakeFocusedWindowProvider(("notes", QRectF(-400, 100, 800, 600))))

        overlay.picking.dispatch(tokens.ACTIVE_WINDOW_MODE)

        assert overlay.selection.rect == QRect(1520, 100, 800, 600)

    def test_a_window_reaching_past_the_desktop_is_clipped_to_it(self):
        overlay = self._overlay(_FakeFocusedWindowProvider(("notes", QRectF(-2000, 300, 1280, 700))))

        overlay.picking.dispatch(tokens.ACTIVE_WINDOW_MODE)

        assert overlay.selection.rect == QRect(0, 300, 1200, 700)

    def test_a_window_entirely_off_the_desktop_selects_nothing(self):
        overlay = self._overlay(_FakeFocusedWindowProvider(("notes", QRectF(9000, 9000, 800, 600))))

        overlay.picking.dispatch(tokens.ACTIVE_WINDOW_MODE)

        assert overlay.selection.rect is None

    def test_instant_finishes_the_moment_it_is_chosen(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda: False)
        overlay = self._overlay(_FakeFocusedWindowProvider(self.NOTES))
        overlay.delivery.on_captured = lambda image, path: None
        overlay.chooser.set_after("instant")

        overlay.chooser.set_mode(tokens.ACTIVE_WINDOW_MODE)

        assert overlay.outcome == "instant"
        assert len(copied) == 1

    def test_on_the_record_side_it_frames_the_window_for_recording(self):
        requests = []
        overlay = self._overlay(
            _FakeFocusedWindowProvider(self.NOTES),
            on_recording_requested=lambda rect, delay, after: requests.append(rect),
        )
        overlay.chooser.set_kind("record")

        overlay.chooser.set_mode(tokens.ACTIVE_WINDOW_MODE)

        assert requests == [self.NOTES[1]]
        assert overlay.recording.armed is True

    def _choose_after_a_delay(self, provider):
        registry = BackendRegistry([_FakeCaptureBackend(self._frame())])
        overlay = self._overlay(provider, registry=registry)
        overlay.delayed.set_delay(tokens.DELAYS[1])
        overlay.chooser.set_mode(tokens.ACTIVE_WINDOW_MODE)
        assert not overlay.isVisible()
        for _ in range(3):
            overlay.delayed.timer.timeout.emit()
        _wait_for_the_grab(overlay)
        return overlay

    def test_after_a_delay_it_takes_the_window_focused_by_then(self):
        # A delay exists so the screen can change first, and which window
        # has focus is part of that.
        terminal = ("terminal", QRectF(100, 50, 900, 500))
        provider = _FakeFocusedWindowProvider(self.NOTES, terminal)

        overlay = self._choose_after_a_delay(provider)

        assert overlay.selection.rect == QRect(2020, 50, 900, 500)
        assert provider.asked_while_on_screen == [False, False]

    def test_after_a_delay_it_keeps_the_first_window_if_focus_has_not_settled(self):
        provider = _FakeFocusedWindowProvider(self.NOTES, None)

        overlay = self._choose_after_a_delay(provider)

        assert overlay.selection.rect == self.NOTES_LOCAL

    def test_a_provider_that_knows_nothing_about_focus_still_works(self):
        assert UnsupportedGeometryProvider().active_window() is None


class TestFullScreenFollowsThePointerBeforeItCommits:
    """#53: on a desk with more than one monitor Full screen arms, previews
    the monitor under the pointer and takes the one clicked -- the loop
    Window mode already has. On a desk with one it still captures the moment
    it is picked.

    On #49's desk, so the monitor mounted above -- and its negative origin --
    is one of the monitors being crossed into.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    ORIGIN = QPointF(*MOUNTED_ABOVE_ORIGIN)

    def _overlay(self, monkeypatch, pointer_on=ABOVE_SECOND, *, after="edit", **kwargs):
        _point_the_os_at(monkeypatch, pointer_on)
        frame = make_frame(
            image_size=MOUNTED_ABOVE_SIZE,
            logical_size=MOUNTED_ABOVE_SIZE,
            logical_origin=MOUNTED_ABOVE_ORIGIN,
        )
        overlay = OverlayWindow(frame, monitor_geometries=list(MOUNTED_ABOVE), **kwargs)
        overlay.chooser.set_after(after)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def _hover(self, overlay, absolute: QPointF) -> None:
        # Sent to the overlay itself rather than synthesised with QTest: a
        # bare hover goes to whichever window the platform thinks is under
        # the pointer, which offscreen is not reliably this one.
        local = absolute - self.ORIGIN
        QApplication.sendEvent(
            overlay,
            QMouseEvent(
                QEvent.Type.MouseMove, local, local,
                Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            ),
        )

    def _click(self, overlay, absolute: QPointF) -> None:
        QTest.mouseClick(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            (absolute - self.ORIGIN).toPoint(),
        )

    def test_picking_it_arms_rather_than_captures(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda: False)
        overlay = self._overlay(monkeypatch, after="instant")

        overlay.chooser.set_mode("Full screen")

        assert overlay.picking.monitor_armed
        assert overlay.selection.rect is None
        # The row stays up while the monitor under the pointer is previewed:
        # picking a mode never arms it (#66).
        assert overlay.chooser.phase == "choosing"
        assert copied == []
        assert overlay.isVisible()

    def test_the_preview_opens_on_the_monitor_the_pointer_is_on(self, monkeypatch):
        overlay = self._overlay(monkeypatch, ABOVE_TOP)

        overlay.chooser.set_mode("Full screen")

        assert overlay.picking.hovered_monitor == ABOVE_TOP

    def test_moving_across_a_bezel_previews_the_new_monitor(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        overlay.chooser.set_mode("Full screen")

        for monitor in (ABOVE_TOP, ABOVE_MAIN, ABOVE_SECOND):
            self._hover(overlay, monitor.center())
            assert overlay.picking.hovered_monitor == monitor

    def test_a_gap_between_monitors_previews_nothing(self, monkeypatch):
        # Above the main monitor and left of the one mounted above.
        overlay = self._overlay(monkeypatch)
        overlay.chooser.set_mode("Full screen")

        self._hover(overlay, QPointF(500, -700))

        assert overlay.picking.hovered_monitor is None
        assert overlay.picking.monitor_armed

    def test_clicking_takes_the_previewed_monitor(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        overlay.chooser.set_mode("Full screen")
        self._hover(overlay, ABOVE_TOP.center())

        self._click(overlay, ABOVE_TOP.center())

        assert overlay.absolute_selection() == ABOVE_TOP
        assert not overlay.picking.monitor_armed
        assert overlay.picking.hovered_monitor is None

    def test_a_click_in_a_gap_takes_nothing_and_stays_armed(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        overlay.chooser.set_mode("Full screen")

        self._click(overlay, QPointF(500, -700))

        assert overlay.selection.rect is None
        assert overlay.picking.monitor_armed

    def test_instant_finishes_on_the_click_not_on_the_pick(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_image_to_clipboard", copied.append)
        monkeypatch.setattr(setup_desktop, "load_instant_saves", lambda: False)
        overlay = self._overlay(monkeypatch, after="instant")
        overlay.delivery.on_captured = lambda image, path: None
        overlay.chooser.set_mode("Full screen")
        assert copied == []

        self._click(overlay, ABOVE_MAIN.center())

        assert len(copied) == 1
        assert not overlay.isVisible()
        # What was taken is remembered absolute: the monitor clicked, not
        # the one the pointer was on when Full screen was chosen.
        assert setup_desktop.load_last_region() == (0, 0, 2560, 1440)

    def test_escape_leaves_the_mode_without_capturing(self, monkeypatch):
        reported = []
        overlay = self._overlay(
            monkeypatch, on_captured=lambda image, path: reported.append(path)
        )
        overlay.chooser.set_mode("Full screen")

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert not overlay.picking.monitor_armed
        assert overlay.picking.hovered_monitor is None
        assert overlay.selection.rect is None
        assert overlay.chooser.phase == "choosing"
        assert overlay.isVisible()
        assert reported == []

    def test_the_next_escape_leaves_the_snip(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        overlay.chooser.set_mode("Full screen")

        QTest.keyClick(overlay, Qt.Key.Key_Escape)
        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert not overlay.isVisible()

    def test_the_chooser_row_follows_the_pointer_while_it_is_armed(self, monkeypatch):
        # Gated on there being no selection yet, which a snap never left.
        overlay = self._overlay(monkeypatch)
        overlay.chooser.set_mode("Full screen")

        self._hover(overlay, ABOVE_TOP.center())

        row = QRectF(overlay.chooser.row.geometry()).translated(self.ORIGIN)
        assert overlay.chooser.row.isVisible()
        assert ABOVE_TOP.contains(row), f"row at {row}"

    def test_choosing_another_mode_disarms_it(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        overlay.chooser.set_mode("Full screen")

        overlay.chooser.set_mode("Region")

        assert not overlay.picking.monitor_armed
        assert overlay.picking.hovered_monitor is None

    def test_choosing_it_from_a_selection_already_made_arms_it_too(self, monkeypatch):
        # The mode menu reached from the bar rather than the chooser.
        overlay = self._overlay(monkeypatch)
        overlay.set_selection(QRect(3000, 1700, 400, 300))

        overlay.picking.select_mode("Full screen")

        assert overlay.picking.monitor_armed
        assert overlay.selection.rect is None

    def test_on_the_record_side_the_monitor_clicked_is_the_one_recorded(self, monkeypatch):
        requests = []
        overlay = self._overlay(
            monkeypatch,
            on_recording_requested=lambda rect, delay, after: requests.append(rect),
        )
        overlay.chooser.set_kind("record")
        overlay.chooser.set_mode("Full screen")
        assert requests == []
        assert overlay.picking.monitor_armed

        self._click(overlay, ABOVE_TOP.center())

        assert requests == [ABOVE_TOP]
        assert overlay.recording.armed

    def test_on_a_single_monitor_it_still_captures_the_moment_it_is_picked(
        self, monkeypatch
    ):
        _point_the_os_at(monkeypatch, ABOVE_TOP)
        frame = make_frame(
            image_size=(2560, 1440), logical_size=(2560, 1440), logical_origin=(1164, -1440)
        )
        overlay = OverlayWindow(frame, monitor_geometries=[ABOVE_TOP])
        overlay.chooser.set_after("edit")
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        overlay.chooser.set_mode("Full screen")

        assert not overlay.picking.monitor_armed
        assert overlay.absolute_selection() == ABOVE_TOP

    def test_the_preview_is_window_modes_highlight(self, monkeypatch):
        # A small desk, painted unshown, so the grab holds nothing but the
        # frame, the scrim and the highlight.
        left, right = QRectF(0, 0, 300, 200), QRectF(300, 0, 300, 200)
        _point_the_os_at(monkeypatch, right)
        overlay = OverlayWindow(
            make_frame(image_size=(600, 200), logical_size=(600, 200)),
            monitor_geometries=[left, right],
        )
        overlay.chooser.set_mode("Full screen")
        assert overlay.picking.hovered_monitor == right
        previewing_monitor = overlay.grab().toImage()

        overlay.picking.monitor_armed = False
        overlay.picking.window_armed = True
        overlay.picking.hovered_window = ("", right)
        previewing_window = overlay.grab().toImage()

        def at(image, x, y):
            ratio = image.devicePixelRatio()
            return image.pixelColor(round(x * ratio), round(y * ratio))

        assert at(previewing_monitor, 450, 120) == at(previewing_window, 450, 120)
        assert at(previewing_monitor, 450, 120) != at(previewing_monitor, 150, 120)


class TestWindowModeShowsNoToolbarWhilePicking:
    """A hovered window is a preview, not a selection: nothing is chosen
    until the click. The whole annotation toolbar used to come up under
    every window the pointer crossed, jump to the next one, and arm the pen
    while the mode was still asking which window."""

    WINDOW_RECT = QRectF(30, 200, 200, 150)
    HIT_POINT = QPoint(100, 260)

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _picking_overlay(self):
        frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        overlay = OverlayWindow(
            frame, geometry_provider=_FakeWindowProvider(self.WINDOW_RECT)
        )
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.choosing.on_mode("Window")
        assert overlay.picking.window_armed
        return overlay

    def test_hovering_a_window_shows_no_toolbar_and_arms_no_tool(self):
        overlay = self._picking_overlay()

        _send_move(overlay, self.HIT_POINT)

        assert overlay.selection.rect == self.WINDOW_RECT.toRect()
        assert not overlay.bar.isVisible()
        assert not overlay.tool_hint.strip.isVisible()
        assert overlay.bar.active_tool is None

    def test_clicking_the_window_brings_the_toolbar_up(self):
        overlay = self._picking_overlay()
        _send_move(overlay, self.HIT_POINT)

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=self.HIT_POINT)

        assert not overlay.picking.window_armed
        assert overlay.bar.isVisible()
        assert overlay.bar.active_tool is not None


class TestAWindowPickStaysOnThePicture:
    """A window can hang off the edge of the desk. Picked in Window mode it
    is cut back to what was photographed, as Active window and Browser
    are, rather than exported with black where the frame ends."""

    # Absolute logical, 80px of it off the left edge of a 600x600 desk.
    WINDOW_RECT = QRectF(-80, 300, 400, 200)
    HIT_POINT = QPoint(100, 400)

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _picking_overlay(self):
        frame = make_frame(image_size=(600, 600), logical_size=(600, 600))
        overlay = OverlayWindow(
            frame, geometry_provider=_FakeWindowProvider(self.WINDOW_RECT)
        )
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.choosing.on_mode("Window")
        return overlay

    def test_the_picked_window_is_cut_back_to_the_frame(self):
        overlay = self._picking_overlay()

        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=self.HIT_POINT)

        assert overlay.selection.rect == QRect(0, 300, 320, 200)

    def test_its_export_has_no_black_band(self):
        overlay = self._picking_overlay()
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=self.HIT_POINT)

        image = overlay.delivery.rendered_image()

        assert (image.width(), image.height()) == (320, 200)
        assert image.pixelColor(0, 100) == QColor(BASE_COLOR)

    def test_the_hover_preview_is_cut_back_too(self):
        overlay = self._picking_overlay()

        _send_move(overlay, self.HIT_POINT)

        assert overlay.selection.rect == QRect(0, 300, 320, 200)
