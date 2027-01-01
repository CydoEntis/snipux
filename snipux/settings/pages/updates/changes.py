"""What changed in the last few versions."""

from __future__ import annotations

import html
import re

from PySide6.QtCore import QDate, QLocale, Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ....i18n import tr
from ....updates import Changed
from ... import kit


class Changes(QWidget):
    def __init__(self, releases: list[Changed]):
        super().__init__()
        self.releases = releases
        column = QVBoxLayout(self)
        column.setContentsMargins(4, 0, 0, 0)
        column.setSpacing(10)
        for index, release in enumerate(releases):
            column.addWidget(kit.label(title_of(release, _before(releases, index))))
            for name, entries in release.parts:
                listed = "".join(f"<li>{rich(entry)}</li>" for entry in entries)
                heading = f"<b>{html.escape(part_name(name))}</b>" if name else ""
                text = kit.description(f"{heading}<ul>{listed}</ul>")
                text.setTextFormat(Qt.TextFormat.RichText)
                column.addWidget(text)

    def described(self) -> list[dict]:
        """The same, for the page that draws this."""
        return [
            {
                "title": title_of(release, _before(self.releases, index)),
                "date": date_of(release),
                "parts": [
                    {"name": part_name(name), "entries": [rich(entry) for entry in entries]}
                    for name, entries in release.parts
                ],
            }
            for index, release in enumerate(self.releases)
        ]


def _before(releases: list[Changed], index: int) -> str:
    return releases[index + 1].version if index + 1 < len(releases) else ""


def title_of(release: Changed, before: str) -> str:
    """Its number; what has none yet is in a nightly and not in `before`."""
    if release.version:
        return f"Snipux {release.version}"
    return tr("New since {version}", version=before)


def date_of(release: Changed) -> str:
    day = QDate.fromString(release.date, Qt.DateFormat.ISODate)
    return QLocale().toString(day, QLocale.FormatType.LongFormat) if day.isValid() else ""


def part_name(name: str) -> str:
    names = {"Added": tr("Added"), "Changed": tr("Changed"), "Fixed": tr("Fixed")}
    return names.get(name, name)


def rich(entry: str) -> str:
    """An entry's Markdown as the rich text a label shows."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", entry).replace(" -- ", " – ")
    pieces = text.split("`")
    for index, piece in enumerate(pieces):
        bold = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(piece, quote=False))
        pieces[index] = kit.code(piece) if index % 2 else bold
    return "".join(pieces)
