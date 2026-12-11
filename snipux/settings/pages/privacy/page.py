"""The Privacy page: what Hide sensitive finds by itself, and the user's own
hide list."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEvent, QUrl
from PySide6.QtGui import QDesktopServices

from .... import setup_desktop
from ....i18n import tr
from ... import kit
from ...page import Page
from .entries import EntryBlock
from .filerow import FileRow
from .kinds import KINDS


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
        self.section(tr("Always hidden"), _always_hidden())
        self.blocks: dict[str, EntryBlock] = {}
        for kind in KINDS:
            block = EntryBlock(kind)
            block.add_requested.connect(
                lambda entry, section=kind.section: self._add_entry(section, entry)
            )
            block.remove_requested.connect(
                lambda entry, section=kind.section: self._remove_entry(section, entry)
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
        def add(entries: list[str]) -> list[str]:
            return entries if entry in entries else [*entries, entry]

        if self._change(section, add):
            self.blocks[section].field.clear()
            self.blocks[section].check_draft()

    def _remove_entry(self, section: str, entry: str) -> None:
        self._change(section, lambda entries: [kept for kept in entries if kept != entry])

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


def _always_hidden() -> kit.Card:
    found = (
        tr("Card numbers"),
        tr("API keys"),
        tr("Email addresses"),
        tr("Values next to “Password”"),
    )
    return kit.Card(kit.Flow(*[kit.Tag(text) for text in found], spacing=8), padding=(16, 18))
