"""Where the bar goes when it is dragged, or has no room."""

import pytest
from PySide6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QMargins,
    QMarginsF,
)
from PySide6.QtGui import QColor, QGuiApplication, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from snipux import platform
from snipux import setup_desktop
from snipux.rail import style
from snipux.rail.shadow import Shadow
from snipux.rail.style import Metric
from snipux.design import tokens
from snipux.shapes import Rectangle
from snipux.overlay import OverlayWindow
from snipux.overlay.desk import Desk
from snipux.toolbar import FloatingBar, _Divider
from snipux.webui.mirror import Mirror

from overlay_support import (
    ABOVE_MAIN,
    ABOVE_SECOND,
    ABOVE_TOP,
    BASE_COLOR,
    MOUNTED_ABOVE,
    MOUNTED_ABOVE_ORIGIN,
    MOUNTED_ABOVE_SIZE,
    _close_stray_toplevel_windows,
    _point_the_os_at,
    _send_mouse,
    _styled_overlay,
    make_frame,
    pixel,
    qapp,
)


# ---------------------------------------------------------------------------
# Dragging the bar (#50)
# ---------------------------------------------------------------------------

from tests.overlay_support import tray_open

_BAR_POINTER_EVENTS = {
    "press": (QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
    "move": (QEvent.Type.MouseMove, Qt.MouseButton.NoButton),
    "release": (QEvent.Type.MouseButtonRelease, Qt.MouseButton.LeftButton),
}


def _bar_pointer(widget: QWidget, kind: str, local: QPointF, buttons) -> None:
    """Deliver one pointer event to `widget` at `local`, its own logical
    coordinates. Through `QApplication.sendEvent`, so a press `widget`
    declines is handed on to its parent the way Qt hands one on.
    """
    event_type, button = _BAR_POINTER_EVENTS[kind]
    QApplication.sendEvent(
        widget,
        QMouseEvent(
            event_type,
            QPointF(local),
            widget.mapToGlobal(QPointF(local)),
            button,
            buttons,
            Qt.KeyboardModifier.NoModifier,
        ),
    )


def _grip(bar: FloatingBar) -> QPointF:
    """A point on the bar's own surface -- its top padding, halfway along."""
    return QPointF(bar.width() / 2, 2)


def _drag_bar(
    bar: FloatingBar, travel: QPointF, *, at: QPointF | None = None, release: bool = True
) -> None:
    """Press on `bar` at `at` (its own coordinates; its grip by default),
    move the pointer `travel` in the parent's coordinates in two steps, and
    release.

    Each move is mapped against wherever the bar has got to by then, as Qt
    maps a grabbed drag's moves: the bar moves under the pointer, so a fixed
    point in the bar's own coordinates would be a pointer moving with it.
    """
    left = Qt.MouseButton.LeftButton
    start = at if at is not None else _grip(bar)
    start_in_parent = bar.mapToParent(start)
    _bar_pointer(bar, "press", start, left)
    for step in (0.5, 1.0):
        _bar_pointer(bar, "move", bar.mapFromParent(start_in_parent + travel * step), left)
    if release:
        _bar_pointer(
            bar, "release", bar.mapFromParent(start_in_parent + travel), Qt.MouseButton.NoButton
        )


class TestTheBarDrags:
    """The stills bar is dragged by its own surface -- the padding, the gaps
    between controls and the dividers -- and never by a control on it.
    """

    BOUNDS = QRectF(0, 0, 1600, 1000)
    SELECTION = QRect(400, 200, 200, 150)
    MARGIN = tokens.BarMetric.BAR_EDGE_MARGIN
    OFFSET = tokens.BarMetric.BAR_OFFSET_Y
    LEFT = Qt.MouseButton.LeftButton

    def _bar(self) -> FloatingBar:
        bar = FloatingBar()
        bar.reposition(self.SELECTION, self.BOUNDS)
        # Laid out now: an unshown widget defers its layout, and `childAt`
        # is what tells a grip from a control.
        bar.layout().activate()
        return bar

    def test_the_grip_these_tests_use_is_the_bars_own_surface(self):
        bar = self._bar()

        assert bar.childAt(_grip(bar).toPoint()) is None

    def test_a_drag_on_its_own_surface_moves_it(self):
        bar = self._bar()
        before = bar.pos()

        _drag_bar(bar, QPointF(-150, 300))

        assert bar.pos() == before + QPoint(-150, 300)

    def test_a_divider_is_a_grip_too(self):
        bar = self._bar()
        divider = bar.findChildren(_Divider)[0]
        before = bar.pos()

        _drag_bar(bar, QPointF(0, 200), at=QPointF(divider.geometry().center()))

        assert bar.pos() == before + QPoint(0, 200)

    def test_a_press_that_barely_moves_leaves_it_where_it_was(self):
        # A press on the padding is usually a click that missed a button.
        bar = self._bar()
        before = bar.pos()
        started = []
        bar.dragStarted.connect(lambda: started.append(True))

        _drag_bar(bar, QPointF(QApplication.startDragDistance() / 3, 0))

        assert bar.pos() == before
        assert started == []

    def test_a_press_on_a_button_is_still_a_click(self):
        bar = self._bar()
        before = bar.pos()
        picked = []
        bar.toolSelected.connect(picked.append)
        button = bar._tool_buttons["text"]
        centre = QPointF(button.width() / 2, button.height() / 2)
        # Past the drag distance, and still inside the button.
        slid = centre + QPointF(QApplication.startDragDistance() + 1, 0)
        assert button.rect().contains(slid.toPoint())

        _bar_pointer(button, "press", centre, self.LEFT)
        _bar_pointer(button, "move", slid, self.LEFT)
        _bar_pointer(button, "release", slid, Qt.MouseButton.NoButton)

        assert picked == ["text"]
        assert bar.pos() == before
        assert not bar.is_dragging

    def test_no_control_on_the_row_is_a_grip(self):
        bar = self._bar()
        controls = [
            *bar._tool_buttons.values(),
            *(button.notch for button in bar._tool_buttons.values() if button.notch),
            bar._style_dot,
            bar._watermark,
            bar._watermark.notch,
            bar._action,
            bar._undo_button,
            bar._clear_button,
        ]

        for control in controls:
            centre = control.mapTo(bar, control.rect().center())
            assert not bar._is_grip(QPointF(centre)), control

    def test_a_control_that_declines_its_press_is_still_not_a_grip(self):
        # A label or a plainly painted widget declines every press, and Qt
        # hands it on to the bar. A slot built from one must not become a
        # grip in the middle of the row.
        bar = self._bar()
        slot = bar._tool_buttons["step"]
        label = QLabel("slot", bar)
        label.setGeometry(slot.geometry())
        label.show()
        label.raise_()
        before = bar.pos()
        centre = QPointF(label.rect().center())

        _bar_pointer(label, "press", centre, self.LEFT)
        _bar_pointer(label, "move", centre + QPointF(0, 200), self.LEFT)
        _bar_pointer(label, "release", centre + QPointF(0, 200), Qt.MouseButton.NoButton)

        assert bar.pos() == before
        assert not bar.is_dragging

    def test_a_disabled_button_is_not_a_grip_either(self):
        # Undo with nothing to undo sits in the middle of the row. Qt's
        # buttons keep a press while disabled rather than let it through.
        bar = self._bar()
        undo = bar._undo_button
        assert not undo.isEnabled()
        before = bar.pos()
        centre = QPointF(undo.rect().center())

        _bar_pointer(undo, "press", centre, self.LEFT)
        _bar_pointer(undo, "move", centre + QPointF(0, 200), self.LEFT)
        _bar_pointer(undo, "release", centre + QPointF(0, 200), Qt.MouseButton.NoButton)

        assert bar.pos() == before
        assert not bar.is_dragging

    def test_it_stays_inside_its_bounds_however_far_it_is_dragged(self):
        bar = self._bar()
        inside = self.BOUNDS.adjusted(self.MARGIN, self.MARGIN, -self.MARGIN, -self.MARGIN)

        _drag_bar(bar, QPointF(5000, 5000))
        assert QRectF(bar.geometry()).bottomRight() == inside.bottomRight()

        _drag_bar(bar, QPointF(-9000, -9000))
        assert QRectF(bar.geometry()).topLeft() == inside.topLeft()

    def test_the_cursor_says_the_surface_can_be_taken_hold_of(self):
        bar = FloatingBar()
        assert bar.cursor().shape() != Qt.CursorShape.OpenHandCursor

        bar.reposition(self.SELECTION, self.BOUNDS)
        bar.layout().activate()
        assert bar.cursor().shape() == Qt.CursorShape.OpenHandCursor
        assert bar._tool_buttons["pen"].cursor().shape() == Qt.CursorShape.PointingHandCursor

        _drag_bar(bar, QPointF(0, 200), release=False)
        assert bar.cursor().shape() == Qt.CursorShape.ClosedHandCursor

        _bar_pointer(bar, "release", _grip(bar), Qt.MouseButton.NoButton)
        assert bar.cursor().shape() == Qt.CursorShape.OpenHandCursor

    def test_a_re_sync_for_the_same_selection_keeps_it_where_it_was_dragged(self):
        bar = self._bar()
        _drag_bar(bar, QPointF(-300, 200))
        dragged = bar.pos()

        bar.reposition(QRect(self.SELECTION), self.BOUNDS)

        assert bar.pos() == dragged

    def test_a_new_selection_puts_it_beside_that_selection_again(self):
        bar = self._bar()
        _drag_bar(bar, QPointF(-300, 200))
        reframed = QRect(400, 200, 200, 160)

        bar.reposition(reframed, self.BOUNDS)

        assert QRectF(bar.geometry()).top() == QRectF(reframed).bottom() + self.OFFSET


class TestTheBarsSpot:
    """A position is remembered as a fraction of the room the bar can travel
    inside its bounds, so it names the same place on any monitor.
    """

    SIZE = QSize(448, 42)
    MARGIN = tokens.BarMetric.BAR_EDGE_MARGIN

    def _inside(self, bounds: QRectF) -> QRectF:
        return bounds.adjusted(self.MARGIN, self.MARGIN, -self.MARGIN, -self.MARGIN)

    def test_the_corners_are_the_ends_of_its_travel(self):
        bounds = QRectF(0, 0, 1600, 1000)
        inside = self._inside(bounds)

        top_left = FloatingBar.from_spot((0.0, 0.0), bounds, self.SIZE)
        bottom_right = FloatingBar.from_spot((1.0, 1.0), bounds, self.SIZE)

        assert QPointF(top_left) == inside.topLeft()
        assert QRectF(QRect(bottom_right, self.SIZE)).bottomRight() == inside.bottomRight()

    def test_a_position_round_trips(self):
        bounds = QRectF(0, 0, 1600, 1000)

        spot = FloatingBar.spot(QPointF(300, 700), bounds, self.SIZE)

        assert FloatingBar.from_spot(spot, bounds, self.SIZE) == QPoint(300, 700)

    def test_a_corner_is_the_same_corner_on_a_monitor_of_another_size(self):
        spot = FloatingBar.spot(
            QPointF(2560 - self.MARGIN - self.SIZE.width(), self.MARGIN),
            QRectF(0, 0, 2560, 1440),
            self.SIZE,
        )
        smaller = QRectF(0, 0, 1280, 800)

        placed = QRectF(QRect(FloatingBar.from_spot(spot, smaller, self.SIZE), self.SIZE))

        assert placed.topRight() == self._inside(smaller).topRight()

    def test_on_a_monitor_with_a_negative_origin(self):
        # Left of and above the primary: no arithmetic may lean on a zero edge.
        bounds = QRectF(-1920, -1080, 1920, 1080)

        placed = QRectF(QRect(FloatingBar.from_spot((1.0, 0.0), bounds, self.SIZE), self.SIZE))

        assert placed.topRight() == self._inside(bounds).topRight()
        assert FloatingBar.spot(placed.topLeft(), bounds, self.SIZE) == (1.0, 0.0)

    def test_a_value_from_outside_the_range_still_lands_inside(self):
        bounds = QRectF(0, 0, 1600, 1000)

        placed = QRectF(QRect(FloatingBar.from_spot((3.0, -2.0), bounds, self.SIZE), self.SIZE))

        assert self._inside(bounds).contains(placed)

    def test_a_bar_wider_than_its_bounds_is_pinned_where_it_always_was(self):
        bounds = QRectF(0, 0, 400, 1000)

        placed = FloatingBar.from_spot((1.0, 0.5), bounds, self.SIZE)

        assert placed.x() == self.MARGIN


class TestTheBarWithNoRoomAnywhere:
    """#50 through the overlay, on a single monitor -- where a selection with
    no room beside it is worst, because there is no other screen at all.
    """

    SIZE = (1600, 1000)
    MARGIN = tokens.BarMetric.BAR_EDGE_MARGIN
    OFFSET = Metric.RAIL_GAP
    LEFT = Qt.MouseButton.LeftButton
    NONE = Qt.MouseButton.NoButton

    def _overlay(self, monkeypatch, size=SIZE) -> OverlayWindow:
        monkeypatch.setattr(
            platform.current, "reserved_margins", lambda screen: QMargins()
        )
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame, monitor_geometries=[QRectF(0, 0, *size)])
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def _whole(self, overlay: OverlayWindow) -> OverlayWindow:
        monitor = overlay.desk.monitors[0].toRect()
        overlay.set_selection(QRect(0, 0, monitor.width(), monitor.height()))
        assert overlay.bar.isVisible()
        return overlay

    def _inside(self, overlay: OverlayWindow) -> QRectF:
        bounds = overlay.placement.bounds()
        return bounds.adjusted(self.MARGIN, self.MARGIN, -self.MARGIN, -self.MARGIN)

    def test_with_nothing_remembered_it_sits_where_it_always_has(self, monkeypatch):
        overlay = self._whole(self._overlay(monkeypatch))

        bar = QRectF(overlay.bar.geometry())

        assert bar.bottom() == overlay.placement.bounds().bottom() - style.Metric.RAIL_GAP
        assert self._inside(overlay).contains(bar)

    def test_a_drag_moves_it_off_what_it_covered(self, monkeypatch):
        overlay = self._whole(self._overlay(monkeypatch))
        before = overlay.bar.pos()

        _drag_bar(overlay.bar, QPointF(-400, -600))

        assert overlay.bar.pos() == before + QPoint(-400, -600)

    def test_where_it_was_dragged_is_remembered(self, monkeypatch):
        overlay = self._whole(self._overlay(monkeypatch))
        assert setup_desktop.load_bar_position() is None

        _drag_bar(overlay.bar, QPointF(-400, -600))

        bar = overlay.bar
        expected = FloatingBar.spot(QPointF(bar.pos()), overlay.placement.bounds(), bar.size())
        remembered = setup_desktop.load_bar_position()
        assert remembered.monitor == setup_desktop.BAR_ON_OWN_MONITOR
        assert remembered.spot == pytest.approx(expected)

    def test_the_next_snip_with_no_room_puts_it_there(self, monkeypatch):
        first = self._whole(self._overlay(monkeypatch))
        _drag_bar(first.bar, QPointF(-400, -600))
        dragged = first.bar.pos()

        second = self._whole(self._overlay(monkeypatch))

        assert second.bar.pos() == dragged

    def test_it_survives_a_monitor_of_another_size(self, monkeypatch):
        first = self._whole(self._overlay(monkeypatch, size=(2560, 1440)))
        _drag_bar(first.bar, QPointF(-700, -500))
        spot = setup_desktop.load_bar_position().spot

        second = self._whole(self._overlay(monkeypatch, size=(1280, 800)))

        bar = second.bar
        assert bar.pos() == FloatingBar.from_spot(spot, second.placement.bounds(), bar.size())
        assert self._inside(second).contains(QRectF(bar.geometry()))

    def test_a_corner_it_was_dragged_into_is_that_corner_on_a_smaller_monitor(
        self, monkeypatch
    ):
        first = self._whole(self._overlay(monkeypatch, size=(2560, 1440)))
        _drag_bar(first.bar, QPointF(5000, -5000))

        second = self._whole(self._overlay(monkeypatch, size=(1280, 800)))

        assert QRectF(second.bar.geometry()).topRight() == self._inside(second).topRight()

    def test_a_remembered_place_is_not_used_while_there_is_room(self, monkeypatch):
        setup_desktop.save_bar_position(
            setup_desktop.BarPosition(setup_desktop.BAR_ON_OWN_MONITOR, (0.5, 0.5))
        )
        overlay = self._overlay(monkeypatch)
        selection = QRect(700, 400, 200, 150)
        bar = overlay.bar
        # Where the remembered place would have put it: over the selection.
        remembered = QRect(
            FloatingBar.from_spot((0.5, 0.5), overlay.placement.bounds(), bar.sizeHint()),
            bar.sizeHint(),
        )
        assert QRectF(remembered).intersects(QRectF(selection))

        overlay.set_selection(selection)

        assert not QRectF(bar.geometry()).intersects(QRectF(selection))
        assert QRectF(bar.geometry()).top() == QRectF(selection).bottom() + self.OFFSET

    def test_a_drag_beside_a_selection_with_room_is_not_remembered(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        overlay.set_selection(QRect(700, 400, 200, 150))

        _drag_bar(overlay.bar, QPointF(-300, 250))

        assert setup_desktop.load_bar_position() is None
        self._whole(overlay)
        bar = QRectF(overlay.bar.geometry())
        assert bar.bottom() == overlay.placement.bounds().bottom() - style.Metric.RAIL_GAP

    def test_the_dragged_place_holds_while_the_snip_is_marked_up(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        selection = QRect(700, 400, 200, 150)
        overlay.set_selection(selection)
        _drag_bar(overlay.bar, QPointF(-300, 250))
        dragged = overlay.bar.pos()

        overlay.ink.add(
            Rectangle(
                colour=QColor("#ff0000"),
                stroke_width=4,
                start=QPointF(710, 410),
                end=QPointF(800, 500),
            )
        )
        overlay.set_selection(QRect(selection))

        assert overlay.bar.pos() == dragged

    def test_a_stored_place_it_cannot_read_leaves_placement_automatic(self, monkeypatch):
        path = setup_desktop.config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"bar_position": [0.5, "low"]}')

        overlay = self._whole(self._overlay(monkeypatch))

        bar = QRectF(overlay.bar.geometry())
        assert bar.bottom() == overlay.placement.bounds().bottom() - style.Metric.RAIL_GAP

    # -- a drag ends without its release, as a mark's does ----------------

    def _mid_drag(self, monkeypatch) -> OverlayWindow:
        overlay = self._whole(self._overlay(monkeypatch))
        _drag_bar(overlay.bar, QPointF(-200, -300), release=False)
        assert overlay.bar.is_dragging
        return overlay

    def test_a_move_with_no_button_held_ends_it_where_it_stood(self, monkeypatch):
        overlay = self._mid_drag(monkeypatch)
        dragged = overlay.bar.pos()

        _send_mouse(overlay, "move", QPoint(50, 50), self.NONE)

        assert not overlay.bar.is_dragging
        assert overlay.bar.pos() == dragged
        assert setup_desktop.load_bar_position() is not None

    def test_later_movement_no_longer_moves_it(self, monkeypatch):
        overlay = self._mid_drag(monkeypatch)
        dragged = overlay.bar.pos()
        _send_mouse(overlay, "move", QPoint(50, 50), self.NONE)

        _bar_pointer(overlay.bar, "move", QPointF(400, 400), self.LEFT)

        assert overlay.bar.pos() == dragged

    def test_a_press_on_the_frame_ends_it(self, monkeypatch):
        overlay = self._mid_drag(monkeypatch)
        dragged = overlay.bar.pos()

        _send_mouse(overlay, "press", QPoint(50, 50), self.LEFT)

        assert not overlay.bar.is_dragging
        assert overlay.bar.pos() == dragged

    def test_focus_leaving_the_window_ends_it(self, monkeypatch):
        overlay = self._mid_drag(monkeypatch)

        QApplication.sendEvent(overlay, QEvent(QEvent.Type.WindowDeactivate))

        assert not overlay.bar.is_dragging

    # -- what hangs off the bar -------------------------------------------

    def test_a_drag_closes_an_open_stamps_menu(self, monkeypatch):
        overlay = self._whole(self._overlay(monkeypatch))
        overlay.menus.open("stamp")
        menu = overlay.menus.stamps
        assert not menu.isHidden()

        _drag_bar(overlay.bar, QPointF(0, -400))

        assert menu.isHidden()

    def test_a_drag_closes_an_open_watermark_menu(self, monkeypatch):
        # #69's menu is anchored to its slot, as the stamps' is, so a bar on
        # the move takes it down the same way.
        overlay = self._whole(self._overlay(monkeypatch))
        overlay.watermark.toggle_menu()
        menu = overlay.watermark.menu
        assert not menu.isHidden()

        _drag_bar(overlay.bar, QPointF(0, -400))

        assert menu.isHidden()

    def test_a_drag_takes_the_tools_options_along(self, monkeypatch):
        overlay = self._whole(self._overlay(monkeypatch))
        overlay.bar.select_tool("pen")
        drawer = overlay.tool_options.drawer
        assert drawer.isVisible()

        _drag_bar(overlay.bar, QPointF(0, -400))

        rail = overlay.bar.geometry()
        assert tray_open(overlay)
        assert abs(drawer.geometry().center().x() - rail.center().x()) <= 1
        assert drawer.geometry().intersects(rail)

    def test_a_press_that_goes_nowhere_leaves_a_menu_open(self, monkeypatch):
        overlay = self._whole(self._overlay(monkeypatch))
        overlay.menus.open("stamp")

        _drag_bar(overlay.bar, QPointF(1, 1))

        assert not overlay.menus.stamps.isHidden()

    def test_a_bar_dragged_over_the_selection_is_not_in_the_export(self, monkeypatch):
        overlay = self._whole(self._overlay(monkeypatch, size=(660, 600)))
        _drag_bar(overlay.bar, QPointF(0, -250))
        bar = overlay.bar.geometry()
        assert overlay.bar.isVisible()
        assert QRectF(overlay.selection.rect).contains(QRectF(bar))

        rendered = overlay.delivery.rendered_image()

        assert pixel(rendered, bar.center()) == QColor(10, 20, 30)
        assert pixel(rendered, bar.topLeft() + QPoint(4, 4)) == QColor(10, 20, 30)


class TestADraggedBarClearsTheDock:
    """Dragged or remembered, the bar and everything hanging off it stay
    inside `placement.bounds` -- the monitor less the top bar and the dock.
    """

    DOCK = QMargins(0, 32, 0, 71)
    MARGIN = tokens.BarMetric.BAR_EDGE_MARGIN

    def _overlay(self, monkeypatch) -> OverlayWindow:
        # As `TestChromeClearsTheDesktopsOwnDock` builds it: the whole
        # offscreen screen, so the platform is actually asked for margins.
        monkeypatch.setattr(
            platform.current, "reserved_margins", lambda screen: self.DOCK
        )
        available = QGuiApplication.primaryScreen().geometry()
        size = (available.width(), available.height())
        frame = make_frame(image_size=size, logical_size=size)
        overlay = OverlayWindow(frame)
        overlay.setGeometry(0, 0, *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(overlay.rect())
        assert overlay.bar.isVisible()
        return overlay

    def _assert_inside(self, bounds: QRectF, bar: QRectF) -> None:
        # The offscreen screen is 533 logical px wide at 1.5x, too narrow
        # for the bar and its margins, so no placement can contain it
        # sideways there. What this class is about -- the top bar and the
        # dock -- is vertical, and holds at any scale; the sides are checked
        # wherever the bar can fit at all.
        assert bounds.top() <= bar.top() and bar.bottom() <= bounds.bottom()
        if bar.width() + 2 * self.MARGIN <= bounds.width():
            assert bounds.contains(bar)

    def test_dragging_it_down_stops_above_a_bottom_dock(self, monkeypatch):
        overlay = self._overlay(monkeypatch)

        _drag_bar(overlay.bar, QPointF(0, 5000))

        bar = QRectF(overlay.bar.geometry())
        self._assert_inside(overlay.placement.bounds(), bar)
        assert bar.bottom() == overlay.rect().height() - self.DOCK.bottom() - self.MARGIN

    def test_dragging_it_up_stops_below_the_top_bar(self, monkeypatch):
        overlay = self._overlay(monkeypatch)

        _drag_bar(overlay.bar, QPointF(0, -5000))

        assert overlay.bar.geometry().top() == self.DOCK.top() + self.MARGIN

    def test_a_remembered_corner_lands_above_the_dock(self, monkeypatch):
        setup_desktop.save_bar_position(
            setup_desktop.BarPosition(setup_desktop.BAR_ON_OWN_MONITOR, (1.0, 1.0))
        )

        overlay = self._overlay(monkeypatch)

        bar = QRectF(overlay.bar.geometry())
        self._assert_inside(overlay.placement.bounds(), bar)
        assert bar.bottom() == overlay.rect().height() - self.DOCK.bottom() - self.MARGIN

    def test_menus_and_the_drawer_stay_inside_after_a_drag_into_a_corner(
        self, monkeypatch
    ):
        overlay = self._overlay(monkeypatch)
        overlay.bar.select_tool("pen")
        _drag_bar(overlay.bar, QPointF(5000, 5000))
        bounds = overlay.placement.bounds()

        overlay.menus.open("stamp")
        assert bounds.contains(QRectF(overlay.menus.stamps.geometry()))

        overlay.bar.select_tool("pen")
        assert overlay.tool_options.drawer.isVisible()
        assert bounds.contains(QRectF(overlay.tool_options.drawer.geometry()))


class TestTheBarWithNoRoomBesideTheSelection:
    """#50 and #79 on #49's desk: three monitors, one mounted above the other
    two and offset, so the frame's origin is negative and every window-local
    y is 1440 more than its absolute one.

    A selection that leaves the bar no room beside it keeps the bar on its own
    monitor, against that monitor's bottom margin (#79). A drag can carry the
    bar, and everything hung off it, to the nearest other monitor -- inside
    that monitor's usable area, clear of its dock -- and a drag in the no-room
    case is remembered and wins next time. Room beside the selection still
    wins over all of it.
    """

    ORIGIN = QPointF(*MOUNTED_ABOVE_ORIGIN)
    MARGIN = tokens.BarMetric.BAR_EDGE_MARGIN
    OFFSET = Metric.RAIL_GAP
    OWN = setup_desktop.BAR_ON_OWN_MONITOR
    OTHER = setup_desktop.BAR_ON_OTHER_MONITOR
    LEFT = Qt.MouseButton.LeftButton
    # A top bar, and a dock down the left edge and along the bottom: the two
    # edges of the second monitor a bar sent over from the main one lands
    # against.
    DOCK = QMargins(64, 32, 0, 71)

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay(
        self, monkeypatch, pointer_on: QRectF = ABOVE_MAIN, docks=None
    ) -> OverlayWindow:
        """The three-monitor overlay, with the pointer on `pointer_on` and
        `docks` -- pairs of an absolute monitor rect and the margins its
        desktop reserves -- defaulting to `DOCK` on the second monitor.
        """
        _point_the_os_at(monkeypatch, pointer_on)
        docks = [(ABOVE_SECOND, self.DOCK)] if docks is None else docks
        # Stubbed at the overlay's own seam rather than the platform's,
        # which is asked about a QScreen: none of these monitors is one.
        monkeypatch.setattr(
            Desk,
            "_reserved_margins",
            lambda _self, monitor: next(
                (margins for rect, margins in docks if rect == monitor), QMargins()
            ),
        )
        frame = make_frame(
            image_size=MOUNTED_ABOVE_SIZE,
            logical_size=MOUNTED_ABOVE_SIZE,
            logical_origin=MOUNTED_ABOVE_ORIGIN,
        )
        overlay = OverlayWindow(frame, monitor_geometries=list(MOUNTED_ABOVE))
        overlay.chooser.set_after("edit")
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def _single(self, monkeypatch) -> OverlayWindow:
        """The overlay as Wayland opens it on this desk: over the monitor
        mounted above and no other, its frame cropped to that monitor.
        """
        _point_the_os_at(monkeypatch, ABOVE_TOP)
        monkeypatch.setattr(
            Desk, "_reserved_margins", lambda _self, monitor: QMargins()
        )
        size = (round(ABOVE_TOP.width()), round(ABOVE_TOP.height()))
        frame = make_frame(
            image_size=size,
            logical_size=size,
            logical_origin=(ABOVE_TOP.x(), ABOVE_TOP.y()),
        )
        overlay = OverlayWindow(frame, monitor_geometries=[ABOVE_TOP])
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(0, 0, *size))
        assert overlay.bar.isVisible()
        return overlay

    def _local(self, absolute: QRectF) -> QRect:
        return absolute.translated(-self.ORIGIN).toRect()

    def _absolute(self, widget: QWidget, origin: QPointF | None = None) -> QRectF:
        """`widget`'s geometry, window-local in, absolute logical out."""
        return QRectF(widget.geometry()).translated(self.ORIGIN if origin is None else origin)

    def _inside(self, usable: QRectF) -> QRectF:
        """Where a bar kept `BAR_EDGE_MARGIN` inside `usable` may be."""
        return usable.adjusted(self.MARGIN, self.MARGIN, -self.MARGIN, -self.MARGIN)

    def _take_whole(self, overlay: OverlayWindow, monitor: QRectF) -> None:
        overlay.set_selection(self._local(monitor))
        assert overlay.bar.isVisible()

    def _store(self, text: str) -> None:
        path = setup_desktop.config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    # -- with no room, it stays on the selection's monitor --------------------

    @pytest.mark.parametrize(
        "monitor", [ABOVE_MAIN, ABOVE_SECOND, ABOVE_TOP], ids=["main", "second", "mounted-above"]
    )
    def test_a_whole_monitor_keeps_the_bar_on_it_against_its_bottom(self, monkeypatch, monitor):
        # #79: it was sent to the nearest other monitor, a bezel away from the
        # work, and reported as bad UX.
        overlay = self._overlay(monkeypatch, pointer_on=monitor)

        self._take_whole(overlay, monitor)

        bar = self._absolute(overlay.bar)
        usable = overlay.desk.usable_area(monitor)
        assert self._inside(usable).contains(bar), f"bar at {bar}"
        assert bar.bottom() == usable.bottom() - style.Metric.RAIL_GAP
        # Centred on the selection, which a dock down one side does not move.
        assert abs(bar.center().x() - monitor.center().x()) <= 1
        assert overlay.placement.bar_bounds() == overlay.placement.bounds()

    def test_a_drag_is_offered_no_monitor_the_selection_reaches_into(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        # All of the main monitor's height, and on into the second monitor,
        # which would otherwise be the nearest.
        selection = QRectF(0, 0, 3000, 1440)

        overlay.set_selection(self._local(selection))

        bar = self._absolute(overlay.bar)
        assert self._inside(ABOVE_MAIN).contains(bar), f"bar at {bar}"
        assert overlay.placement.bar_elsewhere() == overlay.desk.to_local_rect(ABOVE_TOP)

    def test_a_monitor_too_small_to_hold_the_bar_is_not_offered_to_a_drag(self, monkeypatch):
        # A dock leaving the second monitor narrower than the bar.
        overlay = self._overlay(monkeypatch, docks=[(ABOVE_SECOND, QMargins(2300, 0, 0, 0))])

        self._take_whole(overlay, ABOVE_MAIN)

        assert overlay.placement.bar_elsewhere() == overlay.desk.to_local_rect(ABOVE_TOP)

    # -- what follows it onto another monitor, and what does not -------------

    def test_everything_hung_off_the_bar_follows_it_inside_that_monitors_usable_area(
        self, monkeypatch
    ):
        overlay = self._overlay(monkeypatch)
        self._take_whole(overlay, ABOVE_MAIN)
        _drag_bar(overlay.bar, QPointF(2000, -400))
        usable = overlay.desk.usable_area(ABOVE_SECOND)
        assert usable == ABOVE_SECOND.marginsRemoved(QMarginsF(self.DOCK))

        def assert_inside(name: str, widget: QWidget) -> None:
            assert widget.isVisible(), f"{name} is not showing"
            rect = self._absolute(widget)
            assert usable.contains(rect), f"{name} at {rect}, outside {usable}"

        bar = self._absolute(overlay.bar)
        assert self._inside(usable).contains(bar), f"bar at {bar}"

        overlay.menus.open("stamp")
        assert_inside("stamps menu", overlay.menus.stamps)
        overlay.bar.select_tool("pen")
        assert_inside("drawer", overlay.tool_options.drawer)
        overlay.watermark.toggle_menu()
        assert_inside("watermark menu", overlay.watermark.menu)

        # And nothing else that is up is left behind in a gap, whatever the
        # bar comes to carry. What stays with the capture is checked on the
        # capture's monitor in the test below; the chooser itself draws
        # nothing.
        stays = {
            overlay.notices.close_button,
            overlay.notices.toast,
            overlay.chooser,
            overlay.chooser.row,
        }
        for child in overlay.findChildren(
            QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
        ):
            # A shadow reaches past what casts it, monitor edge or not.
            if isinstance(child, Shadow):
                continue
            if child.isVisible() and not child.isWindow() and child not in stays:
                assert_inside(type(child).__name__, child)

    def test_what_belongs_to_the_capture_stays_on_the_captures_monitor(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        self._take_whole(overlay, ABOVE_MAIN)
        _drag_bar(overlay.bar, QPointF(2000, -400))
        assert ABOVE_SECOND.contains(self._absolute(overlay.bar))

        overlay.notices.say("save", "Saved")

        for name, widget in (
            ("toast", overlay.notices.toast),
        ):
            assert widget.isVisible(), name
            rect = self._absolute(widget)
            assert ABOVE_MAIN.contains(rect), f"{name} at {rect}"

    # -- room beside the selection, and a single monitor -----------------------

    def test_room_beside_the_selection_still_wins(self, monkeypatch):
        setup_desktop.save_bar_position(setup_desktop.BarPosition(self.OTHER, (0.5, 0.5)))
        overlay = self._overlay(monkeypatch)
        selection = QRectF(700, 400, 1200, 700)

        overlay.set_selection(self._local(selection))

        bar = self._absolute(overlay.bar)
        assert ABOVE_MAIN.contains(bar)
        assert bar.top() == selection.bottom() + self.OFFSET
        assert overlay.placement.bar_bounds() == overlay.placement.bounds()

    def test_a_drag_beside_a_selection_with_room_stays_on_its_monitor(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        overlay.set_selection(self._local(QRectF(700, 400, 1200, 700)))

        _drag_bar(overlay.bar, QPointF(3000, 0))

        assert self._inside(ABOVE_MAIN).contains(self._absolute(overlay.bar))
        assert setup_desktop.load_bar_position() is None

    def test_on_a_single_monitor_it_sits_where_it_always_has(self, monkeypatch):
        overlay = self._single(monkeypatch)
        origin = QPointF(ABOVE_TOP.topLeft())

        bar = self._absolute(overlay.bar, origin)

        assert overlay.placement.bar_elsewhere() is None
        assert bar.bottom() == ABOVE_TOP.bottom() - style.Metric.RAIL_GAP
        assert self._inside(ABOVE_TOP).contains(bar)

    def test_on_a_single_monitor_a_drag_is_remembered_as_its_own(self, monkeypatch):
        overlay = self._single(monkeypatch)

        _drag_bar(overlay.bar, QPointF(-600, -900))

        assert setup_desktop.load_bar_position().monitor == self.OWN

    def test_on_a_single_monitor_a_place_remembered_on_the_other_keeps_its_spot(
        self, monkeypatch
    ):
        setup_desktop.save_bar_position(setup_desktop.BarPosition(self.OTHER, (1.0, 0.0)))

        overlay = self._single(monkeypatch)

        bar = self._absolute(overlay.bar, QPointF(ABOVE_TOP.topLeft()))
        assert bar.topRight() == self._inside(ABOVE_TOP).topRight()

    # -- a drag is remembered, and wins next time ------------------------------

    def test_a_drag_onto_the_other_monitor_is_remembered_and_wins_next_time(self, monkeypatch):
        first = self._overlay(monkeypatch)
        self._take_whole(first, ABOVE_MAIN)

        _drag_bar(first.bar, QPointF(2000, -400))

        dragged = self._absolute(first.bar)
        assert self._inside(first.desk.usable_area(ABOVE_SECOND)).contains(dragged)
        assert setup_desktop.load_bar_position().monitor == self.OTHER
        second = self._overlay(monkeypatch)
        self._take_whole(second, ABOVE_MAIN)
        assert self._absolute(second.bar) == dragged

    def test_a_drag_on_the_selections_own_monitor_is_remembered_and_wins_next_time(
        self, monkeypatch
    ):
        first = self._overlay(monkeypatch)
        self._take_whole(first, ABOVE_MAIN)
        before = self._absolute(first.bar)

        _drag_bar(first.bar, QPointF(-600, -500))

        dragged = self._absolute(first.bar)
        assert dragged.topLeft() == before.topLeft() + QPointF(-600, -500)
        assert self._inside(ABOVE_MAIN).contains(dragged)
        assert setup_desktop.load_bar_position().monitor == self.OWN

        second = self._overlay(monkeypatch)
        self._take_whole(second, ABOVE_MAIN)
        assert self._absolute(second.bar) == dragged

    def test_a_drag_from_a_remembered_place_onto_the_other_monitor_wins_next_time(
        self, monkeypatch
    ):
        setup_desktop.save_bar_position(setup_desktop.BarPosition(self.OWN, (0.5, 0.5)))
        first = self._overlay(monkeypatch)
        self._take_whole(first, ABOVE_MAIN)
        # The remembered place wins over the placement at the bottom.
        assert self._inside(ABOVE_MAIN).contains(self._absolute(first.bar))

        _drag_bar(first.bar, QPointF(2000, 0))

        dragged = self._absolute(first.bar)
        assert self._inside(first.desk.usable_area(ABOVE_SECOND)).contains(dragged)
        assert setup_desktop.load_bar_position().monitor == self.OTHER
        second = self._overlay(monkeypatch)
        self._take_whole(second, ABOVE_MAIN)
        assert self._absolute(second.bar) == dragged

    def test_a_drag_is_never_left_in_a_gap_nor_on_a_third_monitor(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        self._take_whole(overlay, ABOVE_MAIN)
        bar = overlay.bar
        press = bar.mapToParent(_grip(bar))
        _bar_pointer(bar, "press", _grip(bar), self.LEFT)

        def carry_to(offset: QPointF) -> QRectF:
            _bar_pointer(bar, "move", bar.mapFromParent(press + offset), self.LEFT)
            return self._absolute(bar)

        # Up past the second monitor's top, into the gap right of the monitor
        # mounted above: the bar stops at the second monitor's top bar.
        in_the_gap = carry_to(QPointF(3000, -2200))
        assert self._inside(overlay.desk.usable_area(ABOVE_SECOND)).contains(in_the_gap)
        assert in_the_gap.top() == ABOVE_SECOND.top() + self.DOCK.top() + self.MARGIN

        # On over the monitor mounted above, which the bar is never sent to:
        # it lands on the nearer of its two, the main monitor, below it.
        over_the_third = carry_to(QPointF(0, -2200))
        assert self._inside(ABOVE_MAIN).contains(over_the_third), f"bar at {over_the_third}"
        assert not over_the_third.intersects(ABOVE_TOP)

        _bar_pointer(
            bar, "release", bar.mapFromParent(press + QPointF(0, -2200)), Qt.MouseButton.NoButton
        )
        assert setup_desktop.load_bar_position().monitor == self.OWN

    # -- the stored value -------------------------------------------------------

    def test_a_place_saved_before_the_bar_could_change_monitor_keeps_it_on_its_own(
        self, monkeypatch
    ):
        self._store('{"bar_position": [1.0, 0.0]}')
        overlay = self._overlay(monkeypatch)

        self._take_whole(overlay, ABOVE_MAIN)

        bar = self._absolute(overlay.bar)
        assert bar.topRight() == self._inside(ABOVE_MAIN).topRight()

    def test_a_stored_place_it_cannot_read_leaves_the_placement_automatic(self, monkeypatch):
        self._store('{"bar_position": {"monitor": "beside", "spot": [1.0, 0.0]}}')
        overlay = self._overlay(monkeypatch)

        self._take_whole(overlay, ABOVE_MAIN)

        bar = self._absolute(overlay.bar)
        usable = overlay.desk.usable_area(ABOVE_MAIN)
        assert self._inside(usable).contains(bar), f"bar at {bar}"
        assert bar.bottom() == usable.bottom() - style.Metric.RAIL_GAP

    # -- the export -------------------------------------------------------------

    def test_the_export_is_the_monitor_and_nothing_of_the_chrome(self, monkeypatch):
        overlay = self._overlay(monkeypatch)
        self._take_whole(overlay, ABOVE_MAIN)
        overlay.bar.select_tool("pen")
        untouched = QImage(2560, 1440, QImage.Format.Format_RGB32)
        untouched.fill(BASE_COLOR)

        rendered = overlay.delivery.rendered_image()

        assert rendered.size() == untouched.size()
        assert rendered.convertToFormat(QImage.Format.Format_RGB32) == untouched

        # Dragged across the selection, still none of it.
        _drag_bar(overlay.bar, QPointF(-600, -500))
        assert self._inside(ABOVE_MAIN).contains(self._absolute(overlay.bar))
        rendered = overlay.delivery.rendered_image()
        assert rendered.convertToFormat(QImage.Format.Format_RGB32) == untouched


class TestTheRailsGrip:
    """The dots at its start, which say it can be dragged."""

    def _rail(self):
        # Kept: the rail goes with its window.
        self.overlay = _styled_overlay(QRect(400, 200, 400, 300))
        rail = self.overlay.bar
        rail.layout().activate()
        return rail

    def test_it_is_first_on_the_rail(self):
        rail = self._rail()

        assert rail.layout().itemAt(0).widget() is rail.grip

    def test_a_drag_on_it_moves_the_rail(self):
        rail = self._rail()
        before = rail.pos()
        left = Qt.MouseButton.LeftButton
        start = QPointF(rail.grip.rect().center())
        begun = rail.grip.mapTo(rail.parentWidget(), start)

        _bar_pointer(rail.grip, "press", start, left)
        for step in (0.5, 1.0):
            to = begun + QPointF(-100, 200) * step
            _bar_pointer(rail.grip, "move", rail.grip.mapFrom(rail.parentWidget(), to), left)
        _bar_pointer(rail.grip, "release", start, Qt.MouseButton.NoButton)

        assert rail.pos() == before + QPoint(-100, 200)
        assert not rail.is_dragging

    def test_the_page_leaves_it_to_qt(self):
        rail = self._rail()
        mirror = Mirror(rail)

        node = mirror.describe()

        assert mirror.kept == [rail.grip]
        assert all(child["kind"] != "kept" for child in node["children"])
