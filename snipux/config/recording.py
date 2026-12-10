"""How a recording is made, and where it goes when it stops."""

from __future__ import annotations

from pathlib import Path

from ..design import tokens
from ..i18n import tr
from . import store

# No screen is refreshed faster, and no recorder takes more.
_FASTEST_FRAME_RATE = 240


def load_recording_after(config_dir: Path | None = None) -> str:
    """The destination a recording defaults to -- what the chooser's record
    side opens on, rather than a constant it could only be changed away
    from per-capture.
    """
    valid = {identifier for identifier, _label, _note in tokens.RECORDING_AFTER}
    return store.read_choice(
        "recording_after", valid, tokens.RECORD_AFTER_DEFAULT, config_dir
    )


def save_recording_after(after: str, config_dir: Path | None = None) -> bool:
    return store.write("recording_after", after, config_dir)


def load_recording_frame_rate(config_dir: Path | None = None) -> int:
    """The frame rate a recording asks its backend for -- ticket 9's
    Settings row, consumed today by `GnomeScreencastBackend`'s `framerate`
    D-Bus option. `WindowsRecorderBackend` deliberately never calls this
    (see its own docstring): its frames are written at the times they
    were captured, not at a nominal rate.

    Falls back to `tokens.RECORDING_FRAME_RATE_DEFAULT`, the same
    "nothing stored yet" shape as `load_filename_pattern`.
    """
    stored = store.read(config_dir).get("recording_frame_rate")
    is_rate = isinstance(stored, int) and not isinstance(stored, bool)
    if is_rate and 0 < stored <= _FASTEST_FRAME_RATE:
        return stored
    return tokens.RECORDING_FRAME_RATE_DEFAULT


def save_recording_frame_rate(frame_rate: int, config_dir: Path | None = None) -> bool:
    return store.write("recording_frame_rate", int(frame_rate), config_dir)


def load_recording_audio(config_dir: Path | None = None) -> str:
    """The sound source the last recording was made with -- "system", "mic",
    "both" or "off" -- which is what the next one starts with.

    Off until something else has been chosen: a recorder that turned the
    microphone on by itself would be the wrong surprise. But once chosen it
    stays chosen. Every recording used to start muted again, two clicks
    away from sound each time, and a recording made without them was
    silent with nothing to be done about it afterwards.
    """
    known = {identifier for identifier, *_ in tokens.AUDIO_SOURCES} | {"both"}
    return store.read_choice("recording_audio", known, tokens.AUDIO_DEFAULT, config_dir)


def save_recording_audio(source: str, config_dir: Path | None = None) -> bool:
    return store.write("recording_audio", source, config_dir)


def load_recording_microphone(config_dir: Path | None = None) -> str:
    """The id of the microphone a recording listens to, or "" for the
    system's default."""
    stored = store.read(config_dir).get("recording_microphone")
    return stored if isinstance(stored, str) else ""


def save_recording_microphone(device_id: str, config_dir: Path | None = None) -> bool:
    return store.write("recording_microphone", device_id, config_dir)


def load_recording_delay(config_dir: Path | None = None) -> str:
    """The countdown before a recording starts, one of `tokens.DELAYS`."""
    return store.read_choice(
        "recording_delay", set(tokens.DELAYS), tokens.DELAY_DEFAULT, config_dir
    )


def save_recording_delay(delay: str, config_dir: Path | None = None) -> bool:
    return store.write("recording_delay", delay, config_dir)


def load_recording_clicks(config_dir: Path | None = None) -> bool:
    """Whether where the mouse is clicked is remembered with a recording, for
    the editor to zoom in on."""
    return store.read(config_dir).get("recording_clicks", True) is not False


def save_recording_clicks(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("recording_clicks", bool(enabled), config_dir)


def click_ring_colours() -> list[tuple[str, str]]:
    """(stored value, name). "accent" follows Snipux's own colour."""
    return [("accent", tr("Accent")), *[(colour, tokens.colour_name(name)) for name, colour in tokens.INK_SWATCHES]]


def load_click_ring_colour(config_dir: Path | None = None) -> str:
    valid = {value for value, _name in click_ring_colours()}
    return store.read_choice("click_ring_colour", valid, "accent", config_dir)


def save_click_ring_colour(colour: str, config_dir: Path | None = None) -> bool:
    return store.write("click_ring_colour", colour, config_dir)


def load_click_ring_size(config_dir: Path | None = None) -> str:
    valid = {identifier for identifier, _label, _scale in tokens.CLICK_RING_SIZES}
    return store.read_choice("click_ring_size", valid, "medium", config_dir)


def save_click_ring_size(size: str, config_dir: Path | None = None) -> bool:
    return store.write("click_ring_size", size, config_dir)


def load_recording_keys(config_dir: Path | None = None) -> bool:
    """And the shortcuts that are pressed. Off until asked for: never what is
    typed, but it is still the keyboard."""
    return store.read(config_dir).get("recording_keys") is True


def save_recording_keys(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("recording_keys", bool(enabled), config_dir)


def load_recording_draw_cursor(config_dir: Path | None = None) -> bool:
    """Whether a recording composites the cursor into the video -- ticket
    9's other new Settings row, consumed by `GnomeScreencastBackend`'s
    `draw-cursor` D-Bus option. `WindowsRecorderBackend` never reads this:
    `QScreenCapture` exposes no such toggle to wire it to.

    Defaults to True, unlike `load_native_resolution`'s plain
    `is True` -- an upgrading user who never opens Settings should keep
    seeing the cursor in their recordings exactly as before this setting
    existed, not have it silently vanish.
    """
    stored = store.read(config_dir).get("recording_draw_cursor")
    return True if stored is None else bool(stored)


def save_recording_draw_cursor(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("recording_draw_cursor", bool(enabled), config_dir)
