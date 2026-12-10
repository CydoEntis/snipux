"""What the style dot styles: the tool in hand, or the selected mark."""

from __future__ import annotations

from PySide6.QtCore import QRectF

from .. import markedit, setup_desktop
from ..design import tokens
from ..marks import ToolStyles, session_styles
from ..popovers import StylePopover
from ..toolbar import FloatingBar
from .canvas import InkCanvas


class Styling:
    """The bar's style dot and its popover -- the overlay's own, over the
    same per-tool style. The dot opens it, and its keys work while editing
    whether it is open or not.
    """

    def __init__(self, canvas: InkCanvas, bar: FloatingBar):
        self._canvas = canvas
        self._bar = bar
        self.styles = session_styles
        # This can be the first window a session opens (a file handed to
        # `snipux`), so it seeds from Settings too.
        self.styles.configure(*setup_desktop.load_style_defaults())
        self.styles.update("stamp", stamp=setup_desktop.load_last_stamp())
        # The selected mark's, kept apart: styling one mark is not a choice
        # about the next one drawn.
        self.mark_styles = ToolStyles()
        self.popover = StylePopover(self.styles, canvas)
        self.popover.hide()
        self.popover.styleChanged.connect(self.on_changed)

    # -- what it is pointed at -----------------------------------------------

    def follow_tool(self, tool: str) -> None:
        """Point the dot and the popover at `tool`. An open popover follows
        a tool changed by key and closes for one with nothing to style.
        """
        self.popover.set_styles(self.styles, tool)
        self._bar.set_style_preview(self.styles.of(tool))
        self._bar.set_style_tool(None if tool == tokens.SELECT_TOOL else tool)
        if not self.is_open():
            return
        if tokens.STYLE_SECTIONS.get(tool):
            self._place()
        else:
            self.close()

    def follow_selection(self) -> None:
        """Point them at the selected mark, or back at the tool."""
        mark = self._canvas.selected
        if mark is None:
            self.follow_tool(self._bar.active_tool)
            return
        tool, style = markedit.tool_of(mark), markedit.style_of(mark)
        if tool is None:
            # Nothing it is drawn with can be changed.
            self._bar.set_style_tool(None)
            self.close()
            return
        self.mark_styles.update(tool, **vars(style))
        self.popover.set_styles(self.mark_styles, tool)
        self._bar.set_style_preview(self.mark_styles.of(tool))
        self._bar.set_style_tool(tool)
        if self.is_open() and not tokens.STYLE_SECTIONS.get(tool):
            self.close()

    def _tool(self) -> str | None:
        mark = self._canvas.selected
        return self._bar.active_tool if mark is None else markedit.tool_of(mark)

    def on_changed(self, tool: str) -> None:
        if self._canvas.selected is not None:
            self._canvas.selection.restyle(self.mark_styles.of(tool))
        elif tool == self._bar.active_tool:
            self._bar.set_style_preview(self.styles.of(tool))

    # -- the popover ---------------------------------------------------------

    def is_open(self) -> bool:
        return not self.popover.isHidden()

    def can_open(self) -> bool:
        return self._canvas.is_annotating() and bool(
            tokens.STYLE_SECTIONS.get(self._tool())
        )

    def open(self) -> None:
        self._place()
        self.popover.show()
        self.popover.raise_()

    def close(self) -> None:
        self.popover.hide()

    def _place(self) -> None:
        self.popover.reposition(
            self._bar.style_dot_rect(self._canvas),
            self._bar.geometry(),
            QRectF(self._canvas.rect()),
        )
