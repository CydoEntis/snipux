"""A shortcut there may be none of: how one is kept, and what "off" looks like."""

from __future__ import annotations

from pathlib import Path

from . import store
from .shortcut import same_shortcut, validate_shortcut

# What the command line or a hand-edited config may say for "none".
SHORTCUT_OFF_WORDS = ("", "off", "none")

_NEVER_SET = object()


def is_shortcut_off(said: str) -> bool:
    return said.strip().lower() in SHORTCUT_OFF_WORDS


def read_optional(
    key: str, default: str | None, taken: tuple[str | None, ...], config_dir: Path | None
) -> str | None:
    """The shortcut kept under `key`, or None when there is none.

    Never set means `default` -- unless that is one of the combinations
    already `taken` by another Snipux shortcut, which someone who chose it
    before this shortcut existed would have. Their key keeps meaning what they
    made it mean, and this one starts off.

    Stored empty (or null) is the user turning it off, and stays off. A
    value that no longer validates is as good as never set.
    """
    stored = store.read(config_dir).get(key, _NEVER_SET)
    if stored is None:
        return None
    if isinstance(stored, str):
        if is_shortcut_off(stored):
            return None
        if validate_shortcut(stored) is None:
            return stored
    if any(same_shortcut(default, other) for other in taken):
        return None
    return default


def write_optional(key: str, shortcut: str | None, config_dir: Path | None) -> bool:
    """Remember it; None or empty turns it off. Written as an empty string
    then, so "off" survives where a missing key would read as the default
    again."""
    return store.write(key, shortcut or "", config_dir)
