"""Markup's Annotation group: what the overlay opens with."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from .... import setup_desktop
from ....design import tokens
from ....i18n import tr
from ... import kit
from ...page import Page
from .colours import ColourSwatches, colour_name

SEARCH = (
    tr("Overlay opens with (tool)"),
    tr("Remember last tool"),
    tr("Default colour"),
    tr("Hint bar"),
)

# Not a tool: `remember_tool` is on.
LAST_USED = "last"


class AnnotationGroup(QObject):
    """Adds its sections to `page`, and saves through it."""

    ink_changed = Signal(object)

    def __init__(self, page: Page):
        super().__init__(page)
        self.page = page
        config_dir = page.config_dir
        self.opening_tool = _opening_tool(config_dir)
        self.opening_tool.changed.connect(self._save_opening_tool)
        self.ink = ColourSwatches(
            tokens.SETTINGS_SWATCHES,
            setup_desktop.load_default_ink(config_dir),
            tr("Default colour"),
            inherit=tr("Each tool's own"),
        )
        self.ink.changed.connect(self._save_ink)
        self.ink_row = kit.SettingRow(tr("Default colour"), "", self.ink)
        self._say_ink()
        self.hints = _hint_row(setup_desktop.load_hints_enabled(config_dir))
        page.bind(self.hints, "hints_enabled")
        page.section(
            tr("Annotation"),
            kit.Card(
                kit.SettingRow(
                    tr("Overlay opens with"),
                    tr("Last used picks up whatever your last snip ended on."),
                    self.opening_tool,
                ),
                self.ink_row,
                self.hints,
            ),
        )

    def _save_opening_tool(self, value: str) -> None:
        """Last used leaves `default_tool` alone: it is what the overlay opens
        with until some snip has ended on a tool."""
        if value == LAST_USED:
            self.page.save("remember_tool", True)
            return
        config_dir = self.page.config_dir
        if setup_desktop.load_remember_tool(config_dir):
            self.page.save("remember_tool", False)
        self.page.save("default_tool", value)

    def _save_ink(self, colour: str | None) -> None:
        self.page.save("default_ink", colour)
        self._say_ink()
        self.ink_changed.emit(colour)

    def _say_ink(self) -> None:
        colour = self.ink.value()
        if colour is None:
            note = tr("Each tool starts in its own colour.")
        else:
            note = tr(
                "Every tool draws in this unless you give it its own below. Now: {name}.",
                name=colour_name(colour),
            )
        self.ink_row.set_description(note)


def _opening_tool(config_dir) -> kit.Dropdown:
    options = [
        (tool, tr("No tool") if tool == tokens.OPENING_TOOL_NONE else tokens.TOOL_NAMES[tool])
        for tool in tokens.OPENING_TOOLS
    ]
    options.append((LAST_USED, tr("Last used")))
    current = (
        LAST_USED if setup_desktop.load_remember_tool(config_dir)
        else setup_desktop.load_default_tool(config_dir)
    )
    return kit.Dropdown(options, current, tr("Overlay opens with"))


def _hint_row(on: bool) -> kit.ToggleRow:
    note = tr(
        "{esc} discards ink · {enter} copies and closes. Press {key} in the overlay "
        "to show it once.",
        esc=kit.code("Esc"), enter=kit.code("Enter"), key=kit.code("?"),
    )
    return kit.ToggleRow(tr("Show the hint bar"), note, on)
