"""The Recording page."""

from __future__ import annotations

from .... import setup_desktop
from ....i18n import tr
from ... import kit
from ...page import Page
from .camera import CameraGroup
from .capture import CaptureGroup
from .clickring import ClickRingGroup
from .finish import FinishGroup
from .replay import ReplayGroup, replay_buffer
from .replaysaving import ReplaySavingGroup


class RecordingPage(Page):
    identifier = "recording"
    name = tr("Recordings")
    summary = tr("What gets captured, and what happens when you stop.")
    icon = "record"
    search = (
        tr("When a recording finishes"),
        tr("Trim editor"),
        tr("Format: video or GIF"),
        tr("Frame rate"),
        tr("Show the cursor"),
        tr("Record clicks"),
        tr("Record keys pressed"),
        tr("Click ring"),
        tr("Camera in recordings"),
        tr("Camera size"),
        tr("Mirror the camera"),
        tr("Recordings folder"),
        tr("Recording filename"),
        tr("Instant replay"),
        tr("Keep the last"),
        tr("Save replays to"),
        tr("When a replay is saved"),
        tr("Delete old replays automatically"),
    )

    def build(self) -> None:
        self.finish = FinishGroup(self, self._show_extension)
        self.capture = CaptureGroup(self)
        self.click_ring = ClickRingGroup(self)
        self.camera = CameraGroup(self)
        self.saving = self._build_saving()
        self.replay = ReplayGroup(self, replay_buffer())
        self.replay_saving = ReplaySavingGroup(self)

    def _build_saving(self) -> kit.SavingBlock:
        block = kit.SavingBlock(
            setup_desktop.load_recording_folder(self.config_dir),
            setup_desktop.load_recording_filename_pattern(self.config_dir),
            self.finish.extension,
            dialog_title=tr("Save recordings to"),
            folder_label=tr("Recordings folder"),
            filename_label=tr("Recording filename"),
        )
        self.bind_saving(block, "recording_folder", "recording_filename_pattern")
        self.section(tr("Saving"), block)
        return block

    def _show_extension(self, extension: str) -> None:
        self.saving.set_extension(extension)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.replay_saving.refresh()

    def restyle(self) -> None:
        self.click_ring.restyle()
