"""One tool's line in the per-tool defaults table."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ....design import tokens
from ....i18n import tr
from ... import kit
from .colours import ColourDropdown

_ROW_H = 52
# Narrow enough for the table to fit Settings at its smallest.
_COLUMN_W = (104, 140, 164)
_TRACK_W = 104
_EXTRA_W = 152
_RANGES = {"size": tokens.STROKE_RANGE, "strength": tokens.STRENGTH_RANGE}
# The sections with no column of their own, on a line under the tool:
# section -> (its name, [(value, text)]). The choices say what they are, so
# the name is only a tooltip: with it written out the line does not fit.
_EXTRAS = {
    "fill": (tr("Fill"), list(tokens.FILL_CYCLE)),
    "dash": (tr("Line"), [(value, text) for value, _pattern, text in tokens.DASH_CYCLE]),
    "snap": (tr("Sweep"), list(tokens.SNAP_CYCLE)),
}


def shipped_style(tool: str) -> dict:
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


def columns(widget: QWidget) -> QGridLayout:
    """Tool, Colour and Size, in the same proportions on every line."""
    grid = QGridLayout(widget)
    grid.setContentsMargins(18, 8, 18, 8)
    grid.setHorizontalSpacing(12)
    grid.setVerticalSpacing(8)
    for column, (width, stretch) in enumerate(zip(_COLUMN_W, (30, 32, 38))):
        grid.setColumnMinimumWidth(column, width)
        grid.setColumnStretch(column, stretch)
    return grid


def cell(widget: QWidget) -> QWidget:
    """`widget` at the left of a column, whose width it has no say in: every
    line is its own grid, and they have to agree."""
    holder = QWidget()
    holder.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.addWidget(widget)
    row.addStretch()
    return holder


class ToolRow(QWidget):
    """Only the controls `tool`'s style popover has. `changed` carries
    (section, value) when the user sets one."""

    changed = Signal(str, object)

    def __init__(self, tool: str):
        super().__init__()
        self.tool = tool
        self.setMinimumHeight(_ROW_H)
        self.controls: dict = {}
        sections = tokens.STYLE_SECTIONS[tool]
        grid = columns(self)
        grid.addWidget(cell(self._name("strength" in sections)), 0, 0)
        # An empty column still gets a cell: the grid drops the spacing
        # beside one with nothing in it, and this line would not line up.
        grid.addWidget(cell(self._colour() if "color" in sections else QWidget()), 0, 1)
        sized = [section for section in ("size", "strength") if section in sections]
        grid.addWidget(cell(self._slider(sized[0]) if sized else QWidget()), 0, 2)
        extras = [section for section in sections if section in _EXTRAS]
        if extras:
            grid.addWidget(cell(self._extras(extras)), 1, 1, 1, 2)

    def show_values(self, own: dict) -> None:
        """`own` is what the user set for this tool; the rest is as shipped.
        A colour has no shipped value here: None means it follows the ink."""
        values = {**shipped_style(self.tool), "color": None, **own}
        for section, control in self.controls.items():
            if section == "color":
                control.set_colour(values[section])
            else:
                control.set_value(values[section])

    def _name(self, has_strength: bool) -> QWidget:
        words = QWidget()
        column = QVBoxLayout(words)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(kit.label(tokens.TOOL_NAMES[self.tool]))
        # The Size column holds a strength for these, so say so.
        if has_strength:
            column.addWidget(kit.description(tr("Strength")))
        return words

    def _colour(self) -> ColourDropdown:
        dropdown = ColourDropdown(
            None, tr("{tool} colour", tool=tokens.TOOL_NAMES[self.tool])
        )
        dropdown.setFixedWidth(_COLUMN_W[1])
        dropdown.picked.connect(lambda value: self.changed.emit("color", value))
        self.controls["color"] = dropdown
        return dropdown

    def _slider(self, section: str) -> kit.Slider:
        low, high = _RANGES[section]
        name = tokens.TOOL_NAMES[self.tool]
        slider = kit.Slider(
            low, high, shipped_style(self.tool)[section],
            tr("{tool} size", tool=name) if section == "size"
            else tr("{tool} strength", tool=name),
            suffix=" px" if section == "size" else "",
        )
        slider.track.setFixedWidth(_TRACK_W)
        slider.changed.connect(lambda value: self.changed.emit(section, value))
        self.controls[section] = slider
        return slider

    def _extras(self, sections: list[str]) -> QWidget:
        line = QWidget()
        row = QHBoxLayout(line)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for section in sections:
            name, options = _EXTRAS[section]
            dropdown = kit.Dropdown(
                options, shipped_style(self.tool)[section],
                f"{tokens.TOOL_NAMES[self.tool]}: {name}",
            )
            dropdown.setMinimumWidth(_EXTRA_W)
            dropdown.setToolTip(name)
            dropdown.changed.connect(
                lambda value, s=section: self.changed.emit(s, value)
            )
            row.addWidget(dropdown)
            self.controls[section] = dropdown
        return line
