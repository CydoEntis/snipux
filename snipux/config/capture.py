"""What a snip does: where it goes once taken, and the rectangle the next one
starts from."""

from __future__ import annotations

from pathlib import Path

from ..design import tokens
from . import store

# The two destinations that turned out to be one behaviour. `clip` and
# `file` both meant "annotate in place, then press a button" -- the only
# reader of this value ever asked was whether it said `review` -- so a
# stored copy of either is what is now called `edit`, and nobody's snip
# behaves differently for the rename.
_AFTER_CAPTURE_RENAMES = {"clip": "edit", "file": "edit"}


def load_after_capture(config_dir: Path | None = None) -> str:
    """Which of `tokens.AFTER_CAPTURE` applies once a snip is taken.

    Defaults to `tokens.AFTER_DEFAULT` (`edit`), not the list's first
    entry. Opening a window after every capture, or finishing the snip
    without ever showing one, are both changes to the core flow, and an
    upgrading user who never asked for either should not get one.
    """
    valid = {identifier for identifier, _label, _note in tokens.AFTER_CAPTURE}
    stored = store.read_choice(
        "after_capture", valid | set(_AFTER_CAPTURE_RENAMES), tokens.AFTER_DEFAULT,
        config_dir,
    )
    return _AFTER_CAPTURE_RENAMES.get(stored, stored)


def save_after_capture(value: str, config_dir: Path | None = None) -> bool:
    return store.write("after_capture", value, config_dir)


def load_capture_delay(config_dir: Path | None = None) -> str:
    """The countdown from `tokens.DELAYS` a snip waits for once its mode or
    area is picked. Each new snip starts from this value."""
    return store.read_choice(
        "capture_delay", set(tokens.DELAYS), tokens.DELAYS[0], config_dir,
    )


def save_capture_delay(value: str, config_dir: Path | None = None) -> bool:
    return store.write("capture_delay", value, config_dir)


def load_review_window(config_dir: Path | None = None) -> bool:
    """Whether a snip opens in a review window -- the one thing `app`
    needs from `after_capture`, kept as its own reader so the controller
    does not have to know the vocabulary.
    """
    return load_after_capture(config_dir) == "review"


def save_review_window(enabled: bool, config_dir: Path | None = None) -> bool:
    return save_after_capture("review" if enabled else tokens.AFTER_DEFAULT, config_dir)


def load_instant_saves(config_dir: Path | None = None) -> bool:
    """Whether `instant` (`tokens.AFTER_CAPTURE`) writes the file instead
    of copying to the clipboard -- the one thing `overlay`'s
    `_commit_selection` needs to know to finish an instant snip.

    Defaults to `False`, i.e. copy: that is what `instant` has always
    done, since it is the direct descendant of the old `clip` destination
    ("Copy and get out of the way"), and an upgrading user who never
    opens Settings should not have their instant snips silently start
    writing files instead of landing on the clipboard.

    Stored under `instant_saves`, not the old dead `always_copy` key --
    that one was written by Settings and read by nobody (SNX-111), and
    its name no longer describes an exclusive choice between copy and
    save. A config with `always_copy` still in it is simply ignored here,
    not migrated: the key never did anything, so there is no prior
    behaviour to carry forward.
    """
    return store.read(config_dir).get("instant_saves") is True


def save_instant_saves(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("instant_saves", bool(enabled), config_dir)


def load_copy_on_save(config_dir: Path | None = None) -> bool:
    """Whether saving a snip also copies it -- Settings' "Both".

    A key of its own beside `after_capture` and `instant_saves`, which go on
    meaning what they did: this only adds the copy to whichever of them
    saves. Opening the review window is not a save in this sense.
    """
    return store.read(config_dir).get("copy_on_save") is True


def save_copy_on_save(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("copy_on_save", bool(enabled), config_dir)


def load_shutter_sound(config_dir: Path | None = None) -> bool:
    """Whether a finished snip makes a camera sound. Off until asked for."""
    return store.read(config_dir).get("shutter_sound") is True


def save_shutter_sound(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("shutter_sound", bool(enabled), config_dir)


def load_last_region(config_dir: Path | None = None) -> tuple[int, int, int, int] | None:
    """The rectangle the last snip was actually taken from -- absolute
    logical virtual-desktop coordinates, `(x, y, width, height)` -- or None
    if there is not one to offer yet.

    Absolute, and it has to be: "the region I grabbed" is meaningless
    without knowing which monitor it was on, and this file is read by a
    process that may since have had a display unplugged. The reader
    (`OverlayWindow._select_last_region`) is what clips it back to the
    screens that exist now.

    Persisted rather than kept in memory because autostart means the
    process a user reaches for in the morning is a fresh one -- an
    in-memory-only rectangle would be empty at exactly the moment they
    would most like yesterday's region back.

    Anything the document cannot be trusted to mean is None rather than an
    exception, the same direction every other loader here takes: a
    hand-edited or truncated entry must leave the mode simply unavailable,
    never break the chooser that reads it. A zero or negative extent is
    part of that -- it is not a rectangle anything can be captured from --
    and `bool` is excluded explicitly because it is an `int` subclass, so
    `[true, true, true, true]` would otherwise pass for a rectangle.
    """
    stored = store.read(config_dir).get("last_region")
    if not isinstance(stored, list) or len(stored) != 4:
        return None
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in stored):
        return None
    try:
        x, y, width, height = (int(value) for value in stored)
    except (ValueError, OverflowError):
        # NaN and Infinity, which Python's JSON reads.
        return None
    if width <= 0 or height <= 0:
        return None
    return x, y, width, height


def save_last_region(
    rect: tuple[int, int, int, int], config_dir: Path | None = None
) -> bool:
    """Remember `rect` (absolute logical virtual-desktop coordinates) as
    what the chooser's `Last region` mode recaptures.
    """
    x, y, width, height = (int(round(value)) for value in rect)
    return store.write("last_region", [x, y, width, height], config_dir)


def load_reuse_last_region(config_dir: Path | None = None) -> bool:
    """Whether Region mode opens with the last rectangle already selected
    instead of an empty overlay waiting for a drag.

    Off unless explicitly turned on: pre-selecting an area the user has not
    asked for this time changes what the very first frame of a snip means,
    which is not a default to inherit by accident.

    This is the whole of the `Last region` feature's surface. It began as a
    fifth entry in the chooser's mode menu, which was wrong: choosing it
    from a dropdown every single time is the same number of interactions as
    dragging the box again, so the mode cost what it was meant to save.
    A preference that simply *is* on says "repeat captures are what I do",
    and then costs nothing per snip.
    """
    return store.read(config_dir).get("reuse_last_region") is True


def save_reuse_last_region(enabled: bool, config_dir: Path | None = None) -> bool:
    return store.write("reuse_last_region", bool(enabled), config_dir)
