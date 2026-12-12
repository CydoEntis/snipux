"""The options of the tool in hand, in a panel attached to the rail.

Not one of the rail's menus: it stays out while marks are drawn, beside
whichever family's row or menu is open, until the tool in hand is clicked
again (or C is pressed). Picking another tool brings it back with that tool's
options.
"""

from __future__ import annotations

import shiboken6
from PySide6.QtCore import QEvent, QRect, QRectF

from snipux.annotaterail import PALETTE, options_for
from snipux.config.colour import load_recent_colours
from snipux.overlay.optionpicks import OptionPicks
from snipux.overlay.part import OverlayPart
from snipux.popovers.options import ToolPopup
from snipux.rail import shadow, style

_FOLLOWED = (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide)


class ToolOptions(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        # Its shadow is a widget of its own, as the rail's is: the graphics
        # effect is how the chrome fades while a tool works under it.
        self.panel = ToolPopup(window, PALETTE, own_shadow=False)
        self.panel.dress(style.colour("bar"), style.colour("ring"), style.Metric.BAR_RADIUS)
        shadow.cast(self.panel, style.Metric.BAR_RADIUS)
        self.panel.resized.connect(self.place)
        self.picks = OptionPicks(window, self.panel)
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
        return not self.panel.isHidden()

    # -- what it shows -------------------------------------------------------

    def sync(self) -> None:
        """Show the options of the selected mark or the tool in hand, or
        nothing where there are none or the rail is not up."""
        window = self.window
        markpick = window.markpick
        tool = window.bar.active_tool
        if tool != self._tool:
            self._tool, self.put_away = tool, False
        state = options_for(
            markpick.style_tool(), markpick.style(), load_recent_colours(),
            of_mark=markpick.selected is not None,
        )
        self.panel.set_state(state)
        if state.is_empty or self.put_away or window.bar.isHidden():
            self.panel.hide()
            return
        if self.panel.isHidden():
            self.panel.show()
        self.panel.raise_()
        self.place()

    def on_tool_picked(self, tool: str) -> None:
        """A click on a tool's button, before it is armed: the tool in hand
        clicked again puts its options away, or brings them back."""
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

    # -- where it goes -------------------------------------------------------

    def place(self) -> None:
        """Beside the rail, on the side away from the selection where there
        is room, its caret on the tool; and an open menu out of its way."""
        if self.panel.isHidden():
            return
        bar = self.window.bar
        rail = bar.geometry()
        self.panel.place(self._button(), rail, self._bounds(), self._side(rail))
        self.make_room(self.window.popups.current)

    def _on_menu_changed(self) -> None:
        self.make_room(self.window.popups.current)

    def make_room(self, menu) -> None:
        """Move `menu`, open off the rail on the panel's side, out past it:
        the two stack rather than overlap."""
        panel = self.panel
        if menu is None or panel.isHidden() or not self.window.menus.is_rails(menu):
            return
        if not menu.geometry().intersects(panel.geometry()):
            return
        gap = style.Metric.MENU_GAP
        if panel.side == "up":
            menu.move(menu.x(), panel.y() - gap - menu.height())
        else:
            menu.move(menu.x(), panel.geometry().bottom() + 1 + gap)

    def _side(self, rail: QRect) -> str:
        """Away from the selection -- where menus do not open -- unless the
        monitor has no room there for it."""
        bounds = self._bounds()
        margin = style.Metric.EDGE_MARGIN
        height = self.panel.height()
        room_up = rail.top() - height - margin >= bounds.top()
        room_down = rail.bottom() + height + margin <= bounds.bottom()
        if self.window.bar.side == "above":
            return "up" if room_up or not room_down else "down"
        return "down" if room_down or not room_up else "up"

    def _button(self) -> QRect:
        bar = self.window.bar
        button = bar.button_for_tool(self.window.markpick.style_tool())
        if button is None:
            return bar.geometry()
        return QRect(button.mapTo(self.window, button.rect().topLeft()), button.size())

    def _bounds(self) -> QRectF:
        """The usable area of the monitor the rail is on, window-local: it
        can be dragged to another than the selection's."""
        desk = self.window.desk
        rail = desk.to_absolute(QRectF(self.window.bar.geometry()).center())
        return desk.to_local_rect(desk.usable_area(desk.monitor_at(rail)))

    def eventFilter(self, watched, event) -> bool:
        # The rail moves with the selection and when it is dragged, and
        # comes and goes with it: the panel is part of it.
        if event.type() not in _FOLLOWED or watched is not self._rail:
            return False
        if event.type() == QEvent.Type.Hide:
            # Also the last thing the rail does as the window goes, when
            # there may be no panel or window left to ask anything of.
            if shiboken6.isValid(self.panel):
                self.panel.hide()
        elif event.type() == QEvent.Type.Show:
            self.sync()
        else:
            self.place()
        return False
