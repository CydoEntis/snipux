"""The strip by the bar that names the tool in hand, and what it does."""

from __future__ import annotations

from ..design import tokens
from ..popovers import StylePopover
from ..toolbar import FloatingBar, ToolHintStrip
from .canvas import InkCanvas


class ToolHint:
    """Shown while the style popover is closed, so there is never an active
    tool the user cannot identify.

    Hovering a control names it here and not in Qt's tooltip
    (`FloatingBar.eventFilter`): the strip is already on screen and already
    says exactly this.
    """

    def __init__(self, canvas: InkCanvas, bar: FloatingBar, popover: StylePopover):
        self._canvas = canvas
        self._bar = bar
        self._popover = popover
        self.strip = ToolHintStrip(canvas)
        self.strip.hide()

    def _has_room(self) -> bool:
        # On whether we are editing, not on whether the bar is mapped:
        # `isVisible()` is false for a window that has not been shown yet,
        # which would leave the strip down in every test and on the first
        # paint of a window opened programmatically.
        # `isHidden`, so a bar its window has put away takes the strip too.
        return (
            self._canvas.is_annotating() and not self._bar.isHidden()
            and self._popover.isHidden()
        )

    def preview_tool(self, tool: str) -> None:
        """Name the tool under the cursor, without arming it.

        Reverts to the active tool on leave, so hovering is purely a read of
        what a button would do. Not while the style popover is open, which
        the strip would land on.
        """
        if self._has_room() and tool in tokens.TOOL_HINTS:
            self.strip.set_tool(tool, hovered=True)
            self._show()

    def preview_control(self, text: str) -> None:
        """Say what the control under the cursor does, as for a tool."""
        if self._has_room() and text:
            self.strip.set_description(text)
            self._show()

    def _show(self) -> None:
        """Under the bar."""
        size, bar = self.strip.sizeHint(), self._bar.geometry()
        self.strip.setGeometry(
            round(bar.center().x() - size.width() / 2),
            bar.bottom() + tokens.Metric.TRAY_OFFSET_Y,
            size.width(),
            size.height(),
        )
        self.strip.show()
        self.strip.raise_()

    @property
    def bottom(self) -> int:
        """The lowest it reaches, shown or not."""
        return (
            self._bar.geometry().bottom() + tokens.Metric.TRAY_OFFSET_Y
            + self.strip.sizeHint().height()
        )

    def sync(self) -> None:
        """Name the active tool by the bar while editing."""
        tool = self._bar.active_tool
        if not (tool and self._has_room()):
            self.strip.hide()
            return
        # Told the tool each time, so it never names whichever it showed last.
        self.strip.set_tool(tool)
        self._show()
