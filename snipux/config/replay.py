"""Instant replay: whether it runs, what it keeps, and where saves go.

Off unless the user turns it on: nothing is recorded in the background by
default.
"""

from __future__ import annotations

from pathlib import Path

from . import store
from .saving import load_recording_folder

KEEP_CHOICES = (30, 60, 180, 300, 600, 900, 1800, 2700, 3600)
KEEP_DEFAULT = 1800
RESOLUTIONS = ("native", "1080", "720")
RESOLUTION_DEFAULT = "1080"
# 0 is "Match the monitor" (`recording.frame_rate.MATCH_MONITOR`).
FRAME_RATES = (30, 60, 0)
FRAME_RATE_DEFAULT = 30
QUALITIES = ("low", "medium", "high")
QUALITY_DEFAULT = "medium"
SOUNDS = ("off", "system", "mic", "both")
SOUND_DEFAULT = "system"
# What happens when the replay shortcut is pressed.
AFTER_CHOICES = ("save", "open", "ask")
AFTER_DEFAULT = "save"
CLEANUP_DAYS = (7, 30, 90)
CLEANUP_DAYS_DEFAULT = 30
# The subfolder of the recordings folder replays go to unless one is chosen.
REPLAYS_SUBFOLDER = "Replays"


def load_replay_enabled(config_dir: Path | None = None) -> bool:
    return store.read(config_dir).get("replay_enabled") is True


def save_replay_enabled(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("replay_enabled", bool(enabled), config_dir)


def _read_number(key: str, choices: tuple[int, ...], default: int, config_dir) -> int:
    stored = store.read(config_dir).get(key)
    is_number = isinstance(stored, int) and not isinstance(stored, bool)
    return stored if is_number and stored in choices else default


def load_replay_keep(config_dir: Path | None = None) -> int:
    """Seconds: 30, then whole minutes up to an hour."""
    return _read_number("replay_keep", KEEP_CHOICES, KEEP_DEFAULT, config_dir)


def save_replay_keep(seconds: int, config_dir: Path | None = None) -> bool:
    return store.write("replay_keep", int(seconds), config_dir)


def load_replay_resolution(config_dir: Path | None = None) -> str:
    return store.read_choice("replay_resolution", RESOLUTIONS, RESOLUTION_DEFAULT, config_dir)


def save_replay_resolution(resolution: str, config_dir: Path | None = None) -> bool:
    return store.write("replay_resolution", resolution, config_dir)


def load_replay_frame_rate(config_dir: Path | None = None) -> int:
    return _read_number("replay_frame_rate", FRAME_RATES, FRAME_RATE_DEFAULT, config_dir)


def save_replay_frame_rate(frame_rate: int, config_dir: Path | None = None) -> bool:
    return store.write("replay_frame_rate", int(frame_rate), config_dir)


def load_replay_quality(config_dir: Path | None = None) -> str:
    return store.read_choice("replay_quality", QUALITIES, QUALITY_DEFAULT, config_dir)


def save_replay_quality(quality: str, config_dir: Path | None = None) -> bool:
    return store.write("replay_quality", quality, config_dir)


def load_replay_sound(config_dir: Path | None = None) -> str:
    return store.read_choice("replay_sound", SOUNDS, SOUND_DEFAULT, config_dir)


def save_replay_sound(sound: str, config_dir: Path | None = None) -> bool:
    return store.write("replay_sound", sound, config_dir)


def load_replay_monitor(config_dir: Path | None = None) -> str:
    """A monitor by its name, or "" for all of them."""
    stored = store.read(config_dir).get("replay_monitor")
    return stored if isinstance(stored, str) else ""


def save_replay_monitor(monitor: str, config_dir: Path | None = None) -> bool:
    return store.write("replay_monitor", monitor, config_dir)


def default_replay_folder(config_dir: Path | None = None) -> Path:
    return load_recording_folder(config_dir) / REPLAYS_SUBFOLDER


def load_replay_folder(config_dir: Path | None = None) -> Path:
    stored = store.read(config_dir).get("replay_folder")
    if isinstance(stored, str) and stored.strip():
        return Path(stored)
    return default_replay_folder(config_dir)


def save_replay_folder(folder: str | Path, config_dir: Path | None = None) -> bool:
    return store.write("replay_folder", str(folder), config_dir)


def load_replay_after(config_dir: Path | None = None) -> str:
    return store.read_choice("replay_after", AFTER_CHOICES, AFTER_DEFAULT, config_dir)


def save_replay_after(after: str, config_dir: Path | None = None) -> bool:
    return store.write("replay_after", after, config_dir)


def load_replay_cleanup(config_dir: Path | None = None) -> bool:
    """Whether saved replays older than `load_replay_cleanup_days` are
    deleted. Off unless turned on."""
    return store.read(config_dir).get("replay_cleanup") is True


def save_replay_cleanup(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("replay_cleanup", bool(enabled), config_dir)


def load_replay_cleanup_days(config_dir: Path | None = None) -> int:
    return _read_number(
        "replay_cleanup_days", CLEANUP_DAYS, CLEANUP_DAYS_DEFAULT, config_dir
    )


def save_replay_cleanup_days(days: int, config_dir: Path | None = None) -> bool:
    return store.write("replay_cleanup_days", int(days), config_dir)


def load_saved_replays(config_dir: Path | None = None) -> dict[str, str]:
    """Every replay Snipux saved and has not seen deleted: its path, and the
    day it was saved (ISO). Only these are ever tidied away."""
    stored = store.read(config_dir).get("saved_replays")
    if not isinstance(stored, dict):
        return {}
    return {
        path: day for path, day in stored.items()
        if isinstance(path, str) and isinstance(day, str)
    }


def save_saved_replays(saved: dict[str, str], config_dir: Path | None = None) -> bool:
    return store.write("saved_replays", dict(saved), config_dir)
