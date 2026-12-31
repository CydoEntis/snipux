"""Markup's Per-tool defaults group: a table of every tool."""

from __future__ import annotations

import copy

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QLabel, QWidget

from .... import setup_desktop
from ....design import tokens
from ....i18n import tr
from ....winchrome import ui_font
from ... import kit
from ...page import Page
from .toolrow import ToolRow, cell, columns, shipped_style

SEARCH = (
    tr("Per-tool defaults"),
)


class ToolDefaultsGroup(QObject):
    """Adds its sections to `page`, and saves through it.

    `edits` is what the user set, per tool and section; only that is stored,
    so everything else keeps following the tool as it ships.
    """

    def __init__(self, page: Page):
        super().__init__(page)
        self.page = page
        self.edits = setup_desktop.load_tool_defaults(page.config_dir)
        self._ink = setup_desktop.load_default_ink(page.config_dir)
        self.rows = {
            tool: ToolRow(tool) for tool in tokens.TOOLS if tokens.STYLE_SECTIONS.get(tool)
        }
        for tool, row in self.rows.items():
            row.changed.connect(lambda section, value, t=tool: self._edit(t, section, value))
        self.reset = kit.Button(tr("Reset all"), small=True, name=tr("Reset all tools", icon="undo"))
        self.reset.clicked.connect(lambda _on=False: self._reset())
        self._load()
        page.section(
            tr("Per-tool defaults"), kit.Card(ToolHead(), *self.rows.values()),
            trailing=self.reset,
        )

    def follow_ink(self, ink: str | None) -> None:
        """The default ink is now `ink`: show it on every tool with no colour
        of its own."""
        self._ink = ink
        for tool, row in self.rows.items():
            if "color" in row.controls:
                colour = ink or shipped_style(tool)["color"]
                row.controls["color"].set_inherit(tr("Default"), [colour])

    def _load(self) -> None:
        for tool, row in self.rows.items():
            row.show_values(self.edits.get(tool, {}))
        self.follow_ink(self._ink)

    def _edit(self, tool: str, section: str, value) -> None:
        """Only what differs from how it shipped is kept -- except a colour,
        which is kept whenever one is chosen: the shipped colour, chosen, is
        how a tool opts out of the default ink."""
        fields = self.edits.setdefault(tool, {})
        if value is None or (section != "color" and value == shipped_style(tool)[section]):
            fields.pop(section, None)
        else:
            fields[section] = value
        if not fields:
            del self.edits[tool]
        # A slider reports every step of a drag.
        if section in ("size", "strength"):
            self.page.save_later("tool_defaults", copy.deepcopy(self.edits))
        else:
            self.page.save("tool_defaults", copy.deepcopy(self.edits))

    def _reset(self) -> None:
        if not self.edits:
            return
        self.edits = {}
        self._load()
        self.page.save("tool_defaults", {})


class ToolHead(QWidget):
    """What the columns are."""

    def __init__(self):
        super().__init__()
        self.names = (tr("Tool"), tr("Color"), tr("Size"))
        grid = columns(self)
        for column, text in enumerate(self.names):
            label = QLabel(text.upper())
            label.setProperty("kit", "section")
            label.setFont(ui_font(12, 600))
            label.setAccessibleName(text)
            grid.addWidget(cell(label), 0, column)
