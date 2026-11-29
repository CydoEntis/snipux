"""The strip under the bar naming the tool in hand, so there is never one
with nothing on screen identifying it."""

from __future__ import annotations

from snipux import design
from snipux.overlay.part import OverlayPart
from snipux.toolbar import ToolHintStrip


class ToolHint(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        self.strip = ToolHintStrip(window)
        self.strip.hide()

    def _show(self) -> None:
        self.strip.show()
        self.strip.raise_()
        self._place()

    def preview_tool(self, tool: str) -> None:
        """Name the tool under the cursor without arming it. Not while something
        hangs open off the bar: the strip gives way to it.
        """
        if (
            not self.window.isVisible()
            or tool not in design.tokens.TOOL_HINTS
            or self.window.menus.is_open()
        ):
            return
        self.strip.set_tool(tool, hovered=True)
        self._show()

    def preview_control(self, text: str) -> None:
        """Say what the control under the cursor does, on the same terms."""
        if not self.window.isVisible() or not text or self.window.menus.is_open():
            return
        self.strip.set_description(text)
        self._show()

    def sync(self) -> None:
        """Name the tool in hand under the bar while the bar is up and nothing
        hangs open off it. Where a menu opens on the strip's side of the bar, the
        strip would sit on its first row and take the click meant for it.
        """
        window = self.window
        tool = window.bar.active_tool
        if not (window.bar.isVisible() and tool) or window.menus.is_open():
            self.strip.hide()
            return
        # Told the tool each time, so it never names whichever it showed last.
        self.strip.set_tool(tool)
        self._show()

    def _place(self) -> None:
        """Centred under the bar, and flipped above it rather than pushed back
        over it where that would leave the monitor -- on a multi-monitor desk
        into a gap, not merely off an edge.
        """
        strip = self.strip
        metric = design.tokens.Metric
        bar_geometry = self.window.bar.geometry()
        bounds = self.window.placement.bar_bounds()
        size = strip.sizeHint()
        center_x = bar_geometry.center().x()
        top = bar_geometry.bottom() + metric.TRAY_OFFSET_Y
        if top + size.height() > bounds.bottom():
            top = bar_geometry.top() - metric.TRAY_OFFSET_Y - size.height()
        top = max(bounds.top(), min(top, bounds.bottom() - size.height()))
        left = center_x - size.width() / 2
        left = max(bounds.left(), min(left, bounds.right() - size.width()))
        strip.setGeometry(round(left), round(top), size.width(), size.height())
