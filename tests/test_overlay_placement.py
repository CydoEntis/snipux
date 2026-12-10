"""Where the overlay's chrome goes on a desk of monitors."""

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QMargins, QMarginsF
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from snipux import platform
from snipux import setup_desktop
from snipux.design import tokens
from snipux.overlay import OverlayWindow

from overlay_support import (
    ABOVE_MAIN,
    ABOVE_SECOND,
    ABOVE_TOP,
    MOUNTED_ABOVE,
    MOUNTED_ABOVE_ORIGIN,
    MOUNTED_ABOVE_SIZE,
    STAGGERED,
    STAGGERED_CENTRE,
    STAGGERED_LEFT,
    STAGGERED_RIGHT,
    _FakeBrowserProvider,
    _FakeFocusedWindowProvider,
    _FakeWindowProvider,
    _close_stray_toplevel_windows,
    _point_the_os_at,
    make_frame,
    qapp,
)


STAGGERED_UNION = QRectF(0, 0, 6400, 1440)


class TestChromeStaysOnTheSelectionsMonitor:
    """Every piece of floating chrome is clamped to the monitor the
    selection is on, never to the union of every monitor.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay(self, selection: QRect) -> OverlayWindow:
        frame = make_frame(image_size=(6400, 1440), logical_size=(6400, 1440))
        overlay = OverlayWindow(frame, monitor_geometries=list(STAGGERED))
        overlay.setGeometry(0, 0, 6400, 1440)
        overlay.set_selection(selection)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    @staticmethod
    def _on_a_monitor(rect: QRect) -> bool:
        return any(QRectF(m).contains(QRectF(rect)) for m in STAGGERED)

    def test_bar_for_a_selection_low_on_a_short_monitor_stays_on_it(self):
        # The regression. The old clamp allowed a top of
        # union.height() - _TOP_MAX_FROM_BOTTOM == 1322, which is 41px
        # below this monitor's own bottom edge -- so the bar was drawn
        # into the gap beneath it and never appeared on any screen.
        overlay = self._overlay(QRect(300, 1000, 600, 250))

        bar = overlay.bar.geometry()

        assert self._on_a_monitor(bar), f"bar at {bar} is on no monitor"
        assert QRectF(STAGGERED_LEFT).contains(QRectF(bar))
        assert bar.bottom() <= STAGGERED_LEFT.bottom()

    def test_bar_low_on_the_other_short_monitor_stays_on_it_too(self):
        overlay = self._overlay(QRect(4700, 1000, 600, 250))

        bar = overlay.bar.geometry()

        assert self._on_a_monitor(bar), f"bar at {bar} is on no monitor"
        assert bar.bottom() <= STAGGERED_RIGHT.bottom()

    def test_bar_near_an_inner_edge_does_not_straddle_the_bezel(self):
        # Selection hard against the left monitor's inner edge. Clamped to
        # the union, the bar centred on it and spilled across x=1920 onto
        # the centre monitor -- split down the middle by the bezel.
        overlay = self._overlay(QRect(1500, 600, 380, 300))

        bar = overlay.bar.geometry()

        assert QRectF(STAGGERED_LEFT).contains(QRectF(bar))
        assert bar.right() <= STAGGERED_LEFT.right()

    def test_bar_on_the_full_height_centre_monitor_is_unaffected(self):
        # The single-monitor-shaped case that always worked, and must keep
        # working: nothing here should have moved.
        overlay = self._overlay(QRect(2600, 500, 700, 400))

        bar = overlay.bar.geometry()

        assert QRectF(STAGGERED_CENTRE).contains(QRectF(bar))
        expected_top = QRectF(QRect(2600, 500, 700, 400)).bottom() + tokens.BarMetric.BAR_OFFSET_Y
        assert bar.top() == expected_top

    def test_chrome_bounds_picks_the_monitor_holding_most_of_the_selection(self):
        # Straddles the bezel, but three quarters of it is on the centre
        # monitor, so that is where the chrome belongs.
        overlay = self._overlay(QRect(1820, 400, 400, 300))

        assert overlay.placement.bounds() == STAGGERED_CENTRE

    def test_chrome_bounds_is_the_union_only_when_nothing_overlaps(self):
        # Entirely inside the gap above the left monitor -- no monitor
        # overlaps it at all, and `desk.monitor_at`'s own last resort is the
        # frame's full span.
        overlay = self._overlay(QRect(300, 20, 200, 100))

        assert overlay.placement.bounds() == STAGGERED_UNION

    def test_the_style_popover_stays_on_the_selections_monitor(self):
        overlay = self._overlay(QRect(300, 950, 600, 250))
        overlay.bar.select_tool("arrow")
        overlay.tools.toggle_style()

        popover = overlay.tools.style_popover.geometry()

        assert overlay.tools.style_popover.isVisible()
        assert self._on_a_monitor(popover), f"popover at {popover} is on no monitor"

    def test_capture_popover_stays_on_the_selections_monitor(self):
        overlay = self._overlay(QRect(300, 1000, 600, 250))

        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        popover = overlay.menus.capture.geometry()

        assert self._on_a_monitor(popover), f"popover at {popover} is on no monitor"

    def _drag(self, overlay, start: QPoint, end: QPoint) -> None:
        QTest.mousePress(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start
        )
        for step in (0.3, 0.6, 1.0):
            QTest.mouseMove(
                overlay,
                QPoint(
                    round(start.x() + (end.x() - start.x()) * step),
                    round(start.y() + (end.y() - start.y()) * step),
                ),
            )
        QTest.mouseRelease(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end
        )

    def _empty_overlay(self) -> OverlayWindow:
        frame = make_frame(image_size=(6400, 1440), logical_size=(6400, 1440))
        overlay = OverlayWindow(frame, monitor_geometries=list(STAGGERED))
        overlay.setGeometry(0, 0, 6400, 1440)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_toolbar_stays_on_the_monitor_the_drag_started_on(self):
        # A drag begun on the left monitor and carried a little past the
        # bezel. Slightly more of the finished rectangle lands on the centre
        # monitor, so "largest overlap" handed the toolbar to the centre --
        # moving the controls off the screen being worked on for a reason
        # invisible to the user. The monitor the drag *started* on is what
        # "the monitor I ran the selection on" means.
        overlay = self._empty_overlay()

        self._drag(overlay, QPoint(1184, 243), QPoint(2779, 1017))

        assert overlay.selection.rect == QRect(1184, 243, 1595, 774)
        bar = overlay.bar.geometry()
        assert QRectF(STAGGERED_LEFT).contains(QRectF(bar)), f"bar at {bar}"

    def test_a_drag_that_lands_next_door_takes_its_toolbar_with_it(self):
        # Reported: a region drawn over the whole of the next monitor, begun
        # a few pixels the wrong side of the bezel, kept its toolbar on the
        # monitor the press landed on -- a screen away from every pixel
        # being marked up. The monitor the drag started on holds the chrome
        # while a fair share of the selection is still on it, and no longer.
        overlay = self._empty_overlay()

        self._drag(overlay, QPoint(1900, 200), QPoint(3800, 1300))

        bar = overlay.bar.geometry()
        assert QRectF(STAGGERED_CENTRE).contains(QRectF(bar)), f"bar at {bar}"

    def test_a_drag_started_on_the_right_monitor_keeps_its_toolbar_there(self):
        overlay = self._empty_overlay()

        self._drag(overlay, QPoint(5200, 400), QPoint(4200, 900))

        bar = overlay.bar.geometry()
        assert QRectF(STAGGERED_RIGHT).contains(QRectF(bar)), f"bar at {bar}"

    def test_a_picked_selection_has_no_anchor_and_uses_largest_overlap(self):
        # Window / Full screen produce a rect outright rather than by
        # dragging, so there is no "monitor I started on" to honour.
        overlay = self._overlay(QRect(1820, 400, 400, 300))

        assert overlay.selection.anchor is None
        assert overlay.placement.bounds() == STAGGERED_CENTRE

    def test_clearing_the_selection_forgets_where_it_started(self):
        overlay = self._empty_overlay()
        self._drag(overlay, QPoint(300, 600), QPoint(900, 900))
        assert overlay.selection.anchor is not None

        overlay.set_selection(None)

        assert overlay.selection.anchor is None

    def test_cancel_button_is_visible_with_no_selection_yet(self):
        # The regression the user actually hit: a fresh overlay, nothing
        # selected. SNX-80's close button went to the top-right corner of
        # the *window* -- (6350, 16) here, which is 172px above the
        # rightmost monitor's top edge and therefore on no screen at all.
        # The overlay came up dimmed with no visible control anywhere.
        frame = make_frame(image_size=(6400, 1440), logical_size=(6400, 1440))
        overlay = OverlayWindow(frame, monitor_geometries=list(STAGGERED))
        overlay.setGeometry(0, 0, 6400, 1440)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)

        button = overlay.notices.close_button.geometry()

        assert overlay.notices.close_button.isVisible()
        assert self._on_a_monitor(button), f"cancel button at {button} is on no monitor"

    def test_cancel_button_follows_the_selection_to_its_monitor(self):
        overlay = self._overlay(QRect(300, 700, 600, 250))

        button = overlay.notices.close_button.geometry()

        assert QRectF(STAGGERED_LEFT).contains(QRectF(button))
        assert button.top() >= STAGGERED_LEFT.top()

    def test_toast_confirms_on_the_selections_monitor(self):
        # "Bottom centre of the window" is the bottom centre of the whole
        # virtual desktop once one window spans every monitor -- so saving
        # a snip taken on the left monitor used to confirm it in the middle
        # of the centre one, ~2900px away from what the user was looking at.
        overlay = self._overlay(QRect(300, 700, 600, 250))

        overlay.notices.say("save", "Saved to ~/Pictures/snipux")
        toast = overlay.notices.toast.geometry()

        assert self._on_a_monitor(toast), f"toast at {toast} is on no monitor"
        assert QRectF(STAGGERED_LEFT).contains(QRectF(toast))

    def test_popover_flip_threshold_is_measured_from_its_own_monitor(self):
        # The spec's "bar top > 300px" is a distance from the top of the
        # screen the user is looking at. Read as an absolute window
        # coordinate it also counted the 201px this monitor is mounted
        # down the virtual desktop, flipping the popover upward far too
        # early -- off the top of the monitor.
        overlay = self._overlay(QRect(300, 250, 600, 120))

        QTest.mouseClick(overlay.bar._chip, Qt.MouseButton.LeftButton)
        popover = overlay.menus.capture.geometry()

        assert self._on_a_monitor(popover), f"popover at {popover} is on no monitor"
        assert popover.top() >= STAGGERED_LEFT.top()


class TestChromeClearsTheDesktopsOwnDock:
    """A dock or taskbar paints over this window, so every piece of floating
    chrome is clamped inside its monitor minus what the desktop reserves.

    Reported with the Ubuntu Dock fixed to the bottom: a selection reaching
    the bottom of the monitor put the bar and its tool hint under the dock,
    and none of the controls could be clicked.
    """

    DOCK = QMargins(0, 32, 0, 71)

    def _overlay(self, monkeypatch, margins=DOCK):
        monkeypatch.setattr(
            platform.current, "reserved_margins", lambda screen: margins
        )
        # The whole offscreen screen, so `screenAt` finds it and the
        # platform is actually asked, at any scale factor.
        available = QGuiApplication.primaryScreen().geometry()
        size = (available.width(), available.height())
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.setGeometry(0, 0, *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_a_whole_monitor_selection_keeps_the_bar_above_a_bottom_dock(
        self, monkeypatch
    ):
        overlay = self._overlay(monkeypatch)

        overlay.set_selection(overlay.rect())

        assert overlay.bar.isVisible()
        assert overlay.bar.geometry().bottom() <= overlay.rect().bottom() - self.DOCK.bottom()

    def test_the_tool_hint_stays_above_it_too(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        overlay.set_selection(overlay.rect())

        overlay.tool_hint.preview_tool("pen")

        assert overlay.tool_hint.strip.isVisible()
        hint = overlay.tool_hint.strip.geometry()
        assert hint.bottom() <= overlay.rect().bottom() - self.DOCK.bottom()

    def test_every_edge_the_desktop_reserves_is_left_out(self, monkeypatch):
        overlay = self._overlay(monkeypatch, QMargins(64, 32, 0, 71))

        assert overlay.placement.bounds() == QRectF(overlay.rect()).marginsRemoved(
            QMarginsF(64, 32, 0, 71)
        )


class TestControlsLandOnTheCapturesMonitor:
    """#49: "Capturing on the second monitor puts the toolbar on the main
    monitor", on the desk above.

    Each capture mode, taken on the second monitor and on the one mounted
    above, must capture there and put every piece of chrome there too -- the
    bar, the draw tray, both popovers, the toast and the close button.

    That holds where a capture leaves the bar no room beside it, as Full
    screen does, too: the bar stays on the capture's monitor, against its
    bottom margin (#79). Only a drag takes it and what hangs off it to
    another monitor, and what belongs to the capture rather than the bar --
    the close button, the toast and the chooser's tab -- stays behind then.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    ORIGIN = QPointF(*MOUNTED_ABOVE_ORIGIN)
    ON_EACH_MONITOR = pytest.mark.parametrize(
        "monitor", [ABOVE_SECOND, ABOVE_TOP], ids=["second", "mounted-above"]
    )

    def _overlay(self, monkeypatch, pointer_on: QRectF, provider=None) -> OverlayWindow:
        _point_the_os_at(monkeypatch, pointer_on)
        frame = make_frame(
            image_size=MOUNTED_ABOVE_SIZE,
            logical_size=MOUNTED_ABOVE_SIZE,
            logical_origin=MOUNTED_ABOVE_ORIGIN,
        )
        overlay = OverlayWindow(
            frame, monitor_geometries=list(MOUNTED_ABOVE), geometry_provider=provider
        )
        # Keeps the snip open once something is committed, so the bar is
        # still there to measure.
        overlay.chooser.set_after("edit")
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def _local(self, absolute: QPointF) -> QPoint:
        return (absolute - self.ORIGIN).toPoint()

    def _chrome_on_screen(self, overlay) -> list[tuple[str, QRectF]]:
        """Every visible child widget of `overlay`, in absolute coordinates.

        Not `Chooser` itself: it is the state machine behind the row, a
        widget that draws nothing and takes no clicks, and it never moves
        from the window's corner. Its row, hint pill and tab are each a
        child here in their own right -- and the tab is up once there is a
        selection (#66), so it has to land on the capture's monitor too.
        """
        return [
            (type(child).__name__, QRectF(child.geometry()).translated(self.ORIGIN))
            for child in overlay.findChildren(
                QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
            )
            if child.isVisible() and not child.isWindow() and child is not overlay.chooser
        ]

    # What belongs to the capture rather than to the bar, and so stays on
    # the capture's monitor wherever the bar goes (#50). The tab is the
    # chooser row folded once there is a selection (#66): it names the
    # capture's mode and destination and reopens the row over the capture.
    _THE_CAPTURES_OWN = {"Toast", "CloseButton", "_Tab"}

    def _off(self, overlay, monitor: QRectF, bar_on: QRectF | None = None) -> list[str]:
        """Every visible piece of chrome that is not where it belongs: the
        capture's own on `monitor`, and the bar and what hangs off it on
        `bar_on` (`monitor` too, unless given).
        """
        bar_on = monitor if bar_on is None else bar_on
        return [
            f"{name} at {rect}"
            for name, rect in self._chrome_on_screen(overlay)
            if not (monitor if name in self._THE_CAPTURES_OWN else bar_on).contains(rect)
        ]

    def _assert_capture_and_chrome_on(
        self, overlay, monitor: QRectF, bar_on: QRectF | None = None
    ) -> None:
        capture = overlay.absolute_selection()
        assert capture is not None, "nothing was captured"
        assert monitor.contains(capture), f"captured {capture}, not on {monitor}"
        # Each of these is placed by its own code path.
        overlay.bar.select_tool("pen")
        overlay.tools.toggle_style()
        overlay.menus.toggle_capture()
        overlay.notices.say("save", "Saved")
        names = [name for name, _rect in self._chrome_on_screen(overlay)]
        assert {"AnnotateRail", "StylePopover", "Toast", "CloseButton"} <= set(names), names
        assert self._off(overlay, monitor, bar_on) == []
        # A family menu is placed by a path of its own too, and closes the
        # style popover as it opens -- one menu at a time -- so it is
        # checked apart.
        overlay.menus.toggle_family("shapes")
        names = [name for name, _rect in self._chrome_on_screen(overlay)]
        assert "FamilyMenu" in names, names
        assert self._off(overlay, monitor, bar_on) == []

    def _take_full_screen(self, overlay, monitor: QRectF) -> None:
        # Armed rather than taken on this desk (#53): the preview opens on
        # the monitor the pointer is on, and a click there takes it.
        overlay.chooser.set_mode("Full screen")
        assert overlay.picking.hovered_monitor == monitor
        QTest.mouseClick(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            self._local(monitor.center()),
        )

    @ON_EACH_MONITOR
    def test_a_drag(self, monkeypatch, monitor):
        overlay = self._overlay(monkeypatch, monitor)
        start = self._local(monitor.topLeft() + QPointF(700, 400))
        end = self._local(monitor.topLeft() + QPointF(1900, 1000))

        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        QTest.mouseMove(overlay, end)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)

        self._assert_capture_and_chrome_on(overlay, monitor)

    @ON_EACH_MONITOR
    def test_a_window(self, monkeypatch, monitor):
        window = QRectF(monitor.x() + 400, monitor.y() + 300, 1400, 800)
        overlay = self._overlay(monkeypatch, monitor, _FakeWindowProvider(window))

        overlay.chooser.set_mode("Window")
        QTest.mouseClick(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            self._local(window.center()),
        )

        self._assert_capture_and_chrome_on(overlay, monitor)

    @ON_EACH_MONITOR
    def test_full_screen(self, monkeypatch, monitor):
        # The report's own words: the capture is on the second monitor. The
        # pointer is there and nothing has moved over the overlay yet --
        # Full screen chosen the moment it opens.
        overlay = self._overlay(monkeypatch, monitor)

        self._take_full_screen(overlay, monitor)

        assert overlay.absolute_selection() == monitor
        # A whole monitor leaves the bar no room beside it, and the bar stays
        # on that monitor all the same (#79).
        self._assert_capture_and_chrome_on(overlay, monitor)

    @ON_EACH_MONITOR
    def test_a_browser_page(self, monkeypatch, monitor):
        page = QRectF(monitor.x() + 200, monitor.y() + 150, 2000, 1100)
        overlay = self._overlay(monkeypatch, monitor, _FakeBrowserProvider(page))

        overlay.chooser.set_mode(tokens.BROWSER_MODE)

        self._assert_capture_and_chrome_on(overlay, monitor)

    @ON_EACH_MONITOR
    def test_the_active_window(self, monkeypatch, monitor):
        # Not in the issue's list, which predates the mode; the same
        # no-anchor path as Browser, and "every capture mode" covers it.
        window = QRectF(monitor.x() + 300, monitor.y() + 200, 1600, 900)
        overlay = self._overlay(
            monkeypatch, monitor, _FakeFocusedWindowProvider(("editor", window))
        )

        overlay.chooser.set_mode(tokens.ACTIVE_WINDOW_MODE)

        self._assert_capture_and_chrome_on(overlay, monitor)

    @ON_EACH_MONITOR
    def test_a_recalled_last_region(self, monkeypatch, monitor):
        region = QRectF(monitor.x() + 500, monitor.y() + 250, 1200, 700)
        setup_desktop.save_last_region(
            (round(region.x()), round(region.y()), round(region.width()), round(region.height()))
        )
        setup_desktop.save_reuse_last_region(True)

        overlay = self._overlay(monkeypatch, monitor)

        self._assert_capture_and_chrome_on(overlay, monitor)

    @ON_EACH_MONITOR
    def test_before_anything_is_selected_every_control_is_on_the_pointers_monitor(
        self, monkeypatch, monitor
    ):
        overlay = self._overlay(monkeypatch, monitor)

        names = [name for name, _rect in self._chrome_on_screen(overlay)]
        assert {"ChooserRow", "_HintPill", "CloseButton"} <= set(names), names
        assert self._off(overlay, monitor) == []

    @ON_EACH_MONITOR
    def test_the_controls_cross_a_bezel_together(self, monkeypatch, monitor):
        # The chooser row already followed the pointer; the close button
        # stayed wherever the window's centre put it.
        overlay = self._overlay(monkeypatch, ABOVE_MAIN)

        overlay.placement.cursor_pos = QPointF(self._local(monitor.center()))
        overlay.placement.follow_pointer()

        assert self._off(overlay, monitor) == []

    @ON_EACH_MONITOR
    def test_a_delay_counts_down_on_the_pointers_monitor(self, monkeypatch, monitor):
        overlay = self._overlay(monkeypatch, monitor)
        overlay.delayed.delay = tokens.DELAYS[1]

        overlay.chooser.set_mode("Region")
        try:
            countdown = QRectF(overlay.delayed.countdown.geometry())
            assert monitor.contains(countdown), f"countdown at {countdown}"
        finally:
            overlay.delayed.timer.stop()
            overlay.delayed.countdown.close()
