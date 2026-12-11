"""The menus off the bar's notched slots, as the overlay has them."""

from __future__ import annotations

from PySide6.QtCore import QRectF

from .. import setup_desktop
from ..design import tokens
from ..marks import ToolStyles
from ..popovers import FamilyMenu, StampMenu, StylePopover
from ..toolbar import FloatingBar
from .canvas import InkCanvas


class BarMenus:
    """The family menus and the stamp menu, and closing them with the style
    popover: one open at a time."""

    def __init__(
        self, canvas: InkCanvas, bar: FloatingBar, popover: StylePopover, styles: ToolStyles
    ):
        self._canvas = canvas
        self._bar = bar
        self._popover = popover
        self._styles = styles
        self.families = {
            family: FamilyMenu(family, canvas) for family in tokens.FAMILIES
        }
        for menu in self.families.values():
            menu.siblingPicked.connect(self._on_sibling_picked)
        self.stamps = StampMenu(canvas)
        self.stamps.stampPicked.connect(self._on_stamp_picked)
        # One of the menus off a slot, so it opens and closes as they do.
        self.families["stamp"] = self.stamps
        for menu in self.families.values():
            menu.hide()

    def toggle_family(self, family: str) -> None:
        menu = self.families[family]
        # Hidden, not visible: a window not yet on screen has no visible
        # children, and its menu would reopen on every toggle.
        if not menu.isHidden():
            menu.hide()
            return
        self.close()
        if menu is self.stamps:
            style = self._styles.of("stamp")
            menu.set_current(style.stamp)
            menu.set_colour(style.colour)
        else:
            menu.set_current(self._bar.family_choice(family))
        menu.reposition(
            self._bar.slot_rect(family, self._canvas),
            self._bar.geometry(),
            QRectF(self._canvas.rect()),
        )
        menu.show()
        menu.raise_()

    def _on_sibling_picked(self, tool: str) -> None:
        self.close()
        self._bar.select_tool(tool)

    def _on_stamp_picked(self, kind: str) -> None:
        """The stamp the tool puts down from now on, and next time too."""
        self.close()
        self._styles.update("stamp", stamp=kind)
        setup_desktop.save_last_stamp(kind)
        self._bar.select_tool("stamp")

    def on_tool_picked(self, _tool: str) -> None:
        """A tool clicked on the bar closes whatever menu is open."""
        self.close()

    def hide_families(self) -> None:
        for menu in self.families.values():
            menu.hide()

    def close(self) -> bool:
        """Close the family menus and the style popover, and say whether any
        of them was open.
        """
        was_open = not self._popover.isHidden() or any(
            not menu.isHidden() for menu in self.families.values()
        )
        self.hide_families()
        self._popover.hide()
        return was_open
