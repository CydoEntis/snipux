"""What opens off the rail, one at a time through `window.popups`: the finish
menu, the tool families, the stamps, the eraser's and the style popup. The
watermark's is `Watermarking`'s own.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF

from snipux import setup_desktop
from snipux.annotaterail import MENU_SLOTS, EraserMenu, FamilyStrip, FinishMenu
from snipux.overlay.part import OverlayPart
from snipux.popovers import CaptureModePopover, StampMenu
from snipux.rail import menu_side


class BarMenus(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        # No longer opened by anything on the rail, but the chooser and the
        # session still keep it in step.
        self.capture = CaptureModePopover(window)
        self.capture.hide()
        self.finish = FinishMenu(window)
        self.finish.picked.connect(self._on_finish_picked)
        self.eraser = EraserMenu(window)
        self.eraser.clearRequested.connect(self._on_clear)
        self.stamps = StampMenu(window)
        self.stamps.stampPicked.connect(self._on_stamp_picked)
        self.stamps.hide()
        self.families = {
            "shapes": FamilyStrip("shapes", window),
            "redact": FamilyStrip("redact", window),
            "stamp": self.stamps,
            "eraser": self.eraser,
        }
        for name in ("shapes", "redact"):
            self.families[name].picked.connect(self._on_sibling_picked)

    def menu(self, name: str):
        """The menu the rail's button called `name` opens."""
        if name == "finish":
            return self.finish
        if name == "style":
            return self.window.tools.popup
        return self.families[name]

    def toggle(self, name: str) -> None:
        """A press on a button with a menu: open it, or close it if it is
        open. A tool's button arms the tool as well."""
        window = self.window
        if window.popups.current is self.menu(name):
            window.popups.close()
            return
        if name in MENU_SLOTS:
            window.bar.pick_slot(name)
        self.open(name)

    def toggle_family(self, name: str) -> None:
        self.toggle(name)

    def open(self, name: str) -> None:
        window = self.window
        bar = window.bar
        if not bar.button(name).isEnabled() or (name == "style" and not bar.isVisible()):
            return
        self._prepare(name)
        self.capture.hide()
        window.popups.open(
            self.menu(name), bar.button(name), side=menu_side(bar.side),
            align="left" if name == "finish" else "center",
        )

    def _prepare(self, name: str) -> None:
        window = self.window
        if name == "finish":
            window.destinations.prepare_menu()
        elif name == "style":
            window.tools.sync_style()
        elif name == "stamp":
            style = window.tools.styles.of("stamp")
            self.stamps.set_current(style.stamp)
            self.stamps.set_colour(style.colour)
        elif name == "eraser":
            self.eraser.clear_row.setEnabled(bool(window.ink.marks))
        else:
            self.families[name].set_current(window.bar.slot_tool(name))

    def hide_rail(self) -> None:
        """The rail and everything off it. A menu of other chrome is left
        open."""
        if not self.window.bar.isHidden():
            self.window.popups.close(animate=False)
            self.window.bar.hide()
        self.capture.hide()

    def hide_all(self) -> None:
        self.window.popups.close(animate=False)
        self.hide_rail()

    def take_press(self, pos: QPointF) -> bool:
        """A press on the picture with one of the rail's menus open closes it
        and does nothing more, and says so.

        Unless a tool is armed and the press is inside the selection, where it
        is the next mark: choose a colour, drag, and it draws.
        """
        window = self.window
        if not self._is_rails(window.popups.current):
            return False
        selection = window.selection
        draws = (
            window.tools.in_hand()
            and selection.rect is not None
            and selection.rect.contains(pos.toPoint())
            and selection.handle_at(pos) is None
        )
        if draws:
            return False
        window.popups.close()
        return True

    def _is_rails(self, menu) -> bool:
        own = (self.finish, self.window.tools.popup, self.window.watermark.menu)
        return menu is not None and menu in (*own, *self.families.values())

    def dismiss_capture(self, pos: QPoint) -> bool:
        """Close the capture popover for a press at `pos` outside it, and say
        whether it did."""
        if not self.capture.isVisible() or self.capture.geometry().contains(pos):
            return False
        self.capture.hide()
        return True

    def _on_finish_picked(self, destination: str) -> None:
        self.close()
        self.window.destinations.run(destination)

    def _on_sibling_picked(self, tool: str) -> None:
        self.close()
        self.window.bar.select_tool(tool)

    def _on_clear(self) -> None:
        self.close()
        self.window.ink.clear()

    def _on_stamp_picked(self, kind: str) -> None:
        """The stamp the tool puts down from now on, and next time too."""
        self.close()
        self.window.tools.styles.update("stamp", stamp=kind)
        setup_desktop.save_last_stamp(kind)
        self.window.bar.select_tool("stamp")

    def on_tool_picked(self, _tool: str) -> None:
        """A tool clicked on the rail closes whatever menu is open."""
        self.close()

    def is_open(self) -> bool:
        return self.window.popups.is_open

    def close(self) -> bool:
        """Close whatever menu is open, and say whether one was."""
        return self.window.popups.close()

    def on_bar_drag_started(self) -> None:
        """A drag of the rail is a press outside every menu, so it closes
        them: each is anchored to the button it opened from.
        """
        self.capture.hide()
        self.close()
