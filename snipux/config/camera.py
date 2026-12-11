"""The camera bubble a recording can carry: which camera, how big, mirrored."""

from __future__ import annotations

from pathlib import Path

from ..design import tokens
from . import store


def load_recording_camera(config_dir: Path | None = None) -> str:
    """The id of the camera shown in recordings, or "" for none.

    Off until chosen: a recorder that turned the camera on by itself would
    be a worse surprise than one that turned on the microphone. Once chosen
    it stays chosen, the way the sound source does.
    """
    stored = store.read(config_dir).get("recording_camera")
    return stored if isinstance(stored, str) else ""


def save_recording_camera(camera_id: str, config_dir: Path | None = None) -> bool:
    return store.write("recording_camera", camera_id, config_dir)


def load_last_camera(config_dir: Path | None = None) -> str:
    """The camera that was last on, which turning it back on brings back."""
    stored = store.read(config_dir).get("recording_camera_last")
    return stored if isinstance(stored, str) else ""


def save_last_camera(camera_id: str, config_dir: Path | None = None) -> bool:
    return store.write("recording_camera_last", camera_id, config_dir)


def load_camera_bubble_shape(config_dir: Path | None = None) -> str:
    """One of `tokens.CAMERA_BUBBLE_SHAPES`."""
    valid = {identifier for identifier, _label in tokens.CAMERA_BUBBLE_SHAPES}
    return store.read_choice("camera_bubble_shape", valid, "circle", config_dir)


def save_camera_bubble_shape(shape: str, config_dir: Path | None = None) -> bool:
    return store.write("camera_bubble_shape", shape, config_dir)


def load_camera_bubble_size(config_dir: Path | None = None) -> str:
    """One of `tokens.CAMERA_BUBBLE_SIZES`, or "auto": sized to what is
    being recorded."""
    valid = {identifier for identifier, _label, _diameter in tokens.CAMERA_BUBBLE_SIZES}
    return store.read_choice("camera_bubble_size", valid | {"auto"}, "auto", config_dir)


def save_camera_bubble_size(size: str, config_dir: Path | None = None) -> bool:
    return store.write("camera_bubble_size", size, config_dir)


def load_camera_mirror(config_dir: Path | None = None) -> bool:
    """Mirrored unless turned off: people expect to see themselves as in a
    mirror, and an unmirrored face moves the wrong way as it is dragged
    about."""
    return store.read(config_dir).get("camera_mirror") is not False


def save_camera_mirror(mirrored: bool, config_dir: Path | None = None) -> bool:
    return store.write("camera_mirror", bool(mirrored), config_dir)
