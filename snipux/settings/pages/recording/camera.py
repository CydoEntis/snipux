"""The camera bubble: which camera, how big, and whether it is mirrored.

The same stored values the recording bar's camera menu and the bubble's own
menu read and write.
"""

from __future__ import annotations

from .... import camera, platform, setup_desktop
from ....design import tokens
from ....i18n import tr
from ... import kit


class CameraGroup:
    def __init__(self, page):
        chosen = setup_desktop.load_recording_camera(page.config_dir)
        self.camera = kit.Dropdown(_cameras(chosen), chosen, tr("Camera in recordings"))
        self.size = kit.Segmented(
            [("auto", tr("Auto"))]
            + [(size, label) for size, label, _diameter in tokens.CAMERA_BUBBLE_SIZES],
            setup_desktop.load_camera_bubble_size(page.config_dir),
            tr("Camera size"),
        )
        self.shape = kit.Segmented(
            [(shape, label) for shape, label in tokens.CAMERA_BUBBLE_SHAPES],
            setup_desktop.load_camera_bubble_shape(page.config_dir),
            tr("Camera shape"),
        )
        self.mirror = kit.ToggleRow(
            tr("Mirror the camera"),
            tr("As in a mirror, the way people are used to seeing themselves."),
            setup_desktop.load_camera_mirror(page.config_dir),
        )
        page.bind(self.camera, "recording_camera")
        page.bind(self.size, "camera_bubble_size")
        page.bind(self.shape, "camera_bubble_shape")
        page.bind(self.mirror, "camera_mirror")
        self.camera_row = kit.SettingRow(tr("Camera in recordings"), _note(), self.camera)
        page.section(tr("Camera"), kit.Card(
            self.camera_row,
            kit.SettingRow(tr("Camera size"), "", self.size),
            kit.SettingRow(tr("Camera shape"), "", self.shape),
            self.mirror,
        ))


def _note() -> str:
    if platform.current.places_windows():
        return tr("Shows you in a round bubble in a corner of the recording. Drag it to move it.")
    return tr(
        "Shows you in a round bubble in a corner of the recording. Drag it to move it. "
        "This desktop chooses where it opens, and other windows may cover it."
    )


def _cameras(chosen: str) -> list[tuple[str, str]]:
    """Off, and every camera there is. One that was chosen and is not
    plugged in now is still listed, so the page does not say "Off"."""
    found = camera.available_cameras()
    options = [("", tr("Off"))] + [(each.id, each.name) for each in found]
    if chosen and all(each.id != chosen for each in found):
        options.append((chosen, tr("Not connected")))
    return options
