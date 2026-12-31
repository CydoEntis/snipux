"""Where saved replays go, what is there now, what happens when one is saved,
and whether old ones are deleted."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QWidget

from .... import setup_desktop
from ....i18n import ntr, tr
from ....replay.saved import summary
from ... import kit
from .replaywords import after_options, cleanup_options, size_text


class ReplaySavingGroup:
    def __init__(self, page):
        self._page = page
        config_dir = page.config_dir
        self.folder_row = self._build_folder_row()
        self.after = kit.OptionList(
            after_options(), setup_desktop.load_replay_after(config_dir),
            tr("When a replay is saved"),
        )
        self.cleanup = kit.ToggleRow(
            tr("Delete old replays automatically"),
            tr("Only replays Snipux saved, in this folder. They go to the trash."),
            setup_desktop.load_replay_cleanup(config_dir),
        )
        self.days = kit.Segmented(
            cleanup_options(), setup_desktop.load_replay_cleanup_days(config_dir),
            tr("Older than"),
        )
        self.days_row = kit.SettingRow(tr("Older than"), "", self.days)
        page.bind(self.after, "replay_after")
        page.bind(self.days, "replay_cleanup_days")
        self.cleanup.changed.connect(self._cleanup_changed)
        self._show_days()
        page.section(tr("Saving replays"), kit.Card(self.folder_row), self.after,
                     kit.Card(self.cleanup, self.days_row))
        self.refresh()

    def _build_folder_row(self) -> kit.SettingRow:
        self.open_button = kit.Button(tr("Open folder"), small=True, icon="folder")
        self.change_button = kit.Button(tr("Change…"), small=True, icon="pen")
        self.open_button.clicked.connect(self._open_folder)
        self.change_button.clicked.connect(self._change_folder)
        buttons = QWidget()
        line = QHBoxLayout(buttons)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(self.open_button)
        line.addWidget(self.change_button)
        return kit.SettingRow(tr("Save replays to"), "", buttons)

    def folder(self) -> Path:
        return setup_desktop.load_replay_folder(self._page.config_dir)

    def refresh(self) -> None:
        """What is in the folder now: read when the page is shown."""
        folder = self.folder()
        count, size = summary(setup_desktop.load_saved_replays(self._page.config_dir), folder)
        there = ntr("{n} replay", "{n} replays", count)
        if count:
            there = f"{there} · {size_text(size)}"
        self.folder_row.set_description(f"{folder}\n{there}")

    def _open_folder(self) -> None:
        folder = self.folder()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _change_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self.folder_row.window(), tr("Save replays to"), str(self.folder())
        )
        if chosen:
            self._page.save("replay_folder", chosen)
            self.refresh()

    def _cleanup_changed(self, on: bool) -> None:
        self._page.save("replay_cleanup", on)
        self._show_days()

    def _show_days(self) -> None:
        self.days_row.setEnabled(self.cleanup.value())
