"""The Annotation page: the state the overlay opens in."""

from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtWidgets import QHBoxLayout, QWidget

from .. import setup_desktop
from ..design import tokens
from ..i18n import tr
from ..winchrome import SectionHeading
from .colourpicker import ColourPicker
from .pane import Pane
from .rows import ControlRow, SwitchRow
from .select import Select
from .text import note_label
from .tooldefaults import ToolDefaults, tool_options

# How "each tool's own" colour is drawn: a pie of the colours the tools ship
# with, since it is not one colour.
_EACH_TOOLS_OWN = ["#e3ff4f", "#ef4444", "#38bdf8", "#facc15"]


class AnnotationPane(Pane):
    def __init__(self, config_dir: Path | None = None):
        super().__init__(config_dir)
        self.opening_tool = Select(
            [
                (tool, tr("No tool"), "select") if tool == tokens.OPENING_TOOL_NONE
                else tool_options(tool)
                for tool in tokens.OPENING_TOOLS
            ],
            setup_desktop.load_default_tool(config_dir),
        )
        self.remember_tool = SwitchRow(
            tr("Remember my last tool instead"),
            tr(
                "Opens with whichever tool your last snip ended on. The tool "
                "above is used until there is one."
            ),
            setup_desktop.load_remember_tool(config_dir),
        )
        self.default_ink = ColourPicker(
            setup_desktop.load_default_ink(config_dir), tr("Each tool's own"), _EACH_TOOLS_OWN
        )
        self.show_hints = SwitchRow(
            tr("Show the hint bar"),
            tr(
                "Esc discard ink · Enter copy & close, across the top of the "
                "overlay. Off by default; press ? in the overlay to reveal it "
                "for one session without changing this."
            ),
            setup_desktop.load_hints_enabled(config_dir),
        )
        self.tools = ToolDefaults(
            setup_desktop.load_tool_defaults(config_dir), self.default_ink.value, self
        )
        self.opening_tool.changed.connect(self.edited)
        self.remember_tool.switch.toggled.connect(self.edited)
        self.default_ink.changed.connect(self._on_default_ink_changed)
        self.show_hints.switch.toggled.connect(self.edited)
        self.tools.edited.connect(self.edited)
        self._lay_out()

    def _lay_out(self) -> None:
        note = tokens.Win.TEXT_NOTE
        self._fill(
            SectionHeading(tr("Annotation")),
            note_label(
                tr(
                    "These set the state the overlay opens in. The tools "
                    "themselves are the overlay's own."
                ),
                note,
            ),
            None,
            ControlRow(tr("Tool the overlay opens with"), "", self.opening_tool),
            self.remember_tool,
            ControlRow(
                tr("Default ink colour"),
                tr("Every tool that draws in a colour starts with this."),
                self.default_ink,
            ),
            self.show_hints,
            None,
            self._tools_heading(),
            note_label(
                tr(
                    "What each tool starts a session with. Anything left alone "
                    "follows the defaults above."
                ),
                note,
            ),
            ControlRow(tr("Tool"), "", self.tools.tool),
            *self.tools.rows.values(),
        )

    def _tools_heading(self) -> QWidget:
        heading = QWidget()
        row = QHBoxLayout(heading)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(SectionHeading(tr("Per-tool defaults")))
        row.addStretch()
        row.addWidget(self.tools.reset)
        return heading

    def _on_default_ink_changed(self, _colour) -> None:
        self.tools.refresh_inherited()
        self.edited.emit()

    def values(self) -> dict:
        return {
            "default_tool": self.opening_tool.value(),
            "default_ink": self.default_ink.value(),
            "tool_defaults": copy.deepcopy(self.tools.edits),
            "remember_tool": self.remember_tool.switch.isChecked(),
            "hints_enabled": self.show_hints.switch.isChecked(),
        }
