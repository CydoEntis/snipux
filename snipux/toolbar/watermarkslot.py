"""The bar's watermark toggle and its notch."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from snipux import design

from .buttons import _IconButton
from .notch import _Notch


class _WatermarkNotch(_Notch):
    """The watermark slot's notch, lit in the slot's own colours: it
    follows the watermark being on, where a family's follows a tool being
    armed."""

    _available = True

    def set_available(self, available: bool) -> None:
        self._available = available
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if available else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def _fill(self) -> QColor:
        if not self._available:
            return design.bar_color("TOOL_DISABLED_FG")
        return design.watermark_color("NOTCH_ON" if self._lit else "NOTCH_OFF")


class _WatermarkSlot(_IconButton):
    """The watermark toggle, beside the style dot.

    Not a tool: nobody draws a watermark, so pressing it arms nothing. It
    switches the mark on or off, and its notch opens where the mark goes and
    how strongly. On, it wears the accent wash the handoff gives it rather
    than the white of an armed tool, so the bar never reads as having two
    tools armed at once.

    With nothing in Settings to stamp it stays on the bar, greyed, and its
    tooltip gives the reason. Greyed by its own state rather than by
    `setEnabled(False)`, the way the style dot dims for a tool with nothing
    to style, so the bar's two controls that can have nothing to do behave
    alike.
    """

    # Class defaults: `_IconButton.__init__` paints the slot before this
    # class's own `__init__` has had a chance to set them.
    _on = False
    _reason = ""

    def __init__(self, parent=None):
        super().__init__(
            design.tokens.WATERMARK["glyph"],
            design.tokens.WATERMARK_TOOLTIP_OFF,
            name="watermark",
            idle_color=design.watermark_color("OFF_FG"),
            parent=parent,
        )
        self._notch = _WatermarkNotch(design.tokens.WATERMARK_NOTCH_TOOLTIP, self)
        self._sync()

    @property
    def is_on(self) -> bool:
        return self._on

    @property
    def unavailable_reason(self) -> str:
        """Why there is nothing to stamp, or "" when there is."""
        return self._reason

    def set_on(self, on: bool) -> None:
        self._on = on
        self._sync()

    def set_unavailable_reason(self, reason: str) -> None:
        self._reason = reason
        self._sync()

    def _sync(self) -> None:
        available = not self._reason
        if not available:
            tooltip = self._reason
        elif self._on:
            tooltip = design.tokens.WATERMARK_TOOLTIP_ON
        else:
            tooltip = design.tokens.WATERMARK_TOOLTIP_OFF
        self.setToolTip(tooltip)
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if available else Qt.CursorShape.ArrowCursor
        )
        self._notch.set_lit(self._on and available)
        self._notch.set_available(available)
        self._refresh()

    def _colours(self, hovered: bool) -> tuple[QColor | None, QColor]:
        if self._reason:
            return None, design.bar_color("TOOL_DISABLED_FG")
        if self._on:
            # The glyph keeps the accent under the pointer, so hovering a
            # slot that is on never reads as it having switched off.
            bg = self._hover_bg if hovered else design.watermark_color("ON_BG")
            return bg, design.watermark_color("ON_FG")
        return (self._hover_bg if hovered else None), self._idle_color
