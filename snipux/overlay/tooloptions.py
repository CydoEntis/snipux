"""The drawer of the tool in hand's options, out from behind the rail.

Not one of the rail's menus: it stays out while marks are drawn, until the
tool in hand is clicked again (or C is pressed). Picking another tool
changes what is in it, where it is.
"""

from __future__ import annotations

import shiboken6
from PySide6.QtCore import QEvent, QRect, QRectF

from snipux import markedit
from snipux.annotaterail import Context, groups_for
from snipux.config.colour import load_recent_colours
from snipux.overlay.drawerpicks import DrawerPicks
from snipux.overlay.part import OverlayPart
from snipux.rail import shadow, style
from snipux.tooldrawer import HEIGHT, TUCK, ColourPicker, Drawer

_FOLLOWED = (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide)
_RECENT_SHOWN = 6


class ToolOptions(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        self.drawer = Drawer(window)
        # Its shadow is a widget of its own, as the rail's is: the graphics
        # effect is how the chrome fades while a tool works under it.
        shadow.cast(self.drawer, style.Metric.BAR_RADIUS)
        self.picker = ColourPicker(window)
        self.picks = DrawerPicks(window, self)
        window.popups.changed.connect(self._on_menu_changed)
        # Put away by a click on the tool in hand, until another is picked.
        self.put_away = False
        self._tool: str | None = None
        # Kept, not looked up: the rail's last events come while the window
        # is being taken apart.
        self._rail = window.bar
        self._rail.installEventFilter(self)

    @property
    def is_open(self) -> bool:
        return self.drawer.slide.is_open

    # -- what it shows -------------------------------------------------------

    def sync(self) -> None:
        """Show the options of the tool in hand, or close where it has none
        or the rail is not up."""
        window = self.window
        tool = window.bar.active_tool
        if tool != self._tool:
            self._tool, self.put_away = tool, False
        groups = groups_for(self.shown_tool(), window.markpick.style(), self._context())
        if groups:
            self.drawer.show_groups(groups)
        self._sync_picker()
        if not groups or self.put_away or window.bar.isHidden():
            self.close()
            return
        self.place()
        self.drawer.stackUnder(window.bar)
        self.drawer.slide.open()

    def shown_tool(self) -> str | None:
        """Text while a label is typed; else the tool in hand."""
        if self.window.ink.text_editor.draft is not None:
            return "text"
        return self.window.bar.active_tool

    def _context(self) -> Context:
        window = self.window
        mark = window.markpick.selected
        extras = window.bar.extras
        return Context(
            recent=self.recent(),
            hide_sensitive=extras.hide_sensitive,
            sensitive_unavailable=extras.hide_sensitive_unavailable,
            has_marks=bool(window.ink.marks),
            mark_tool=None if mark is None else markedit.tool_of(mark),
        )

    def recent(self) -> tuple[str, ...]:
        return tuple(load_recent_colours())[:_RECENT_SHOWN]

    def close(self) -> None:
        if self.window.popups.current is self.picker:
            self.window.popups.close(animate=False)
        self.drawer.slide.close()

    def on_tool_picked(self, tool: str) -> None:
        """A click on a tool's button, before it is armed: the tool in hand
        clicked again puts the drawer away, or brings it back."""
        if tool == self.window.bar.active_tool:
            self.put_away = self.is_open
        else:
            self.put_away = False

    def toggle(self) -> None:
        if self.is_open:
            self.put_away = True
        elif self.put_away:
            self.put_away = False
        self.sync()

    # -- the colour picker ---------------------------------------------------

    def toggle_picker(self) -> None:
        popups = self.window.popups
        chip = self.drawer.chip
        if popups.current is self.picker or chip is None:
            popups.close()
            return
        self.picker.show_colour(self.window.markpick.style().colour, self.recent())
        # The monitor's, not the window's: the overlay spans every monitor.
        area = self._bounds().toAlignedRect()
        popups.open(self.picker, chip.button, side=self.drawer.side, align="left", area=area)
        anchor = chip.button.mapTo(self.window, chip.button.rect().center())
        self.picker.caret_x = anchor.x() - self.picker.x()
        chip.set_open(True)

    def _sync_picker(self) -> None:
        if self.window.popups.current is self.picker:
            self.picker.show_colour(self.window.markpick.style().colour, self.recent())

    def _on_menu_changed(self) -> None:
        chip = self.drawer.chip
        if chip is not None:
            chip.set_open(self.window.popups.current is self.picker)
        self.make_room(self.window.popups.current)

    # -- where it goes -------------------------------------------------------

    def place(self) -> None:
        """Beside the rail, on the side away from the selection where there
        is room; and an open menu out of its way."""
        bar = self.window.bar.geometry()
        self.drawer.place(bar, self._bounds(), self._side(bar))
        self.make_room(self.window.popups.current)

    def make_room(self, menu) -> None:
        """Move `menu`, open off the rail on the drawer's side, out past it:
        the two stack rather than overlap."""
        drawer = self.drawer
        if menu is None or menu is self.picker or not self.is_open:
            return
        if not self.window.menus.is_rails(menu) or not menu.geometry().intersects(drawer.geometry()):
            return
        gap = style.Metric.MENU_GAP
        if drawer.side == "up":
            menu.move(menu.x(), drawer.y() - gap - menu.height())
        else:
            menu.move(menu.x(), drawer.y() + HEIGHT + gap)

    def _side(self, rail: QRect) -> str:
        """Away from the selection -- where menus do not open -- unless the
        monitor has no room there for it."""
        bounds = self._bounds()
        reach = HEIGHT - TUCK + style.Metric.EDGE_MARGIN
        room_up = rail.top() - reach >= bounds.top()
        room_down = rail.bottom() + reach <= bounds.bottom()
        if self.window.bar.side == "above":
            return "up" if room_up or not room_down else "down"
        return "down" if room_down or not room_up else "up"

    def _bounds(self) -> QRectF:
        """The usable area of the monitor the rail is on, window-local: it
        can be dragged to another than the selection's."""
        desk = self.window.desk
        rail = desk.to_absolute(QRectF(self.window.bar.geometry()).center())
        return desk.to_local_rect(desk.usable_area(desk.monitor_at(rail)))

    def eventFilter(self, watched, event) -> bool:
        # The rail moves with the selection and when it is dragged, and
        # comes and goes with it: the drawer is part of it.
        if event.type() not in _FOLLOWED or watched is not self._rail:
            return False
        if event.type() == QEvent.Type.Hide:
            # Also the last thing the rail does as the window goes, when
            # there may be no drawer or window left to ask anything of.
            if shiboken6.isValid(self.drawer):
                self.drawer.slide.close()
                self.drawer.hide()
        elif event.type() == QEvent.Type.Show:
            self.sync()
        elif self.is_open:
            self.place()
        return False
