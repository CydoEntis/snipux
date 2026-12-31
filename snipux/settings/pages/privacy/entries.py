"""One kind of entry: its tags, and a field to add another."""

from __future__ import annotations

import html

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ....i18n import tr
from ... import kit
from ...kit import palette
from .kinds import Kind, complaints, refusal


class EntryBlock(QWidget):
    """It asks for a change and shows what it is given: the page owns the
    file."""

    add_requested = Signal(str)
    many_added = Signal(list)
    many_removed = Signal(list)
    # A file of them to add, and one to keep them in.
    file_wanted = Signal()
    file_asked = Signal()

    def __init__(self, kind: Kind):
        super().__init__()
        self.kind = kind
        self.entries: list[str] | None = None
        self.tags: list[kit.Tag] = []
        column = QVBoxLayout(self)
        column.setContentsMargins(
            palette.ROW_PAD_H, palette.ROW_PAD_V, palette.ROW_PAD_H, palette.ROW_PAD_V
        )
        column.setSpacing(10)
        column.addLayout(self._build_words())
        self.flow = kit.Flow()
        column.addWidget(self.flow)
        # About entries already in the file, which only a hand edit makes.
        self.problems = kit.warning()
        column.addWidget(self.problems)
        column.addLayout(self._build_adder())
        self.error = kit.warning()
        self.error.hide()
        column.addWidget(self.error)

    def _build_words(self) -> QVBoxLayout:
        words = QVBoxLayout()
        words.setSpacing(2)
        self.title = kit.label(self.kind.title)
        words.addWidget(self.title)
        words.addWidget(kit.description(self.kind.note))
        return words

    def _build_adder(self) -> QHBoxLayout:
        self.field = kit.TextField(mono=self.kind.mono, placeholder=self.kind.placeholder)
        self.field.textChanged.connect(self.check_draft)
        self.field.returnPressed.connect(self._submit)
        self.add_button = kit.Button(tr("Add"))
        self.add_button.setEnabled(False)
        self.add_button.clicked.connect(self._submit)
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(self.field, 1)
        line.addWidget(self.add_button)
        return line

    def set_entries(self, entries: list[str]) -> None:
        if entries == self.entries:
            return
        self.entries = list(entries)
        count = (
            f'<span style="color:{palette.TEXT_2}; font-weight:400">· {len(entries)}</span>'
        )
        self.title.setText(f"{html.escape(self.kind.title)} {count}")
        self._show_tags()
        wrong = complaints(self.kind.section, entries)
        self.problems.setText("\n".join(wrong))
        self.problems.setVisible(bool(wrong))

    def _show_tags(self) -> None:
        self.flow.clear()
        self.tags = []
        for entry in self.entries:
            tag = kit.Tag(entry, removable=True, mono=self.kind.mono)
            tag.removed.connect(self._on_removed)
            self.tags.append(tag)
            self.flow.add(tag)
        self.flow.setVisible(bool(self.entries))

    def _on_removed(self, entry: str) -> None:
        self.many_removed.emit([entry])

    def check_draft(self) -> None:
        draft = self.field.text()
        why = refusal(self.kind.section, draft)
        self.error.setText(why)
        self.error.setVisible(bool(why))
        self.add_button.setEnabled(bool(draft.strip()) and not why)

    def _submit(self) -> None:
        entry = self.field.text().strip()
        if entry and entry not in self.entries and not refusal(self.kind.section, entry):
            self.add_requested.emit(entry)
