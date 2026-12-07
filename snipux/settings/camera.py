"""The camera bubble's rows on the Saving page: which camera, how big, and
whether it is mirrored.

The same stored values the recording bar's camera menu and the bubble's
own menu read and write, so none of the three can disagree.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QWidget

from .. import camera, platform, setup_desktop
from ..design import tokens
from ..i18n import tr
from .rows import ControlRow, SwitchRow
from .select import Select

_NOTE = tr("Shows you in a round bubble in a corner of the recording. Drag it to move it.")
_WAYLAND_NOTE = tr(
    "Shows you in a round bubble in a corner of the recording. Drag it to move it. "
    "This desktop chooses where it opens, and other windows may cover it."
)


class CameraRows:
    def __init__(self, config_dir: Path | None):
        self.camera = Select(
            _camera_options(setup_desktop.load_recording_camera(config_dir)),
            setup_desktop.load_recording_camera(config_dir),
        )
        self.size = Select(
            [(size, label, None) for size, label, _diameter in tokens.CAMERA_BUBBLE_SIZES],
            setup_desktop.load_camera_bubble_size(config_dir),
        )
        self.mirror = SwitchRow(
            tr("Mirror the camera"),
            tr("As in a mirror, the way people are used to seeing themselves."),
            setup_desktop.load_camera_mirror(config_dir),
        )

    def rows(self) -> list[QWidget]:
        note = _NOTE if platform.current.places_windows() else _WAYLAND_NOTE
        return [
            ControlRow(tr("Camera in recordings"), note, self.camera),
            ControlRow(tr("Camera size"), "", self.size),
            self.mirror,
        ]

    def connect_edited(self, edited) -> None:
        self.camera.changed.connect(edited)
        self.size.changed.connect(edited)
        self.mirror.switch.toggled.connect(edited)

    def values(self) -> dict:
        return {
            "recording_camera": self.camera.value(),
            "camera_bubble_size": self.size.value(),
            "camera_mirror": self.mirror.switch.isChecked(),
        }


def _camera_options(chosen: str) -> list[tuple[str, str, None]]:
    """Off, and every camera there is. One that was chosen and is not
    plugged in now is still listed, so the page shows what is stored rather
    than "Off", which it is not."""
    found = camera.available_cameras()
    options = [("", tr("Off"), None)] + [(each.id, each.name, None) for each in found]
    if chosen and all(each.id != chosen for each in found):
        options.append((chosen, tr("Not connected"), None))
    return options
