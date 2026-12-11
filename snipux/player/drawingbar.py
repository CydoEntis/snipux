"""Drawing on a recording: the bar of tools, out over the picture only while
it is wanted."""

from __future__ import annotations

from ..design import tokens


class DrawingBar:
    """Mixed in ahead of `AnnotationTools`. The picture takes marks all
    along -- a zoom is one, and is dragged on it -- so only the bar comes and
    goes."""

    # Whether the tools are out.
    drawing = False

    def toggle_drawing(self) -> None:
        self._show_drawing(not self.drawing)

    def _show_drawing(self, drawing: bool) -> None:
        self.drawing = drawing
        if not drawing:
            self._close_bar_menus()
            self._bar.select_tool(tokens.SELECT_TOOL)
        self._bar.setVisible(drawing and self._canvas.is_annotating())
        self.transport.show_drawing(drawing)
        self._place_overlays()

    def _set_annotating(self, annotating: bool) -> None:
        super()._set_annotating(annotating)
        self._bar.setVisible(annotating and self.drawing)
        self.hint.sync()

    def _on_tool_selected(self, tool: str) -> None:
        super()._on_tool_selected(tool)
        # A tool picked by its key brings the bar out with it. Not while the
        # window is still being built, when its parts are not there yet.
        if tool != tokens.SELECT_TOOL and not self.drawing and hasattr(self, "effects_ui"):
            self._show_drawing(True)

    def _place_bar(self) -> None:
        super()._place_bar()
        if not self.drawing:
            # No room is kept at the top for a bar that is away.
            gap = tokens.WinMetric.REVIEW_BAR_GAP
            self._canvas.set_clearance(gap, self._canvas.height() - self._tools_floor() + gap)

    def _tools_floor(self) -> float:
        return self.overlays.floor

    def _place_overlays(self) -> None:
        self.overlays.place()
        if not hasattr(self, "_bar"):
            return              # a resize can arrive before the tools are built
        self._place_bar()
        self.hint.sync()
        for widget in (self._bar, self.crop_bar, self.hint.strip, self.styling.popover,
                       self._toast, *self.bar_menus.families.values()):
            widget.raise_()
