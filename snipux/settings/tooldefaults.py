"""What each tool starts a session with, one tool at a time."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QPushButton

from ..design import tokens
from ..i18n import tr
from ..winchrome import ui_font
from .colourpicker import ColourPicker
from .rows import ControlRow
from .select import Select
from .slider import SliderControl


def tool_options(tool: str) -> tuple[str, str, str]:
    """`tool` as a `Select` offers it."""
    return tool, tokens.TOOL_NAMES[tool], tokens.TOOL_GLYPHS.get(tool, tool)


def _shipped_style(tool: str) -> dict:
    """What `tool` draws with before anyone sets anything, keyed by
    `tokens.STYLE_SECTIONS`' names."""
    seed = tokens.DEFAULT_STYLE.get(tool, tokens.DEFAULT_STYLE_OTHER)
    return {
        "color": seed["color"],
        "size": seed["size"],
        "dash": seed["dash"],
        "fill": seed["fill"],
        "strength": tokens.Metric.BLUR_DEFAULT,
        "snap": seed.get("snap", "text"),
    }


class ToolDefaults(QObject):
    """One tool picked from a dropdown, with only the rows its style popover
    has -- thirteen tools' worth of controls at once would be most of a
    screen of Settings.

    `edits` is every tool's own defaults, whichever one is showing. `tool`,
    `rows` and `reset` are for the page to place.
    """

    edited = Signal()

    def __init__(
        self, edits: dict[str, dict], default_ink: Callable[[], str | None], parent: QObject
    ):
        super().__init__(parent)
        self.edits = edits
        self._default_ink = default_ink
        styled = [tool for tool in tokens.TOOLS if tokens.STYLE_SECTIONS.get(tool)]
        self.tool = Select([tool_options(tool) for tool in styled], styled[0])
        self.tool.changed.connect(lambda _t: self._load())
        # In `tokens.STYLE_SECTIONS`' own names, so a tool's sections are
        # the rows it shows.
        self.controls = {
            "color": ColourPicker(None, tr("Default"), []),
            "size": SliderControl(5, tokens.STROKE_RANGE, "px"),
            "dash": Select(
                [(value, label, None) for value, _pattern, label in tokens.DASH_CYCLE], "solid"
            ),
            "fill": Select([(value, label, None) for value, label in tokens.FILL_CYCLE], "outline"),
            "strength": SliderControl(tokens.Metric.BLUR_DEFAULT, tokens.STRENGTH_RANGE),
            "snap": Select([(value, label, None) for value, label in tokens.SNAP_CYCLE], "text"),
        }
        self.rows = {
            section: ControlRow(label, "", self.controls[section])
            for section, label in _ROW_LABELS.items()
        }
        for section, control in self.controls.items():
            control.changed.connect(lambda value, s=section: self._edit(s, value))
        self.reset = self._build_reset()
        self._load()

    def _build_reset(self) -> QPushButton:
        win = tokens.Win
        button = QPushButton(tr("Reset all tools"))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFont(ui_font(11.5, 500))
        button.setStyleSheet(
            f"QPushButton {{ border: none; background: transparent; color: {win.TEXT_MUTED}; }}"
            f"QPushButton:hover {{ color: {win.TEXT_PRIMARY}; }}"
        )
        button.clicked.connect(lambda _c=False: self._reset())
        return button

    def refresh_inherited(self) -> None:
        """Show what the picked tool's colour is with none of its own: the
        default ink, or the one it shipped with."""
        tool = self.tool.value()
        colour = self._default_ink() or _shipped_style(tool)["color"]
        self.controls["color"].set_inherit(tr("Default"), [colour])

    def _load(self) -> None:
        """Show the picked tool's rows, holding its values -- its own where
        it has them, what it shipped with where it does not."""
        tool = self.tool.value()
        own = self.edits.get(tool, {})
        # Its own colour or none: the shipped one is what "Default" shows.
        values = {**_shipped_style(tool), "color": None, **own}
        self.refresh_inherited()
        for section, control in self.controls.items():
            control.set_value(values[section])
        for section, row in self.rows.items():
            row.setVisible(section in tokens.STYLE_SECTIONS.get(tool, []))

    def _edit(self, section: str, value) -> None:
        """Record one of the picked tool's defaults. Only what differs from
        how it shipped is kept -- except a colour, which is kept whenever
        one is chosen: the shipped colour, chosen, is how a tool opts out of
        the default ink."""
        tool = self.tool.value()
        fields = self.edits.setdefault(tool, {})
        shipped = _shipped_style(tool)[section]
        if value is None or (section != "color" and value == shipped):
            fields.pop(section, None)
        else:
            fields[section] = value
        if not fields:
            del self.edits[tool]
        self.edited.emit()

    def _reset(self) -> None:
        if not self.edits:
            return
        self.edits = {}
        self._load()
        self.edited.emit()


_ROW_LABELS = {
    "color": tr("Colour"),
    "size": tr("Size"),
    "dash": tr("Line"),
    "fill": tr("Fill"),
    "strength": tr("Strength"),
    "snap": tr("Sweep"),
}
