"""The Editor page: what an export is and where it goes, and how the window
is laid out."""

from __future__ import annotations

from .... import setup_desktop
from ....design import tokens
from ....i18n import tr
from ... import kit
from ...page import Page
from ..messages import toast_row
from .folder import ExportFolderRow

_QUALITY_NOTES = {
    "best": tr("The closest to what you recorded. The largest files."),
    "balanced": tr("Looks the same to most eyes, at a sensible size."),
    "small": tr("Easy to send. Fine text may look a little soft."),
}


class EditingPage(Page):
    identifier = "editing"
    name = tr("Editor")
    summary = tr("What an export is, where it goes, and how the window is laid out.")
    icon = "scissors"
    search = (
        tr("Export format"),
        tr("Export quality"),
        tr("Ask where to save each time"),
        tr("Folder for exports"),
        tr("Export name"),
        tr("After an export"),
        tr("List of files"),
        tr("Where messages show"),
        tr("Keys in the video editor"),
    )

    def build(self) -> None:
        self.section(tr("Exporting"), kit.Card(self._format_row(), self._quality_row()))
        self.section(
            tr("The file"),
            kit.Card(
                self._ask_row(), self._folder_row(), self._ending_row(), self._after_row()
            ),
        )
        self.section(tr("Window"), kit.Card(self._list_row(), toast_row(self)))
        self.section(tr("Keys in the video editor"), kit.Card(*_key_rows()))

    def _format_row(self) -> kit.SettingRow:
        self.format = kit.Segmented(
            [("mp4", "MP4"), ("webm", "WebM"), ("gif", "GIF")],
            setup_desktop.load_export_format(self.config_dir), tr("Export format"),
        )
        self.bind(self.format, "export_format")
        return kit.SettingRow(
            tr("Export format"),
            tr("What the Export button makes. Its menu still has the others."), self.format,
        )

    def _quality_row(self) -> kit.SettingRow:
        quality = setup_desktop.load_export_quality(self.config_dir)
        self.quality = kit.Segmented(
            [("small", tr("Small")), ("balanced", tr("Balanced")), ("best", tr("Best"))],
            quality, tr("Export quality"),
        )
        self.bind(self.quality, "export_quality")
        row = kit.SettingRow(tr("Export quality"), _QUALITY_NOTES[quality], self.quality)
        self.quality.changed.connect(lambda value: row.set_description(_QUALITY_NOTES[value]))
        # A GIF has one: 15 pictures a second, 640 across.
        row.setEnabled(self.format.value() != "gif")
        self.format.changed.connect(lambda value: row.setEnabled(value != "gif"))
        return row

    def _ask_row(self) -> kit.ToggleRow:
        self.ask = kit.ToggleRow(
            tr("Ask where to save each time"),
            tr("Export opens a window for the name and the folder. Off, it writes straight away."),
            setup_desktop.load_ask_where_to_export(self.config_dir),
        )
        self.bind(self.ask, "ask_where_to_export")
        return self.ask

    def _folder_row(self) -> ExportFolderRow:
        self.folder = ExportFolderRow(setup_desktop.load_export_folder(self.config_dir))
        self.bind(self.folder, "export_folder")
        return self.folder

    def _ending_row(self) -> kit.SettingRow:
        self.ending = kit.TextField(
            setup_desktop.load_export_ending(self.config_dir),
            placeholder=tr("(trimmed) or (edited)"), name=tr("Export name"),
        )
        self.ending.setFixedWidth(200)
        self.ending.changed.connect(lambda text: self.save_later("export_ending", text))
        return kit.SettingRow(
            tr("Export name"),
            tr("The recording's own name with this after it. Left empty, it says what was done."),
            self.ending,
        )

    def _after_row(self) -> kit.SettingRow:
        self.after = kit.Dropdown(
            [("say", tr("Only say so")), ("folder", tr("Open its folder")),
             ("copy", tr("Copy the file"))],
            setup_desktop.load_after_export(self.config_dir), tr("After an export"),
        )
        self.bind(self.after, "after_export")
        return kit.SettingRow(
            tr("After an export"), tr("A message says that it is done either way."), self.after
        )

    def _list_row(self) -> kit.SettingRow:
        self.files = kit.Segmented(
            [(False, tr("List")), (True, tr("Grid"))],
            setup_desktop.load_editor_grid(self.config_dir), tr("List of files"),
        )
        self.bind(self.files, "editor_grid")
        return kit.SettingRow(
            tr("List of files"), tr("How the files beside the picture are shown."), self.files
        )


def _key_rows() -> list[kit.SettingRow]:
    return [
        kit.SettingRow(what[:1].upper() + what[1:], "", kit.KeyCombo(key))
        for key, what in tokens.PLAYER_SHORTCUTS.items()
    ]
