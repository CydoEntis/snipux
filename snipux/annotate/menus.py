"""The menus off the bar's notched slots, as the overlay has them."""

from __future__ import annotations

from PySide6.QtCore import QRectF

from ..design import tokens
from ..popovers import FamilyMenu, StylePopover
from ..toolbar import FloatingBar
from .canvas import InkCanvas


class BarMenus:
    """The family menus, and closing them with the style popover: one open
    at a time."""

    def __init__(self, canvas: InkCanvas, bar: FloatingBar, popover: StylePopover):
        self._canvas = canvas
        self._bar = bar
        self._popover = popover
        self.families = {
            family: FamilyMenu(family, canvas) for family in tokens.FAMILIES
        }
        for menu in self.families.values():
            menu.hide()
            menu.siblingPicked.connect(self._on_sibling_picked)

    def toggle_family(self, family: str) -> None:
        menu = self.families[family]
        # Hidden, not visible: a window not yet on screen has no visible
        # children, and its menu would reopen on every toggle.
        if not menu.isHidden():
            menu.hide()
            return
        self.close()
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
