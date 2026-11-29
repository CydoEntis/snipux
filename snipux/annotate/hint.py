"""The strip by the bar that names the tool in hand, and what it does."""

from __future__ import annotations

from collections.abc import Callable

from ..design import tokens
from ..popovers import StylePopover
from ..toolbar import FloatingBar, ToolHintStrip
from .canvas import InkCanvas


class ToolHint:
    """Shown while the style popover is closed, so there is never an active
    tool the user cannot identify.

    Hovering a control names it here and not in Qt's tooltip
    (`FloatingBar.eventFilter`): the strip is already on screen and already
    says exactly this. `floor` is the lowest it may reach, in the canvas's
    coordinates.
    """

    def __init__(
        self,
        canvas: InkCanvas,
        bar: FloatingBar,
        popover: StylePopover,
        *,
        floor: Callable[[], float],
    ):
        self._canvas = canvas
        self._bar = bar
        self._popover = popover
        self._floor = floor
        self.strip = ToolHintStrip(canvas)
        self.strip.hide()

    def _has_room(self) -> bool:
        # On whether we are editing, not on whether the bar is mapped:
        # `isVisible()` is false for a window that has not been shown yet,
        # which would leave the strip down in every test and on the first
        # paint of a window opened programmatically.
        return self._canvas.is_annotating() and self._popover.isHidden()

    def preview_tool(self, tool: str) -> None:
        """Name the tool under the cursor, without arming it.

        Reverts to the active tool on leave, so hovering is purely a read of
        what a button would do. Not while the style popover is open, which
        the strip would land on.
        """
        if self._has_room() and tool in tokens.TOOL_HINTS:
            self.strip.set_tool(tool, hovered=True)
            self._show_above()

    def preview_control(self, text: str) -> None:
        """Say what the control under the cursor does, as for a tool."""
        if self._has_room() and text:
            self.strip.set_description(text)
            self._show_above()

    def _show_above(self) -> None:
        self.strip.show()
        self.strip.raise_()
        size, bar = self.strip.sizeHint(), self._bar.geometry()
        top = bar.top() - tokens.Metric.TRAY_OFFSET_Y - size.height()
        self.strip.setGeometry(
            round(bar.center().x() - size.width() / 2), round(max(0, top)),
            size.width(), size.height(),
        )

    def sync(self) -> None:
        """Name the active tool by the bar while editing."""
        tool, strip = self._bar.active_tool, self.strip
        if not (tool and self._has_room()):
            strip.hide()
            return
        # Told the tool each time, so it never names whichever it showed last.
        strip.set_tool(tool)
        size, bar = strip.sizeHint(), self._bar.geometry()
        strip.setGeometry(
            round(bar.center().x() - size.width() / 2),
            bar.bottom() + tokens.Metric.TRAY_OFFSET_Y,
            size.width(),
            size.height(),
        )
        # Below the bar would fall off the canvas floor here -- the bar
        # already sits 18px from it -- so it goes above instead.
        if strip.geometry().bottom() > self._floor():
            strip.move(strip.x(), bar.top() - tokens.Metric.TRAY_OFFSET_Y - size.height())
        strip.show()
        strip.raise_()
