"""A menu off the record rail: a list to choose one from."""

from __future__ import annotations

from typing import Callable, NamedTuple

from PySide6.QtWidgets import QLabel

from snipux.rail import Menu, style

_NOTE_WIDTH = 220


class Choice(NamedTuple):
    """One row. A `reason` greys it and says why in its place."""

    id: str
    label: str
    icon: str | None = None
    reason: str = ""


def choice_menu(
    choices: list[Choice],
    current: str,
    on_pick: Callable[[str], None],
    *,
    footnote: str = "",
) -> Menu:
    """`on_pick` is told the id of the row clicked. Each row is kept in the
    menu's `rows`, by id."""
    menu = Menu()
    menu.rows = {}
    for choice in choices:
        row = menu.add_row(
            choice.reason or choice.label, icon=choice.icon, checked=choice.id == current
        )
        row.setEnabled(not choice.reason)
        row.clicked.connect(lambda _checked=False, picked=choice.id: on_pick(picked))
        menu.rows[choice.id] = row
    menu.footnote = footnote
    if footnote:
        menu.add_separator()
        menu.add(_note(footnote))
    return menu


def _note(text: str) -> QLabel:
    note = QLabel(text)
    note.setWordWrap(True)
    note.setFont(style.font(11, 400))
    note.setStyleSheet(f"color: {style.colour('muted').name()}; padding: 2px 8px 4px 8px;")
    note.setFixedWidth(_NOTE_WIDTH)
    note.setFixedHeight(note.heightForWidth(_NOTE_WIDTH))
    return note
