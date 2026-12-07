"""The Hide sensitive page: the user's own hide list."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QWidget

from .. import setup_desktop
from ..design import tokens
from ..i18n import tr
from ..winchrome import SectionHeading
from .hidesection import HideListSection
from .pane import Pane
from .text import mono_field, note_label

_PLACEHOLDERS = {
    "words": tr("Add a word or phrase"),
    "labels": tr("Add a field name"),
    "patterns": tr("Add a pattern"),
}


class HidePane(Pane):
    """A list of rows for each kind of entry.

    Edited here rather than in a text editor because the file is no use
    if nobody can find it -- and because an entry that would black out
    half the screen is worth catching while the user is looking at it,
    not on the next capture. Rows rather than a box per kind, so that
    catch lands on the entry it is about.
    """

    def __init__(self, config_dir: Path | None = None):
        super().__init__(config_dir)
        stored = setup_desktop.load_hide_list(config_dir)
        self.lists: dict[str, HideListSection] = {}
        for section, title, note in tokens.HIDE_LIST_FIELDS:
            hide_list = HideListSection(
                title, note, _PLACEHOLDERS[section], stored.get(section, [])
            )
            hide_list.changed.connect(self._on_edited)
            self.lists[section] = hide_list
        self.file = mono_field(
            str(setup_desktop.hide_list_path(config_dir)), tr("Hide list file"), read_only=True
        )
        # Checked before anything is edited: a hand-edited file can already
        # hold an entry Save will refuse, and its row should say so now
        # rather than when Save does.
        self._refresh_complaints()
        self._lay_out()

    def _lay_out(self) -> None:
        faint = tokens.Win.TEXT_FAINT
        rows: list[QWidget | None] = []
        for hide_list in self.lists.values():
            rows += [hide_list, None]
        self._fill(
            SectionHeading(tr("Your own list")),
            note_label(
                tr(
                    "Snipux already finds cards, keys, emails and the values next "
                    "to labels like Password. Add the things only you know are "
                    "sensitive."
                ),
                faint,
            ),
            None,
            *rows,
            SectionHeading(tr("Where it is kept")),
            note_label(
                tr(
                    "The same list as a plain text file -- edit it here, or by "
                    "hand, or copy it to another machine."
                ),
                faint,
            ),
            self.file,
        )

    def _on_edited(self) -> None:
        self.edited.emit()
        self._refresh_complaints()

    def _entries(self) -> dict[str, list[str]]:
        return {section: hide_list.entries() for section, hide_list in self.lists.items()}

    def _refresh_complaints(self) -> None:
        for section, hide_list in self.lists.items():
            hide_list.set_complaints(_complaints_by_entry(section, hide_list.entries()))

    def values(self) -> dict:
        return {"hide_list": self._entries()}

    def refusal(self) -> tuple[str, str] | None:
        """Saving a list that cannot work, and only finding out on the next
        capture, is the failure this check exists to prevent."""
        complaints = _complaints(self._entries())
        if not complaints:
            return None
        return (
            tr("Check your hide list"),
            tr("Snipux cannot use these lines:") + "\n\n" + "\n".join(complaints),
        )

    def write(self, name: str, value, before) -> str:
        saved = setup_desktop.save_hide_list(
            value["words"], value["labels"], value["patterns"], self._config_dir
        )
        return "" if saved else self.cannot_write()


def _complaints(entries: dict[str, list[str]]) -> list[str]:
    return setup_desktop.validate_hide_list(
        entries["words"], entries["labels"], entries["patterns"]
    )


def _complaints_by_entry(section: str, entries: list[str]) -> dict[str, str]:
    """`validate_hide_list`'s complaints about one section's entries, keyed by
    the entry each is about.

    Each entry is validated on its own, rather than the whole list at once
    with each complaint matched back to an entry by the quote in it. A
    complaint is about a single line either way, and this way no entry's
    text can be mistaken for the quote of another.
    """
    by_entry: dict[str, str] = {}
    for line in entries:
        entry = line.strip()
        if not entry or entry in by_entry:
            continue
        lists: dict[str, list[str]] = {name: [] for name in setup_desktop.HIDE_LIST_SECTIONS}
        lists[section] = [entry]
        complaints = _complaints(lists)
        if complaints:
            by_entry[entry] = "\n".join(complaints)
    return by_entry
