"""What opens off the bar, one at a time: the family menus, the style popover
and the watermark menu. And the capture-mode popover, off its chip.

A menu added to the bar belongs in `is_open`, because the tool hint strip
has to give way to every one of them.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint

from snipux import design, setup_desktop
from snipux.overlay.part import OverlayPart
from snipux.popovers import CaptureModePopover, FamilyMenu, StampMenu


class BarMenus(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        self.capture = CaptureModePopover(window)
        self.capture.hide()
        # The window's rather than the bar's -- see `FamilyMenu`.
        self.families = {
            family: FamilyMenu(family, window) for family in design.tokens.FAMILIES
        }
        for menu in self.families.values():
            menu.siblingPicked.connect(self._on_sibling_picked)
        self.stamps = StampMenu(window)
        self.stamps.stampPicked.connect(self._on_stamp_picked)
        # One of the menus off a slot, so it opens and closes as they do.
        self.families["stamp"] = self.stamps
        for menu in self.families.values():
            menu.hide()

    def hide_all(self) -> None:
        """The bar and everything off it."""
        window = self.window
        window.popups.close(animate=False)
        window.bar.hide()
        window.tools.style_popover.hide()
        window.tool_hint.strip.hide()
        self.capture.hide()
        self.hide_families()
        window.watermark.menu.hide()

    def hide_families(self) -> None:
        for menu in self.families.values():
            menu.hide()

    def dismiss_capture(self, pos: QPoint) -> bool:
        """Close the capture popover for a press at `pos` outside it, and say
        whether it did."""
        if not self.capture.isVisible() or self.capture.geometry().contains(pos):
            return False
        self.capture.hide()
        return True

    def toggle_capture(self) -> None:
        if self.capture.isVisible():
            self.capture.hide()
            return
        self.capture.reposition(self.window.bar.geometry(), self.window.placement.bar_bounds())
        self.capture.show()
        self.capture.raise_()

    def toggle_family(self, family: str) -> None:
        """Open `family`'s menu from its slot, or close it if it is the one
        already open. Seeded with the sibling the slot shows.
        """
        window = self.window
        menu = self.families[family]
        # Hidden, not visible: a window not yet on screen has no visible
        # children, and its menu would reopen on every toggle.
        if not menu.isHidden():
            menu.hide()
            window.tool_hint.sync()
            return
        self.close()
        bar = window.bar
        if menu is self.stamps:
            style = window.tools.styles.of("stamp")
            menu.set_current(style.stamp)
            menu.set_colour(style.colour)
        else:
            menu.set_current(bar.family_choice(family))
        menu.reposition(
            bar.slot_rect(family, window), bar.geometry(), window.placement.bar_bounds()
        )
        menu.show()
        menu.raise_()
        window.tool_hint.sync()

    def _on_sibling_picked(self, tool: str) -> None:
        """The same path a click on a slot takes."""
        self.close()
        self.window.bar.select_tool(tool)

    def _on_stamp_picked(self, kind: str) -> None:
        """The stamp the tool puts down from now on, and next time too."""
        self.close()
        self.window.tools.styles.update("stamp", stamp=kind)
        setup_desktop.save_last_stamp(kind)
        self.window.bar.select_tool("stamp")

    def on_tool_picked(self, _tool: str) -> None:
        """A tool clicked on the bar closes whatever menu is open."""
        self.close()

    def is_open(self) -> bool:
        """Whether anything hangs open off the bar: the style popover, a family
        menu or the watermark menu.
        """
        return (
            not self.window.tools.style_popover.isHidden()
            or not self.window.watermark.menu.isHidden()
            or any(not menu.isHidden() for menu in self.families.values())
        )

    def close(self) -> bool:
        """Close whatever hangs open off the bar, and say whether anything did."""
        window = self.window
        was_open = self.is_open()
        self.hide_families()
        window.watermark.menu.hide()
        window.tools.style_popover.hide()
        window.tool_hint.sync()
        return was_open

    def on_bar_drag_started(self) -> None:
        """A drag of the bar is a press outside every menu, so it closes them.
        Each is anchored to the control it opened from, and one carried along
        would re-flip above and below the bar for the length of the drag.
        """
        self.capture.hide()
        self.close()
