"""A list of short strings, a row for each."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..design import tokens
from ..i18n import tr
from ..winchrome import SecondaryButton, ui_font
from .entryrow import EntryRow
from .text import mono_field


class EntryList(QWidget):
    """A list of short strings edited as rows: one row per entry, each with
    its own remove control, and a field beneath for adding the next.

    Rows rather than lines in a textarea because an entry has its own
    mistakes -- a row can be told it is wrong, where a line in a box can
    only be listed somewhere underneath it.

    Entries are always trimmed, never blank and never repeated. The add
    field refuses a blank or a duplicate as it is typed, rather than
    accepting it here for a save to drop silently later.
    """

    changed = Signal()

    def __init__(self, placeholder: str, parent: QWidget | None = None):
        super().__init__(parent)
        metric = tokens.WinMetric
        self._rows: list[EntryRow] = []
        self._problems: dict[str, str] = {}

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(metric.ENTRY_ROW_GAP)
        self._row_column = QVBoxLayout()
        self._row_column.setContentsMargins(0, 0, 0, 0)
        self._row_column.setSpacing(metric.ENTRY_ROW_GAP)
        column.addLayout(self._row_column)

        self._add_field = mono_field("", placeholder)
        self._add_field.setPlaceholderText(placeholder)
        self._add_field.textChanged.connect(lambda _text: self._refresh_add())
        self._add_field.returnPressed.connect(self._add_typed)
        self._add_button = SecondaryButton(tr("Add"))
        self._add_button.clicked.connect(self._add_typed)
        add_row = QHBoxLayout()
        add_row.setContentsMargins(0, 0, 0, 0)
        add_row.setSpacing(metric.ENTRY_GAP)
        add_row.addWidget(self._add_field, 1)
        add_row.addWidget(self._add_button)
        column.addLayout(add_row)

        self._add_note = QLabel(tr("Already in the list."))
        self._add_note.setFont(ui_font(11.5, 400))
        self._add_note.setStyleSheet(f"color: {tokens.Win.WARN_FG};")
        self._add_note.hide()
        column.addWidget(self._add_note)

        self._refresh_add()

    def entries(self) -> list[str]:
        return [row.entry() for row in self._rows]

    def set_entries(self, entries: list[str]) -> None:
        """Replace every entry without emitting `changed`: seeding from what
        is stored is not an edit, the same split every other control in
        Settings keeps."""
        # Emptied before the old rows go: a row still open for editing
        # commits as it is hidden, and that commit must find nothing to
        # change rather than report an edit to a list being replaced.
        old, self._rows = self._rows, []
        for row in old:
            self._discard(row)
        for entry in entries:
            entry = entry.strip()
            if entry and entry not in self.entries():
                self._append(entry)
        self._refresh_add()

    def set_problems(self, problems: dict[str, str]) -> None:
        """Show `{entry: reason}` beneath the rows it names. Kept, not just
        applied, so a row added or edited into a named entry shows it too;
        an empty dict clears every row."""
        self._problems = dict(problems)
        for row in self._rows:
            row.set_problem(self._problems.get(row.entry()))

    def _append(self, entry: str) -> None:
        row = EntryRow(entry)
        row.edit_committed.connect(lambda text, r=row: self._commit_edit(r, text))
        row.remove_requested.connect(lambda r=row: self._remove(r))
        row.set_problem(self._problems.get(entry))
        self._rows.append(row)
        self._row_column.addWidget(row)

    def _discard(self, row: EntryRow) -> None:
        self._row_column.removeWidget(row)
        row.hide()
        row.deleteLater()

    def _add_typed(self) -> None:
        entry = self._add_field.text().strip()
        if not entry or entry in self.entries():
            # Left in the field, not cleared: a duplicate is most likely a
            # near-miss the user will want to correct rather than retype.
            return
        self._append(entry)
        self._add_field.clear()
        self.changed.emit()

    def _commit_edit(self, row: EntryRow, text: str) -> None:
        if row not in self._rows:
            return
        entry = text.strip()
        others = [r.entry() for r in self._rows if r is not row]
        if not entry or entry == row.entry() or entry in others:
            # Abandoned rather than applied. Clearing a row is not how an
            # entry is removed -- that is what its remove control is for --
            # and two rows with the same text could not be told apart by
            # `set_problems`.
            return
        row.set_entry(entry)
        row.set_problem(self._problems.get(entry))
        self._refresh_add()
        self.changed.emit()

    def _remove(self, row: EntryRow) -> None:
        if row not in self._rows:
            return
        self._rows.remove(row)
        self._discard(row)
        self._refresh_add()
        self.changed.emit()

    def _refresh_add(self) -> None:
        entry = self._add_field.text().strip()
        duplicate = bool(entry) and entry in self.entries()
        self._add_button.setEnabled(bool(entry) and not duplicate)
        self._add_note.setVisible(duplicate)
