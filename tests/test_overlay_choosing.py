"""The chooser row on the overlay."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, QMargins
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import platform
from snipux.design import tokens
from snipux.overlay import OverlayWindow

from overlay_support import (
    STAGGERED,
    STAGGERED_CENTRE,
    STAGGERED_LEFT,
    STAGGERED_RIGHT,
    _FakeWindowProvider,
    _close_stray_toplevel_windows,
    _point_the_os_at,
    make_frame,
    qapp,
)


class TestTheChooserRowFollowsThePointer:
    """The row is placed against one monitor, and which one used to be
    settled when the overlay opened -- so pressing the shortcut while
    working on one screen and then crossing to another to frame something
    left every control back where you started.

    `placement.cursor_pos` is set directly rather than through `QTest.mouseMove`:
    synthesising a *hover* onto a window that is not the OS-active one does
    not reliably deliver on Windows (conftest documents the same gap for
    the cursor-shape tests), and this behaviour is not about event
    plumbing.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    def _overlay(self) -> OverlayWindow:
        frame = make_frame(image_size=(6400, 1440), logical_size=(6400, 1440))
        overlay = OverlayWindow(frame, monitor_geometries=list(STAGGERED))
        overlay.setGeometry(0, 0, 6400, 1440)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    @staticmethod
    def _row(overlay: OverlayWindow) -> QRectF:
        return QRectF(overlay.chooser.row.geometry())

    def _point_at(self, overlay: OverlayWindow, monitor: QRectF) -> None:
        overlay.placement.cursor_pos = QPointF(monitor.center())
        overlay.placement.follow_pointer()

    @pytest.mark.parametrize(
        "monitor", [STAGGERED_LEFT, STAGGERED_CENTRE, STAGGERED_RIGHT]
    )
    def test_the_row_moves_to_the_monitor_under_the_pointer(self, monitor):
        overlay = self._overlay()

        self._point_at(overlay, monitor)

        assert monitor.contains(self._row(overlay)), (
            f"row at {self._row(overlay)} is not on {monitor}"
        )

    def test_it_follows_across_several_monitors_in_turn(self):
        overlay = self._overlay()

        for monitor in (STAGGERED_RIGHT, STAGGERED_LEFT, STAGGERED_CENTRE):
            self._point_at(overlay, monitor)
            assert monitor.contains(self._row(overlay))

    def test_a_move_within_one_monitor_does_not_relayout(self):
        # This runs from every mouse-move event, so it has to be cheap: a
        # row re-laid out on every pixel would repaint across the frozen
        # frame for no visible change.
        overlay = self._overlay()
        self._point_at(overlay, STAGGERED_CENTRE)
        before = self._row(overlay)
        calls = []
        overlay.choosing.sync = lambda: calls.append(1)

        overlay.placement.cursor_pos = QPointF(STAGGERED_CENTRE.center()) + QPointF(40, 30)
        overlay.placement.follow_pointer()

        assert calls == []
        assert self._row(overlay) == before

    def test_the_row_stands_still_once_something_is_selected(self):
        # From here the floating bar is the chrome, and it is anchored to
        # where the drag started on purpose -- chrome that chased the
        # pointer mid-drag would be worse than chrome that stayed put.
        overlay = self._overlay()
        self._point_at(overlay, STAGGERED_LEFT)
        overlay.set_selection(QRect(300, 600, 400, 300))
        calls = []
        overlay.choosing.sync = lambda: calls.append(1)

        self._point_at(overlay, STAGGERED_RIGHT)

        assert calls == []

    def test_nothing_happens_before_the_pointer_has_ever_moved(self):
        # `placement.cursor_pos` is None until the first real move, and the opening
        # placement is `placement.active_monitor`'s own job.
        overlay = self._overlay()
        calls = []
        overlay.choosing.sync = lambda: calls.append(1)

        overlay.placement.follow_pointer()

        assert calls == []

    def test_the_active_screen_prefers_the_tracked_pointer(self):
        # Not `QCursor.pos()`: this file refuses global cursor state so a
        # test never has to drive a system-wide pointer.
        overlay = self._overlay()
        overlay.placement.cursor_pos = QPointF(STAGGERED_RIGHT.center())

        assert overlay.placement.active_monitor() == STAGGERED_RIGHT

    def test_before_any_move_it_is_the_monitor_the_os_has_the_pointer_on(
        self, monkeypatch
    ):
        _point_the_os_at(monkeypatch, STAGGERED_RIGHT)

        assert self._overlay().placement.active_monitor() == STAGGERED_RIGHT

    def test_a_pointer_on_no_monitor_this_window_covers_gets_one_it_does(
        self, monkeypatch
    ):
        # A `QScreen` lookup answered with that screen's own geometry even
        # when this window does not cover it -- on Wayland, where it covers
        # only the interactive monitor -- so the row was placed off the
        # window. Here the pointer is in the gap above the left monitor;
        # the offscreen primary is not one of these monitors, so the first
        # listed is the answer.
        _point_the_os_at(monkeypatch, QRectF(290, 10, 20, 20))

        assert self._overlay().placement.active_monitor() == STAGGERED_CENTRE


