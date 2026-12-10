"""The style popup: the rows the tool in hand, or the selected mark, can use."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from snipux.marks import ToolStyle
from snipux.rail import Menu

from . import stylerows
from .rows import rows_for


class StylePopup(Menu):
    """A view of one tool's style. A pick is reported through `changed` as the
    `ToolStyle` fields to set, and the popup stays open."""

    # (fields, merging): `merging` names a slider drag, so it undoes at once.
    changed = Signal(dict, str)
    customRequested = Signal()
    dropperRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, min_width=0, padding=8, spacing=4)
        self.tool: str | None = None
        self.rows: dict[str, QWidget] = {}
        self._built: tuple = ()

    def show_style(self, tool: str | None, tool_style: ToolStyle, recent: list[str]) -> bool:
        """Show `tool`'s rows holding `tool_style`. True when the rows had to
        be rebuilt, which changes the popup's size.

        Rebuilt only then: a slider being dragged must stay the same widget.
        """
        self.tool = tool
        wanted = (rows_for(tool), tuple(recent))
        rebuilt = wanted != self._built
        if rebuilt:
            self._build(*wanted)
        for row in self.rows.values():
            row.show_style(tool_style)
        return rebuilt

    def _build(self, names: tuple[str, ...], recent: tuple[str, ...]) -> None:
        self.clear()
        self.rows = {}
        self._built = (names, recent)
        for name in names:
            if self.rows:
                self.add_separator()
            self.rows[name] = self.add(stylerows.build(name, self, recent))
        self.fit()

