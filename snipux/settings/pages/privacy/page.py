"""The Privacy page: what Hide sensitive finds by itself, and the user's own
hide list."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEvent, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog

from .... import setup_desktop
from ....i18n import tr
from ....winchrome import open_filter
from ... import kit
from ...page import Page
from .entries import EntryBlock
from .filerow import FileRow
from .kinds import KINDS, refusal


class PrivacyPage(Page):
    identifier = "privacy"
    name = tr("Privacy")
    summary = tr("What Hide sensitive blurs out of a snip.")
    icon = "eyeOff"
    search = (
        tr("Words to hide"),
        tr("Field names"),
        tr("Patterns (regex)"),
        tr("hide-list.txt"),
        tr("Hide sensitive"),
    )

    def build(self) -> None:
        self.section(tr("Always hidden"), AlwaysHidden())
        self.blocks: dict[str, EntryBlock] = {}
        for kind in KINDS:
            block = EntryBlock(kind)
            block.add_requested.connect(
                lambda entry, section=kind.section: self._add_entry(section, entry)
            )
            block.many_added.connect(
                lambda entries, section=kind.section: self._add_entries(section, entries)
            )
            block.many_removed.connect(
                lambda entries, section=kind.section: self._remove_entries(section, entries)
            )
            block.file_wanted.connect(
                lambda section=kind.section: self._bring_in(section)
            )
            block.file_asked.connect(
                lambda section=kind.section: self._save_out(section)
            )
            self.blocks[kind.section] = block
        self.file = FileRow(setup_desktop.hide_list_path(self.config_dir))
        self.file.open_button.clicked.connect(self._open_file)
        self.section(tr("Your own list"), kit.Card(*self.blocks.values(), self.file))
        self._show(setup_desktop.load_hide_list(self.config_dir))

    def event(self, event) -> bool:
        # Coming back from editing the file by hand.
        back = (QEvent.Type.Show, QEvent.Type.WindowActivate)
        if event.type() in back and hasattr(self, "file"):
            self._show(setup_desktop.load_hide_list(self.config_dir))
        return super().event(event)

    def _show(self, lists: dict[str, list[str]]) -> None:
        for section, block in self.blocks.items():
            block.set_entries(lists[section])

    def _add_entry(self, section: str, entry: str) -> None:
        if self._add_entries(section, [entry]):
            self.blocks[section].field.clear()
            self.blocks[section].check_draft()

    def _add_entries(self, section: str, entries: list[str]) -> bool:
        """Those that can be, in one go: a pasted list, or a file of them."""
        fresh = [entry for entry in dict.fromkeys(entries) if entry and not refusal(section, entry)]
        return self._change(
            section, lambda before: [*before, *(each for each in fresh if each not in before)]
        )

    def _remove_entries(self, section: str, entries: list[str]) -> None:
        gone = set(entries)
        self._change(section, lambda before: [kept for kept in before if kept not in gone])

    def _bring_in(self, section: str) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Add from a file"), "", open_filter(tr("Text files"), (".txt", ".csv"))
        )
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
        except OSError as error:
            self.writer.failed.emit(str(error))
            return
        self._add_entries(section, [line.strip() for line in text.splitlines()])

    def _save_out(self, section: str) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save to a file"), f"{section}.txt", open_filter(tr("Text files"), (".txt",))
        )
        if not path:
            return
        entries = self.blocks[section].entries or []
        try:
            Path(path).write_text("\n".join(entries) + "\n", encoding="utf-8")
        except OSError as error:
            self.writer.failed.emit(str(error))

    def _change(self, section: str, edit: Callable[[list[str]], list[str]]) -> bool:
        # Read again first: the file may have been edited by hand since the
        # page was drawn, and writing what it showed would undo that.
        lists = setup_desktop.load_hide_list(self.config_dir)
        lists[section] = edit(lists[section])
        saved = self._write(lists)
        if saved:
            self._show(lists)
        return saved

    def _write(self, lists: dict[str, list[str]]) -> bool:
        return self.apply(
            "hide_list",
            lambda: setup_desktop.save_hide_list(
                lists["words"], lists["labels"], lists["patterns"], self.config_dir
            ),
        )

    def _open_file(self) -> None:
        path = setup_desktop.hide_list_path(self.config_dir)
        # Nothing added yet means no file, and there is nothing to open.
        if not path.exists() and not self._write(setup_desktop.load_hide_list(self.config_dir)):
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.writer.failed.emit(tr("Could not open the file."))


class AlwaysHidden(kit.Card):
    """What Hide sensitive finds without being told."""

    def __init__(self):
        super().__init__(padding=(16, 18))
        self.things = (
            ("card", tr("Card numbers")),
            ("key", tr("API keys")),
            ("mail", tr("Email addresses")),
            ("lock", tr("Values next to “Password”")),
        )
        tags = [kit.Tag(text) for _icon, text in self.things]
        self.add(kit.Flow(*tags, spacing=8))
