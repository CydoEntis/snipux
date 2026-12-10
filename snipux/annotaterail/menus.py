"""The rail's own menus: other ways to finish, a family's tools, and the
eraser's."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel

from snipux import design
from snipux.i18n import tr
from snipux.rail import Menu, RailButton, style

from .keys import TOOL_KEYS
from .rail import icon_of, name_of

_FINISH_W = 190


class FinishMenu(Menu):
    """Copy, Save, Edit and Pin. A pick runs once and changes nothing."""

    picked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent, min_width=_FINISH_W)
        self.rows = {}

    def prepare(self, primary: str, pin_unavailable: str) -> None:
        """`primary` is what Enter does; `pin_unavailable` is why Pin cannot
        work here, or ""."""
        self.clear()
        self.rows = {}
        for destination, label, icon, key in (
            ("Copy", tr("Copy"), "copy", "Enter" if primary == "Copy" else "Ctrl C"),
            ("Save", tr("Save"), "save", "Enter" if primary == "Save" else "Ctrl S"),
            ("Open", tr("Edit"), "edit", "Enter" if primary == "Open" else "Ctrl E"),
            ("Pin", tr("Pin"), "pin", ""),
        ):
            row = self.add_row(label, icon=icon, key=key)
            row.clicked.connect(lambda _=False, d=destination: self.picked.emit(d))
            self.rows[destination] = row
        if pin_unavailable:
            self.rows["Pin"].setEnabled(False)
            self.add(_note(pin_unavailable, self))


def _note(text: str, parent) -> QLabel:
    note = QLabel(text, parent)
    note.setWordWrap(True)
    note.setFont(style.font(11, 400))
    note.setStyleSheet(f"color: {style.colour('muted').name()}; padding: 0 8px 4px 8px;")
    # A wrapping label asks for one line until it knows its width.
    width = _FINISH_W - 2 * style.Metric.MENU_PAD
    note.setFixedWidth(width)
    note.setFixedHeight(note.heightForWidth(width))
    return note


class FamilyStrip(Menu):
    """A family's tools side by side."""

    picked = Signal(str)

    def __init__(self, family: str, parent=None):
        super().__init__(parent, strip=True, padding=4)
        self.buttons: dict[str, RailButton] = {}
        for tool in design.tokens.FAMILIES[family]:
            button = RailButton(icon_of(tool), name_of(tool), TOOL_KEYS.get(tool, ""), parent=self)
            button.clicked.connect(lambda _=False, t=tool: self.picked.emit(t))
            self.buttons[tool] = self.add(button)

    def set_current(self, tool: str) -> None:
        for name, button in self.buttons.items():
            button.set_on(name == tool)
            button.set_icon(icon_of(name), style.colour("accent") if name == tool else None)


class EraserMenu(Menu):
    clearRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.clear_row = self.add_row(tr("Clear all marks"), icon="trash")
        self.clear_row.clicked.connect(self.clearRequested)
