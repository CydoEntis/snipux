"""What happens when a recording stops, and whether it ends up a GIF.

Both are the one stored key, `recording_after`: "gif" is a destination of its
own that always saves. So GIF shows as "Save to the folder", and picking
either other destination goes back to MP4.
"""

from __future__ import annotations

from typing import Callable

from .... import setup_desktop
from ....i18n import tr
from ... import kit

_NAME = "recording_after"


class FinishGroup:
    """`on_extension` is told "mp4" or "gif" when the format changes."""

    def __init__(self, page, on_extension: Callable[[str], None]):
        self._page = page
        self._on_extension = on_extension
        stored = setup_desktop.load_recording_after(page.config_dir)
        gif = stored == "gif"
        # What MP4 goes back to after a visit to GIF.
        self._video_after = "save" if gif else stored
        self.after = kit.OptionList(
            _destinations(), self._video_after, tr("When a recording finishes")
        )
        self.format = kit.Segmented(
            [("mp4", "MP4"), ("gif", "GIF")], "gif" if gif else "mp4", tr("Format")
        )
        self.format_row = kit.SettingRow(tr("Format"), _format_note(gif), self.format)
        self.after.changed.connect(self._after_chosen)
        self.format.changed.connect(self._format_chosen)
        page.section(
            tr("When a recording finishes"), self.after, kit.Card(self.format_row)
        )

    @property
    def extension(self) -> str:
        return self.format.value()

    def _after_chosen(self, after: str) -> None:
        self._video_after = after
        self.format.set_value("mp4")
        self._show_format()
        self._page.save(_NAME, after)

    def _format_chosen(self, chosen: str) -> None:
        gif = chosen == "gif"
        self.after.set_value("save" if gif else self._video_after)
        self._show_format()
        self._page.save(_NAME, "gif" if gif else self._video_after)

    def _show_format(self) -> None:
        self.format_row.set_description(_format_note(self.extension == "gif"))
        self._on_extension(self.extension)


def _destinations() -> list[tuple[str, str, str]]:
    return [
        ("instant", tr("Copy to the clipboard"),
         tr("Kept nowhere else. Paste it somewhere that accepts a file.")),
        ("save", tr("Save to the folder"),
         tr("Moved into your recordings folder, named as below.")),
        ("open", tr("Save, then open the trim editor"),
         tr("Play it back, cut the dead air off either end, export.")),
    ]


def _format_note(gif: bool) -> str:
    if gif:
        return tr("Silent and loops. Gets big past about 10 seconds. Always saved to the folder.")
    return tr("Small files with sound. Plays anywhere.")
