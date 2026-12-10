"""What happens when a recording stops, and whether it ends up a GIF.

Both are the one stored key, `recording_after`: "gif" is a destination of its
own that always saves. So GIF shows as "Save to the folder", and picking
either other destination goes back to MP4.
"""

from __future__ import annotations

from typing import Callable

from .... import platform, setup_desktop
from ....i18n import tr
from ... import kit

_NAME = "recording_after"
_VIDEO_NAMES = {"mp4": "MP4", "webm": "WebM"}


class FinishGroup:
    """`on_extension` is told the new kind of file when the format changes."""

    def __init__(self, page, on_extension: Callable[[str], None]):
        self._page = page
        self._on_extension = on_extension
        stored = setup_desktop.load_recording_after(page.config_dir)
        gif = stored == "gif"
        self._video = platform.current.recording_extension()
        # What video goes back to after a visit to GIF.
        self._video_after = "save" if gif else stored
        self.after = kit.OptionList(
            _destinations(), self._video_after, tr("When a recording finishes")
        )
        self.format = kit.Segmented(
            [("video", _VIDEO_NAMES.get(self._video, self._video)), ("gif", "GIF")],
            "gif" if gif else "video",
            tr("Format"),
        )
        self.format_row = kit.SettingRow(tr("Format"), self._format_note(), self.format)
        self.after.changed.connect(self._after_chosen)
        self.format.changed.connect(self._format_chosen)
        page.section(
            tr("When a recording finishes"), self.after, kit.Card(self.format_row)
        )

    @property
    def extension(self) -> str:
        return "gif" if self.format.value() == "gif" else self._video

    def _after_chosen(self, after: str) -> None:
        self._video_after = after
        self.format.set_value("video")
        self._show_format()
        self._page.save(_NAME, after)

    def _format_chosen(self, chosen: str) -> None:
        gif = chosen == "gif"
        self.after.set_value("save" if gif else self._video_after)
        self._show_format()
        self._page.save(_NAME, "gif" if gif else self._video_after)

    def _show_format(self) -> None:
        self.format_row.set_description(self._format_note())
        self._on_extension(self.extension)

    def _format_note(self) -> str:
        if self.extension == "gif":
            return tr(
                "Silent and loops. Gets big past about 10 seconds. Always saved to the folder."
            )
        if self.extension == "webm":
            return tr("Small files with sound. Plays in any browser.")
        return tr("Small files with sound. Plays anywhere.")


def _destinations() -> list[tuple[str, str, str]]:
    return [
        ("instant", tr("Copy to the clipboard"),
         tr("Kept nowhere else. Paste it somewhere that accepts a file.")),
        ("save", tr("Save to the folder"),
         tr("Moved into your recordings folder, named as below.")),
        ("open", tr("Save, then open the trim editor"),
         tr("Play it back, cut the dead air off either end, export.")),
    ]

