"""One kind of entry on the Hide sensitive page."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout, QWidget

from ..design import tokens
from ..i18n import tr
from ..winchrome import SecondaryButton, mono_font, ui_font, scrollbar_style
from .entrylist import EntryList
from .style import field_style
from .text import note_label


class HideListSection(QWidget):
    """One kind of entry on the Hide sensitive page: its title, what it
    does, and its entries as an `EntryList` -- or, on request, as text.

    Text stays for the one job rows are worse at: pasting many entries at
    once, or copying the lot to another machine. Both show the same
    entries, so swapping between them is not an edit; typing in the text
    is.
    """

    changed = Signal()

    def __init__(
        self,
        title: str,
        note: str,
        placeholder: str,
        entries: list[str],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(tokens.WinMetric.FIELD_GAP)
        column.addLayout(self._build_heading(title))
        column.addWidget(note_label(note, tokens.Win.TEXT_FAINT))

        self.rows = EntryList(placeholder)
        self.rows.set_entries(entries)
        self.rows.changed.connect(self.changed)
        column.addWidget(self.rows)

        self.text = self._build_text(title)
        column.addWidget(self.text)

        # The rows carry their own complaints. This is only for while the
        # entries are text, when there is no row to put one on.
        self.complaints = note_label("", tokens.Win.ERR_FG)
        self.complaints.setTextFormat(Qt.TextFormat.PlainText)
        self.complaints.hide()
        column.addWidget(self.complaints)

    def _build_heading(self, title: str) -> QHBoxLayout:
        metric = tokens.WinMetric
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(metric.ENTRY_GAP)
        heading = QLabel(title)
        heading.setFont(ui_font(12.5, 600))
        heading.setStyleSheet(f"color: {tokens.Win.TEXT_PRIMARY};")
        row.addWidget(heading, 1)
        self.as_text = SecondaryButton(tr("Edit as text"))
        self.as_text.setCheckable(True)
        self.as_text.setFont(ui_font(11, 500))
        self.as_text.setFixedHeight(metric.HIDE_TOGGLE_H)
        self.as_text.toggled.connect(self._show_as_text)
        row.addWidget(self.as_text)
        return row

    def _build_text(self, title: str) -> QPlainTextEdit:
        text = QPlainTextEdit()
        text.setAccessibleName(title)
        text.setFont(mono_font(12))
        text.setFixedHeight(tokens.WinMetric.HIDE_TEXT_H)
        text.setStyleSheet(
            field_style().replace("QLineEdit", "QPlainTextEdit") + scrollbar_style()
        )
        text.textChanged.connect(self.changed)
        text.hide()
        return text

    def is_text(self) -> bool:
        return self.as_text.isChecked()

    def entries(self) -> list[str]:
        """The entries as they stand -- read from the text while it is
        showing, so Save writes what was pasted without anyone having to
        swap back first."""
        if self.is_text():
            return self.text.toPlainText().splitlines()
        return self.rows.entries()

    def set_complaints(self, by_entry: dict[str, str]) -> None:
        self.rows.set_problems(by_entry)
        self.complaints.setText("\n".join(by_entry.values()))
        self.complaints.setVisible(self.is_text() and bool(by_entry))

    def _show_as_text(self, as_text: bool) -> None:
        if as_text:
            # Signals held while it is filled: the same entries appearing in
            # the box is not the user typing, and must not mark Settings
            # dirty.
            self.text.blockSignals(True)
            self.text.setPlainText("\n".join(self.rows.entries()))
            self.text.blockSignals(False)
        else:
            self.rows.set_entries(self.text.toPlainText().splitlines())
        self.rows.setVisible(not as_text)
        self.text.setVisible(as_text)
        self.complaints.setVisible(as_text and bool(self.complaints.text()))
        self.as_text.setText(tr("Edit as list") if as_text else tr("Edit as text"))