class TestCaptureChooser:
    """The pre-snip chooser, per docs/design/handoff-chooser.md.

    Two phases and the transitions between them; the widget's own painting
    is the prototype's business, not these tests'.
    """

    def _overlay(self, size=(1200, 800)):
        # Clamped to the screen this process actually has. `desk._reserved_margins`
        # resolves a monitor through `QGuiApplication.screenAt()`, so a
        # synthetic desktop bigger than the real (offscreen) screen puts
        # its own centre off-screen, that lookup misses, and the overlay
        # silently reserves nothing -- which is indistinguishable here from
        # the bug these tests exist to catch. The offscreen screen shrinks
        # as the scale factor rises, so leaving this unclamped pins the
        # class to a scale factor of 1.0.
        available = QGuiApplication.primaryScreen().geometry()
        size = (min(size[0], available.width()), min(size[1], available.height()))
        frame = make_frame(image_size=size, logical_size=size)
        # With a provider that can answer, Window is a mode this session
        # actually has. Without one the overlay refuses it and puts every
        # surface back to Region -- correct, and not what this class is
        # asking about.
        overlay = OverlayWindow(
            frame, geometry_provider=_FakeWindowProvider(QRectF(0, 0, 100, 100))
        )
        overlay.setGeometry(0, 0, *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    def test_it_starts_in_choosing_with_the_row_up(self):
        overlay = self._overlay()

        assert overlay.chooser.phase == "choosing"
        assert overlay.chooser.row.isVisibleTo(overlay)

    def test_picking_a_mode_leaves_the_row_up(self):
        # #66: picking a mode does not arm it. The row stays until the user
        # drags or clicks a window, and Window's preview works beneath it.
        overlay = self._overlay()

        overlay.chooser.set_mode("Window")

        assert overlay.chooser.phase == "choosing"
        assert overlay.chooser.row.isVisibleTo(overlay)
        assert not overlay.chooser.tab.isVisibleTo(overlay)

    def test_the_armed_mode_reaches_the_overlay(self):
        overlay = self._overlay()

        overlay.chooser.set_mode("Window")

        assert overlay.picking.mode == "Window"

    def test_full_screen_fires_instead_of_arming(self):
        # It has nothing left to aim at, so choosing it *is* the capture --
        # tokens.IMMEDIATE_MODES carries that rather than a name check.
        overlay = self._overlay()
        fired = []
        overlay.chooser.fireImmediately.connect(fired.append)

        overlay.chooser.set_mode("Full screen")

        assert fired == ["Full screen"]
        # It takes the monitor on the pick, and a selection folds the row.
        assert overlay.chooser.phase == "collapsed"

    def test_the_tab_reopens_the_row_with_selections_intact(self):
        overlay = self._overlay()
        overlay.chooser.set_after("review")
        overlay.chooser.set_mode("Window", announce=False)
        overlay.set_selection(QRect(100, 200, 300, 200))
        assert overlay.chooser.phase == "collapsed"

        overlay.chooser.reopen()

        assert overlay.chooser.phase == "choosing"
        assert overlay.chooser.row.isVisibleTo(overlay)
        assert overlay.chooser.mode == "Window"
        assert overlay.chooser.after == "review"

    @pytest.mark.parametrize("key,mode", list(tokens.MODE_KEYS.items()))
    def test_each_shortcut_selects_its_mode(self, key, mode, monkeypatch):
        monkeypatch.setattr(platform.current, "follows_scrolling", lambda: True)
        overlay = self._overlay()
        # `Tab` is greyed, and its key correspondingly inert, without a
        # browser -- seeded so this test stays about the key map rather
        # than that rule, which test_chooser.py covers on its own. Active
        # window likewise.
        overlay.chooser.set_browser_available(True)
        overlay.chooser.set_active_window_available(True)
        fired = []
        overlay.chooser.fireImmediately.connect(fired.append)

        overlay.chooser.handle_key(ord(key), key)

        assert overlay.chooser.mode == mode

    def test_space_reopens_from_the_tab(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(100, 200, 300, 200))
        assert overlay.chooser.phase == "collapsed"

        QTest.keyClick(overlay, Qt.Key.Key_Space)

        assert overlay.chooser.phase == "choosing"

    def test_escape_with_no_menu_open_cancels_the_snip(self):
        overlay = self._overlay()
        cancelled = []
        overlay.chooser.cancelled.connect(lambda: cancelled.append(True))

        overlay.chooser.handle_key(Qt.Key.Key_Escape, "")

        assert cancelled == [True]

    def test_a_key_that_is_not_the_choosers_is_declined(self):
        # It gets first refusal, not the whole keyboard.
        overlay = self._overlay()

        assert overlay.chooser.handle_key(Qt.Key.Key_Z, "z") is False

    def test_it_folds_to_its_tab_once_there_is_a_selection(self):
        # #66: the tab stays up beside the bar, carrying the mode, the
        # destination and Hide sensitive through the change of stage.
        overlay = self._overlay()

        overlay.set_selection(QRect(100, 100, 300, 200))

        assert not overlay.chooser.row.isVisibleTo(overlay)
        assert overlay.chooser.tab.isVisibleTo(overlay)
        assert overlay.bar.isVisibleTo(overlay)

    def test_the_bars_chip_is_seeded_from_it(self):
        # One piece of state, two surfaces -- do not duplicate it.
        overlay = self._overlay()

        overlay.chooser.set_mode("Window")

        assert overlay.bar._chip._text_label.text() == "Window"

    def test_seeding_back_from_the_bar_does_not_rearm(self):
        # Arming on the way back would re-emit into the handler that sent
        # it, which is an infinite loop rather than a design.
        overlay = self._overlay()
        overlay.chooser.reopen()

        overlay.chooser.set_mode("Window", announce=False)

        assert overlay.chooser.mode == "Window"
        assert overlay.chooser.phase == "choosing"

    def test_the_row_hangs_from_the_active_monitors_top_edge(self):
        # Never the virtual desktop: on a staggered multi-monitor setup its
        # centre is a gap between screens.
        overlay = self._overlay()

        row = overlay.chooser.row.geometry()
        screen = overlay.placement.active_monitor()
        assert row.top() == round(screen.y() - overlay.geometry().top())
        assert abs(row.center().x() - (screen.center().x() - overlay.geometry().left())) <= 2

    def test_the_row_clears_whatever_the_desktop_reserves_up_there(
        self, monkeypatch
    ):
        # GNOME paints its top bar over an always-on-top window, so a row
        # hung flush against that edge is behind it -- 32px of the 42px row
        # on the measured desktop, and all 22px of the tab.
        monkeypatch.setattr(
            platform.current,
            "reserved_margins",
            lambda screen: QMargins(0, 32, 0, 0),
        )
        overlay = self._overlay()

        screen = overlay.placement.active_monitor()
        top = round(screen.y() - overlay.geometry().top())
        assert overlay.chooser.row.geometry().top() == top + 32

    def test_the_tab_clears_it_too(self, monkeypatch):
        monkeypatch.setattr(
            platform.current,
            "reserved_margins",
            lambda screen: QMargins(0, 32, 0, 0),
        )
        overlay = self._overlay()

        overlay.set_selection(QRect(100, 200, 300, 200))

        screen = overlay.placement.active_monitor()
        top = round(screen.y() - overlay.geometry().top())
        assert overlay.chooser.tab.geometry().top() == top + 32

    def test_the_close_button_clears_it_as_well(self, monkeypatch):
        # Same corner, same bar: a close button under it cannot be clicked,
        # and it is the only visible way to cancel a snip.
        overlay = self._overlay()
        flush = overlay.notices.close_button.geometry().top()
        monkeypatch.setattr(
            platform.current,
            "reserved_margins",
            lambda screen: QMargins(0, 32, 0, 0),
        )
        overlay.desk._reserved.clear()

        overlay.notices.place_close_button()

        assert overlay.notices.close_button.geometry().top() == flush + 32

    def test_the_delay_defaults_to_none_and_is_selectable(self):
        overlay = self._overlay()
        assert overlay.chooser.delay == tokens.DELAY_DEFAULT

        overlay.chooser.set_delay("5s")

        assert overlay.chooser.delay == "5s"


class TestTheChooserTakesItsOwnClicks:
    """SNX-108: a press on the chooser must never reach the overlay.

    Everything above drives the chooser through `set_mode`/`reopen`, and
    that is exactly the seam this bug lived in: the state machine was right
    and no click could get to it. A widget that leaves a press unaccepted
    hands it to its parent -- the overlay -- which reads a press with no
    selection as the start of a region drag, so clicking `Region` armed a
    region capture and dropped the user into the overlay with the chooser
    gone. These press the widgets themselves.
    """

    def _overlay(self, size=(1200, 800)):
        frame = make_frame(image_size=size, logical_size=size)
        # A provider that can answer, so the Window mode these tests pick
        # really arms rather than falling back to Region.
        overlay = OverlayWindow(
            frame, geometry_provider=_FakeWindowProvider(QRectF(0, 0, 100, 100))
        )
        overlay.setGeometry(0, 0, *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    @staticmethod
    def _centre(widget):
        return QPoint(widget.width() // 2, widget.height() // 2)

    def _press(self, widget):
        QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=self._centre(widget))

    def _click(self, widget):
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=self._centre(widget))

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        # An open menu is a popup, which takes every mouse event in the
        # process until it closes.
        _close_stray_toplevel_windows()
        yield
        _close_stray_toplevel_windows()

    @pytest.mark.parametrize(
        "control", ["stills", "record", "mode_chip", "destination", "hide_flag", "delay_flag"]
    )
    def test_a_press_on_a_control_starts_no_capture(self, control):
        overlay = self._overlay()

        self._press(getattr(overlay.chooser.row, control))

        # A selection at all -- even the empty one a drag opens with -- is
        # what folds the row and puts the floating bar up.
        assert overlay.selection.rect is None
        assert overlay.chooser.row.isVisibleTo(overlay)

    def test_a_press_on_the_row_itself_starts_no_capture(self):
        # The gaps between the controls and the wells' padding are the row's
        # own background, and a press that lands there is still a press on
        # the chooser.
        overlay = self._overlay()

        self._press(overlay.chooser.row)
        self._press(overlay.chooser.row.kind_well)

        assert overlay.selection.rect is None
        assert overlay.chooser.row.isVisibleTo(overlay)

    def test_a_press_on_the_tab_starts_no_new_capture(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(100, 200, 300, 200))

        self._press(overlay.chooser.tab)

        assert overlay.selection.rect == QRect(100, 200, 300, 200)
        assert overlay.chooser.tab.isVisibleTo(overlay)

    def test_clicking_the_mode_chip_opens_its_menu(self):
        overlay = self._overlay()

        self._click(overlay.chooser.row.mode_chip)

        assert overlay.chooser._menu is not None

    def test_clicking_through_to_a_row_picks_that_mode(self):
        # The whole gesture the video showed failing: click the control,
        # then click a row in the menu it opened. Window, which this class's
        # overlay has a provider for -- without one it would fall back to
        # Region and prove nothing about the click that got there.
        overlay = self._overlay()

        self._click(overlay.chooser.row.mode_chip)
        self._click(overlay.chooser._menu._rows["Window"])

        assert overlay.chooser.mode == "Window"
        assert overlay.chooser.phase == "choosing"
        assert overlay.picking.mode == "Window"
        assert overlay.picking.window_armed

    def test_clicking_the_tab_reopens_the_row(self):
        overlay = self._overlay()
        overlay.set_selection(QRect(100, 200, 300, 200))

        self._click(overlay.chooser.tab)

        assert overlay.chooser.phase == "choosing"

    def test_sliding_off_a_control_before_releasing_is_not_a_click(self):
        # Consuming the press makes this widget Qt's implicit mouse
        # grabber, so the release comes back here wherever it happens.
        # Pressing a control and sliding away from it means "no".
        overlay = self._overlay()
        chip = overlay.chooser.row.mode_chip

        self._press(chip)
        QTest.mouseRelease(chip, Qt.MouseButton.LeftButton, pos=QPoint(-200, 400))

        assert overlay.chooser._menu is None

    def test_sliding_off_a_menu_row_before_releasing_picks_nothing(self):
        overlay = self._overlay()
        self._click(overlay.chooser.row.mode_chip)
        row = overlay.chooser._menu._rows["Window"]

        QTest.mousePress(row, Qt.MouseButton.LeftButton, pos=self._centre(row))
        QTest.mouseRelease(row, Qt.MouseButton.LeftButton, pos=QPoint(-200, 400))

        assert overlay.chooser.mode == "Region"
        assert overlay.chooser.phase == "choosing"
        assert overlay.picking.mode == "Region"

    def test_double_clicking_a_control_starts_no_capture(self):
        # Qt sends a second press as a `MouseButtonDblClick`, and a widget
        # that ignores that gets the press-propagating default back --
        # which is the same leak by another event type. Clicking twice
        # because nothing seemed to happen is exactly how the bug was hit.
        overlay = self._overlay()
        chip = overlay.chooser.row.mode_chip

        QTest.mouseDClick(chip, Qt.MouseButton.LeftButton, pos=self._centre(chip))

        assert overlay.selection.rect is None
        assert overlay.chooser.row.isVisibleTo(overlay)


class TestTheChooserFoldsToATabOnceSomethingIsSelected:
    """#66: the row stays up until a selection exists, then folds to a 22px
    tab on the same edge. The tab or Space opens the row again over the
    selection, with everything as it was.
    """

    @pytest.fixture(autouse=True)
    def _clean_slate(self):
        _close_stray_toplevel_windows()

    WINDOW = QRectF(400, 300, 200, 200)

    def _overlay(self, size=(1200, 800), **kwargs):
        frame = make_frame(image_size=size, logical_size=size)
        kwargs.setdefault("geometry_provider", _FakeWindowProvider(self.WINDOW))
        overlay = OverlayWindow(frame, **kwargs)
        overlay.setGeometry(0, 0, *size)
        overlay.show()
        QTest.qWaitForWindowExposed(overlay)
        return overlay

    @staticmethod
    def _drag(overlay, start=QPoint(700, 300), end=QPoint(1000, 600)):
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        QTest.mouseMove(overlay, end)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)

    @staticmethod
    def _click(widget):
        QTest.mouseClick(
            widget, Qt.MouseButton.LeftButton,
            pos=QPoint(widget.width() // 2, widget.height() // 2),
        )

    @staticmethod
    def _showing(overlay):
        chooser = overlay.chooser
        return {
            name: getattr(chooser, name).isVisibleTo(overlay)
            for name in ("row", "hint", "tab")
        }

    def test_the_row_and_its_pill_are_up_while_nothing_is_selected(self):
        overlay = self._overlay()

        assert self._showing(overlay) == {"row": True, "hint": True, "tab": False}

    def test_a_drag_folds_the_row_to_its_tab(self):
        overlay = self._overlay()

        self._drag(overlay)

        assert overlay.chooser.phase == "collapsed"
        assert self._showing(overlay) == {"row": False, "hint": False, "tab": True}

    def test_the_tab_hangs_from_the_rows_own_edge(self):
        overlay = self._overlay()
        row = overlay.chooser.row.geometry()

        overlay.set_selection(QRect(700, 300, 300, 300))

        tab = overlay.chooser.tab.geometry()
        assert tab.top() == row.top()
        assert abs(tab.center().x() - row.center().x()) <= 1

    def test_hovering_a_window_is_not_a_selection(self):
        # Nothing is chosen until the click, so the row stays up through the
        # preview even though the preview is drawn as a selection.
        overlay = self._overlay()
        overlay.chooser.set_mode("Window")

        point = self.WINDOW.center()
        QApplication.sendEvent(
            overlay,
            QMouseEvent(
                QEvent.Type.MouseMove, point, point,
                Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            ),
        )

        assert overlay.selection.rect is not None
        assert overlay.chooser.phase == "choosing"
        assert self._showing(overlay)["row"]

    def test_clicking_the_window_folds_it(self):
        overlay = self._overlay()
        overlay.chooser.set_mode("Window")

        QTest.mouseClick(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            self.WINDOW.center().toPoint(),
        )

        assert overlay.selection.rect == self.WINDOW.toRect()
        assert overlay.chooser.phase == "collapsed"

    def test_the_tab_reopens_the_row_over_the_selection_it_leaves_alone(self):
        overlay = self._overlay()
        self._drag(overlay)
        selection = overlay.selection.rect

        self._click(overlay.chooser.tab)

        assert overlay.chooser.phase == "choosing"
        assert self._showing(overlay)["row"]
        assert overlay.selection.rect == selection
        assert overlay.bar.isVisible()

    def test_space_reopens_it_and_folds_it_again(self):
        overlay = self._overlay()
        self._drag(overlay)
        selection = overlay.selection.rect

        QTest.keyClick(overlay, Qt.Key.Key_Space)
        assert overlay.chooser.phase == "choosing"

        QTest.keyClick(overlay, Qt.Key.Key_Space)
        assert overlay.chooser.phase == "collapsed"
        assert overlay.selection.rect == selection

    def test_escape_folds_a_reopened_row_before_anything_else(self):
        overlay = self._overlay()
        self._drag(overlay)
        selection = overlay.selection.rect
        QTest.keyClick(overlay, Qt.Key.Key_Space)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.chooser.phase == "collapsed"
        assert overlay.selection.rect == selection
        assert overlay.isVisible()

    def test_a_press_on_the_frame_folds_a_reopened_row(self):
        overlay = self._overlay()
        self._drag(overlay)
        QTest.keyClick(overlay, Qt.Key.Key_Space)

        QTest.mousePress(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(150, 600)
        )

        assert overlay.chooser.phase == "collapsed"
        QTest.mouseRelease(
            overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(150, 600)
        )

    def test_the_reopened_row_can_change_what_the_bar_does(self):
        overlay = self._overlay()
        self._drag(overlay)
        QTest.keyClick(overlay, Qt.Key.Key_Space)
        assert overlay.bar.destination() == "Copy"  # edit, the default

        self._click(overlay.chooser.row.destination)

        assert overlay.chooser.after == "save"
        assert overlay.bar.destination() == "Save"

    def test_clearing_the_selection_brings_the_row_back(self):
        overlay = self._overlay()
        self._drag(overlay)

        QTest.keyClick(overlay, Qt.Key.Key_Escape)

        assert overlay.selection.rect is None
        assert overlay.chooser.phase == "choosing"
        assert self._showing(overlay)["row"]

    def test_it_is_out_of_the_way_while_a_recording_is_armed(self):
        # app holds that state; a mode picked from a reopened row would
        # pull the region out from under it.
        overlay = self._overlay(on_recording_requested=lambda rect, delay, after: None)
        overlay.chooser.set_kind("record")

        self._drag(overlay)

        assert overlay.recording.armed
        assert self._showing(overlay) == {"row": False, "hint": False, "tab": False}
