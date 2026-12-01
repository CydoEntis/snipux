"""The clothesline shortcut the user chose, or that they want none."""

from __future__ import annotations

from pathlib import Path

from ..design import tokens
from .optional_shortcut import read_optional, write_optional
from .record_shortcut import load_record_shortcut
from .shortcut import load_shortcut

DEFAULT_HISTORY_SHORTCUT = tokens.HISTORY_SHORTCUT_DEFAULT


def load_history_shortcut(config_dir: Path | None = None) -> str | None:
    """The clothesline shortcut, or None when there is none."""
    taken = (load_shortcut(config_dir), load_record_shortcut(config_dir))
    return read_optional("history_shortcut", DEFAULT_HISTORY_SHORTCUT, taken, config_dir)


def save_history_shortcut(shortcut: str | None, config_dir: Path | None = None) -> bool:
    return write_optional("history_shortcut", shortcut, config_dir)
