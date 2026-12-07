"""The camera bubble a recording can carry: the user's face in a round window
in a corner of what is being recorded, so it ends up in the video.

`CameraBubble` is the window, `CameraFeed` the camera behind it, and
`devices` the only place QtMultimedia is touched -- inside functions, so
loading this package does not load it. `app/recorder/camera.py` decides
when the bubble is up.
"""

from . import devices
from .bubble import CameraBubble, diameter_of
from .devices import Camera, pick
from .feed import CameraFeed
from .placement import bubble_top_left


def available_cameras() -> list[Camera]:
    """Every camera there is, the system's default first. Looked up through
    `devices` each time, which is what a test replaces."""
    return devices.list_cameras()


__all__ = [
    "Camera",
    "CameraBubble",
    "CameraFeed",
    "available_cameras",
    "bubble_top_left",
    "diameter_of",
    "pick",
]
