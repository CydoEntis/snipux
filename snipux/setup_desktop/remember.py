"""The shortcuts `--setup` was given on the command line, put on record."""

from __future__ import annotations

import sys
from pathlib import Path

from .. import log
from ..config import (
    config_path,
    human_shortcut,
    is_record_shortcut_off,
    load_shortcut,
    same_shortcut,
    save_record_shortcut,
    save_shortcut,
    validate_shortcut,
)
from .actions import SNIP, already_the


def remember_shortcuts(
    shortcut: str | None, record_shortcut: str | None, config_dir: Path | None = None
) -> bool:
    """Remember whichever were given. False, with why on stderr and nothing
    written, for one that cannot be used: the user asked for something
    specific and did not get it, which fails the whole setup.
    """
    problem = _problem(shortcut, record_shortcut, config_dir)
    if problem is not None:
        print(f"error: {problem}", file=sys.stderr)
        return False
    if shortcut is not None and not save_shortcut(shortcut, config_dir):
        _note_unwritable(f"{human_shortcut(shortcut)} will be bound now", config_dir)
    if record_shortcut is not None:
        _remember_record_shortcut(record_shortcut, config_dir)
    return True


def _problem(
    shortcut: str | None, record_shortcut: str | None, config_dir: Path | None
) -> str | None:
    if shortcut is not None:
        problem = validate_shortcut(shortcut)
        if problem is not None:
            return problem
    if record_shortcut is None or is_record_shortcut_off(record_shortcut):
        return None
    problem = validate_shortcut(record_shortcut)
    if problem is not None:
        return problem
    snip = shortcut if shortcut is not None else load_shortcut(config_dir)
    return already_the(record_shortcut, SNIP) if same_shortcut(record_shortcut, snip) else None


def _remember_record_shortcut(record_shortcut: str, config_dir: Path | None) -> None:
    if is_record_shortcut_off(record_shortcut):
        if not save_record_shortcut(None, config_dir):
            _note_unwritable("the record shortcut is off now", config_dir)
    elif not save_record_shortcut(record_shortcut, config_dir):
        _note_unwritable(f"{human_shortcut(record_shortcut)} will be bound now", config_dir)


def _note_unwritable(now: str, config_dir: Path | None) -> None:
    log.note(
        f"Note: could not write {config_path(config_dir)} -- {now}, but the next "
        "--setup will revert it.",
        to_stderr=True,
    )
