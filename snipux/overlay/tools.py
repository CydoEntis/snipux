"""Which tool is in hand, and how it, or the selected mark, is styled."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog

from snipux import design, setup_desktop
from snipux.annotaterail import StylePopup, rows_for
from snipux.annotaterail.rows import WIDTH_RANGE, is_preset
from snipux.config.colour import add_recent_colour, load_recent_colours
from snipux.i18n import tr
from snipux.marks import ToolStyles, session_styles
from snipux.overlay.part import OverlayPart
from snipux.rail import style

# 1 for the first ink.
_COLOUR_KEYS = {
    getattr(Qt.Key, f"Key_{number}"): colour
    for number, (colour, _name) in enumerate(style.INK_COLOURS, 1)
}
# [ thinner, ] thicker -- or smaller and bigger, weaker and stronger.
STEP_KEYS = {Qt.Key.Key_BracketLeft: -1, Qt.Key.Key_BracketRight: 1}
_TEXT_STEP = 2


class Tools(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        # The session's, so what was set on the last snip is still set on
        # this one.
        self.styles: ToolStyles = session_styles
        # What Settings says each tool starts with; a no-op unless it has
        # changed since the last window asked (`ToolStyles.configure`).
        self.styles.configure(*setup_desktop.load_style_defaults())
        self.styles.update("stamp", stamp=setup_desktop.load_last_stamp())
        # Its keys work whether it is open or not.
        self.popup = StylePopup(window)
        self.popup.changed.connect(self._on_popup_changed)
        self.popup.customRequested.connect(self.pick_custom_colour)
        self.popup.dropperRequested.connect(window.eyedropper.toggle)
        window.markpick.changed.connect(self.sync_style)
        self.colour_dialog: QColorDialog | None = None
        self.eraser_active = False
        self._armed_default = False
        # Read once here rather than when the bar appears, which happens
        # mid-drag.
        self.opening_tool = setup_desktop.load_opening_tool()
        # The last tool armed this snip that a snip could also open with:
        # ending on the eraser keeps the one before it.
        self._last_opening_tool: str | None = None

    def on_selected(self, tool: str) -> None:
        """A tool was picked, by a click or a key. The bar owns which tool that
        is; this is everything that follows it.
        """
        window = self.window
        # Reaching for a tool is adopting whatever is framed: from here on
        # a press inside a recalled region draws rather than reframing,
        # which is the whole point of having picked one.
        window.selection.recalled = False
        # Picking another tool finishes a label being typed, as drawing
        # with one does in the editor window; it is not thrown away.
        window.ink.text_editor.commit()
        if tool in design.tokens.OPENING_TOOLS:
            self._last_opening_tool = tool
        if window.selection.rect is not None and not window.picking.window_armed:
            # Reaching for a tool is back to work on the selection, so a row
            # reopened over it steps aside.
            window.chooser.collapse()
        window.eyedropper.cancel()
        self.set_eraser_active(tool == "eraser")
        window.menus.close()
        self.sync_style()

    # -- style ---------------------------------------------------------------

    def sync_style(self) -> None:
        """Point the style dot and the popup at the selected mark, or else the
        tool in hand."""
        markpick = self.window.markpick
        tool, current = markpick.style_tool(), markpick.style()
        self.window.bar.set_style_preview(current)
        self.window.bar.set_style_available(bool(rows_for(tool)))
        resized = self.popup.show_style(tool, current, load_recent_colours())
        if resized and self.window.popups.current is self.popup:
            # Other rows make it another size, and it hangs from its bottom.
            self.window.popups.close(animate=False)
            if rows_for(tool):
                self.window.menus.open("style")

    def toggle_style(self) -> None:
        self.window.menus.toggle("style")

    def _on_popup_changed(self, changes: dict, merging: str) -> None:
        self.window.markpick.set_style(merging=merging, **changes)

    def set_colour(self, colour: str) -> None:
        """A colour from outside the six: used, and offered again."""
        if not is_preset(colour):
            add_recent_colour(colour)
        if "colour" in rows_for(self.window.markpick.style_tool()):
            self.window.markpick.set_style(colour=colour)
        self.sync_style()

    def handle_key(self, key: int) -> bool:
        """1-6 pick an ink, [ and ] step the one amount the tool has, and D
        cycles the line style. A key the tool has no row for is left alone.
        """
        markpick = self.window.markpick
        rows = rows_for(markpick.style_tool())
        if key in _COLOUR_KEYS and "colour" in rows:
            markpick.set_style(colour=_COLOUR_KEYS[key])
        elif key in STEP_KEYS and not self._step(rows, STEP_KEYS[key]):
            return False
        elif key == Qt.Key.Key_D and "dash" in rows:
            names = [name for name, _pattern, _label in design.tokens.DASH_CYCLE]
            now = names.index(markpick.style().dash)
            markpick.set_style(dash=names[(now + 1) % len(names)])
        elif key not in STEP_KEYS:
            return False
        return True

    def _step(self, rows: tuple[str, ...], by: int) -> bool:
        markpick = self.window.markpick
        current = markpick.style()
        if "width" in rows:
            low, high = WIDTH_RANGE
            markpick.set_style(size=max(low, min(current.size + by, high)))
        elif "textsize" in rows:
            markpick.set_style(text_size=current.text_size + by * _TEXT_STEP)
        elif "strength" in rows:
            markpick.set_style(strength=current.strength + by)
        else:
            return False
        return True

    def pick_custom_colour(self) -> None:
        """The system picker, over the overlay. Not the desktop's native one,
        which can open behind a window that stays on top; and not `exec`, so
        the overlay goes on painting under it."""
        window = self.window
        window.menus.close()
        dialog = QColorDialog(QColor(window.markpick.style().colour), window)
        dialog.setWindowTitle(tr("Custom colour"))
        dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
        dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.colorSelected.connect(self._on_custom_colour)
        dialog.finished.connect(self._on_dialog_closed)
        self.colour_dialog = dialog
        dialog.open()

    def _on_custom_colour(self, colour: QColor) -> None:
        self.set_colour(colour.name())

    def _on_dialog_closed(self, _result: int) -> None:
        """The keys go back to the overlay."""
        if self.colour_dialog is not None:
            self.colour_dialog.deleteLater()
            self.colour_dialog = None
        self.window.activateWindow()
        self.window.setFocus()
        self.window.menus.open("style")

    # -- which tool ------------------------------------------------------------

    def arm_default(self) -> None:
        """Arm the opening tool the first time the bar comes up for a snip.

        Once, and only while nothing is armed: the bar is synced on every move
        of a drag, and the user's own choice wins.
        """
        window = self.window
        if self._armed_default:
            return
        self._armed_default = True
        if (
            self.opening_tool != design.tokens.OPENING_TOOL_NONE
            and window.bar.active_tool is None
            and not self.eraser_active
            and not window.eyedropper.active
        ):
            # Last region opens on a rectangle and a tool, ready to mark up.
            # The flag is kept through it: the user has not picked anything
            # yet, so flipping to record still arms nothing.
            recalled = window.selection.recalled
            window.bar.select_tool(self.opening_tool)
            window.selection.recalled = recalled

    def set_eraser_active(self, active: bool) -> None:
        """Marks are only ever hit-tested while this is on, so ordinary drawing
        never pays for it.
        """
        self.eraser_active = active

    def remember_last(self) -> None:
        """Keep the tool this snip ended on, for "Remember my last tool". One that
        never armed anything leaves the stored one alone.
        """
        tool = self._last_opening_tool
        if tool is not None and setup_desktop.load_remember_tool():
            setup_desktop.save_last_tool(tool)

    def in_hand(self) -> bool:
        return (
            self.eraser_active
            or self.window.eyedropper.active
            or self.window.bar.active_tool is not None
        )
