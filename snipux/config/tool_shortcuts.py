"""The shortcuts of what Snipux does besides snipping: copying text off the
screen, measuring it, recording steps, drawing on it and saving an instant
replay. Each is one there may be none of; copying text and drawing have
one to begin with."""

from __future__ import annotations

from pathlib import Path

from ..design import tokens
from .history_shortcut import load_history_shortcut
from .optional_shortcut import read_optional, write_optional
from .record_shortcut import load_record_shortcut
from .shortcut import load_shortcut


def load_text_shortcut(config_dir: Path | None = None) -> str | None:
    taken = (
        load_shortcut(config_dir),
        load_record_shortcut(config_dir),
        load_history_shortcut(config_dir),
    )
    return read_optional("text_shortcut", tokens.TEXT_SHORTCUT_DEFAULT, taken, config_dir)


def save_text_shortcut(shortcut: str | None, config_dir: Path | None = None) -> bool:
    return write_optional("text_shortcut", shortcut, config_dir)


def load_measure_shortcut(config_dir: Path | None = None) -> str | None:
    """None until one is chosen, as for steps and the replay: every key
    taken is one that some program can no longer use."""
    return read_optional("measure_shortcut", None, (), config_dir)


def save_measure_shortcut(shortcut: str | None, config_dir: Path | None = None) -> bool:
    return write_optional("measure_shortcut", shortcut, config_dir)


def load_steps_shortcut(config_dir: Path | None = None) -> str | None:
    return read_optional("steps_shortcut", None, (), config_dir)


def save_steps_shortcut(shortcut: str | None, config_dir: Path | None = None) -> bool:
    return write_optional("steps_shortcut", shortcut, config_dir)


def load_draw_shortcut(config_dir: Path | None = None) -> str | None:
    """Every other shortcut is taken into account, not only those bound
    before it: one chosen for the replay before this had a default would
    otherwise lose its key to it."""
    taken = (
        load_shortcut(config_dir),
        load_record_shortcut(config_dir),
        load_history_shortcut(config_dir),
        load_text_shortcut(config_dir),
        load_measure_shortcut(config_dir),
        load_steps_shortcut(config_dir),
        load_replay_shortcut(config_dir),
    )
    return read_optional("draw_shortcut", tokens.DRAW_SHORTCUT_DEFAULT, taken, config_dir)


def save_draw_shortcut(shortcut: str | None, config_dir: Path | None = None) -> bool:
    return write_optional("draw_shortcut", shortcut, config_dir)


def load_replay_shortcut(config_dir: Path | None = None) -> str | None:
    """Saves an instant replay. None until chosen, like measuring."""
    return read_optional("replay_shortcut", None, (), config_dir)


def save_replay_shortcut(shortcut: str | None, config_dir: Path | None = None) -> bool:
    return write_optional("replay_shortcut", shortcut, config_dir)
