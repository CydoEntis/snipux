"""The Recording page."""

from __future__ import annotations

from ....i18n import tr
from ...page import Page


class RecordingPage(Page):
    identifier = "recording"
    name = tr("Recording")
    summary = tr("What gets captured, and what happens when you stop.")
    icon = "record"
    search = (
        tr("When a recording finishes"),
        tr("Trim editor"),
        tr("Format: MP4 or GIF"),
        tr("Frame rate"),
        tr("Show the cursor"),
        tr("Record clicks"),
        tr("Record keys pressed"),
        tr("Click ring"),
        tr("Camera in recordings"),
        tr("Recordings folder"),
        tr("Recording filename"),
    )

    def build(self) -> None:
        pass
