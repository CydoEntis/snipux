"""The record shortcut the user chose, or that they want none."""

from __future__ import annotations

from pathlib import Path

from ..design import tokens
from . import store
from .shortcut import load_shortcut, same_shortcut, validate_shortcut

DEFAULT_RECORD_SHORTCUT = tokens.RECORD_SHORTCUT_DEFAULT

# What `--record-shortcut` and a hand-edited config may say for "none".
RECORD_SHORTCUT_OFF_WORDS = ("", "off", "none")

_NEVER_SET = object()


def is_record_shortcut_off(said: str) -> bool:
    return said.strip().lower() in RECORD_SHORTCUT_OFF_WORDS


def load_record_shortcut(config_dir: Path | None = None) -> str | None:
    """The record shortcut, or None when there is none.

    Never set means `DEFAULT_RECORD_SHORTCUT` -- unless that is the very
    combination the snip shortcut already uses, which someone who rebound
    snipping to it before this existed would have. Their key keeps meaning
    what they made it mean, and the record shortcut starts off.

    Stored empty (or null) is the user turning it off, and stays off. A
    value that no longer validates is as good as never set.
    """
    stored = store.read(config_dir).get("record_shortcut", _NEVER_SET)
    if stored is None:
        return None
    if isinstance(stored, str):
        if is_record_shortcut_off(stored):
            return None
        if validate_shortcut(stored) is None:
            return stored
    if same_shortcut(DEFAULT_RECORD_SHORTCUT, load_shortcut(config_dir)):
        return None
    return DEFAULT_RECORD_SHORTCUT


def save_record_shortcut(shortcut: str | None, config_dir: Path | None = None) -> bool:
    """Remember the record shortcut; None or empty turns it off. Written
    as an empty string then, so "off" survives where a missing key would
    read as the default again.
    """
    return store.write("record_shortcut", shortcut or "", config_dir)
