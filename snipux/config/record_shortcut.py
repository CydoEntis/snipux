"""The record shortcut the user chose, or that they want none."""

from __future__ import annotations

from pathlib import Path

from ..design import tokens
from .optional_shortcut import read_optional, write_optional
from .shortcut import load_shortcut

DEFAULT_RECORD_SHORTCUT = tokens.RECORD_SHORTCUT_DEFAULT


def load_record_shortcut(config_dir: Path | None = None) -> str | None:
    """The record shortcut, or None when there is none."""
    return read_optional(
        "record_shortcut", DEFAULT_RECORD_SHORTCUT, (load_shortcut(config_dir),), config_dir
    )


def save_record_shortcut(shortcut: str | None, config_dir: Path | None = None) -> bool:
    return write_optional("record_shortcut", shortcut, config_dir)
