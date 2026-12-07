"""Which tool is in hand, and how it is styled."""

from __future__ import annotations

from snipux import design, setup_desktop
from snipux.marks import ToolStyles, session_styles
from snipux.overlay.part import OverlayPart
from snipux.popovers import StylePopover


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
        self.style_popover = StylePopover(self.styles, window)
        self.style_popover.hide()
        self.style_popover.styleChanged.connect(self._on_style_changed)
        self.style_popover.openChanged.connect(self._on_style_open_changed)
        self.eraser_active = False
        self._armed_default = False
        # Read once here rather than when the bar appears, which happens
        # mid-drag.
        self.opening_tool = setup_desktop.load_opening_tool()
        # The last tool armed this snip that a snip could also open with:
        # ending on the eraser or the eyedropper keeps the one before it.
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
        self.set_eraser_active(tool == "eraser")
        window.eyedropper.set_active(tool == "eyedropper")
        window.menus.hide_families()
        window.watermark.menu.hide()
        self._follow_with_style(tool)
        window.tool_hint.sync()

    def _follow_with_style(self, tool: str | None) -> None:
        """Point the style dot and the popover at `tool`.

        An open popover follows a tool changed by key -- a key dismisses
        nothing -- and closes for a tool with nothing to style. A tool
        clicked on the bar has already closed it (`menus.on_tool_picked`).
        """
        self.style_popover.set_tool(tool)
        self.window.bar.set_style_preview(self.styles.of(tool))
        if self.style_popover.isHidden():
            return
        if design.tokens.STYLE_SECTIONS.get(tool):
            # Another tool's sections can make it another height.
            self._place_style_popover()
        else:
            self.style_popover.hide()

    def _on_style_changed(self, tool: str) -> None:
        """A pick or a style key: the dot shows it at once."""
        if tool == self.window.bar.active_tool:
            self.window.bar.set_style_preview(self.styles.of(tool))

    def _on_style_open_changed(self, open_: bool) -> None:
        self.window.bar.set_style_open(open_)
        self.window.tool_hint.sync()

    def toggle_style(self) -> None:
        """The style dot: open the popover for the active tool, or close it.

        Picks inside it never close it -- only this, Esc, a press outside
        it, or another menu opening.
        """
        window = self.window
        if not self.style_popover.isHidden():
            self.style_popover.hide()
            return
        tool = window.bar.active_tool
        if not window.bar.isVisible() or not design.tokens.STYLE_SECTIONS.get(tool):
            return
        window.menus.close()
        self.style_popover.set_tool(tool)
        self._place_style_popover()
        self.style_popover.show()
        self.style_popover.raise_()

    def _place_style_popover(self) -> None:
        window = self.window
        bar = window.bar
        self.style_popover.reposition(
            bar.style_dot_rect(window), bar.geometry(), window.placement.bar_bounds()
        )

    def arm_default(self) -> None:
        """Arm the opening tool the first time the bar comes up for a snip.

        Once, and only while nothing is armed: the bar is synced on every move
        of a drag, and the user's own choice wins. The eraser is asked about by
        its own flag, because it leaves `active_tool` at None.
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
