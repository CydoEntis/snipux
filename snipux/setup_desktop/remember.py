"""The shortcuts `--setup` was given on the command line, put on record."""

from __future__ import annotations

import sys
from pathlib import Path

from .. import log
from ..config import (
    config_path,
    human_shortcut,
    is_shortcut_off,
    load_record_shortcut,
    load_shortcut,
    same_shortcut,
    save_history_shortcut,
    save_record_shortcut,
    save_shortcut,
    validate_shortcut,
)
from .actions import HISTORY, RECORD, SNIP, already_the, bound_before


def remember_shortcuts(
    shortcut: str | None,
    record_shortcut: str | None,
    config_dir: Path | None = None,
    *,
    history_shortcut: str | None = None,
) -> bool:
    """Remember whichever were given. False, with why on stderr and nothing
    written, for one that cannot be used: the user asked for something
    specific and did not get it, which fails the whole setup.
    """
    problem = _problem(shortcut, record_shortcut, history_shortcut, config_dir)
    if problem is not None:
        print(f"error: {problem}", file=sys.stderr)
        return False
    if shortcut is not None and not save_shortcut(shortcut, config_dir):
        _note_unwritable(f"{human_shortcut(shortcut)} will be bound now", config_dir)
    _remember_optional(RECORD.noun, record_shortcut, save_record_shortcut, config_dir)
    _remember_optional(HISTORY.noun, history_shortcut, save_history_shortcut, config_dir)
    return True


def _problem(
    shortcut: str | None,
    record_shortcut: str | None,
    history_shortcut: str | None,
    config_dir: Path | None,
) -> str | None:
    asked = {
        SNIP: shortcut,
        RECORD: _unless_off(record_shortcut),
        HISTORY: _unless_off(history_shortcut),
    }
    # What each will be once this is remembered.
    record = (
        load_record_shortcut(config_dir) if record_shortcut is None else asked[RECORD]
    )
    then = {SNIP: shortcut or load_shortcut(config_dir), RECORD: record}
    for action, wanted in asked.items():
        if wanted is None:
            continue
        problem = validate_shortcut(wanted)
        if problem is not None:
            return problem
        for earlier in bound_before(action):
            if same_shortcut(wanted, then[earlier]):
                return already_the(wanted, earlier)
    return None


def _unless_off(asked: str | None) -> str | None:
    return None if asked is None or is_shortcut_off(asked) else asked


def _remember_optional(noun: str, asked: str | None, save, config_dir: Path | None) -> None:
    if asked is None:
        return
    wanted = _unless_off(asked)
    if save(wanted, config_dir):
        return
    if wanted is None:
        _note_unwritable(f"the {noun} is off now", config_dir)
    else:
        _note_unwritable(f"{human_shortcut(wanted)} will be bound now", config_dir)


def _note_unwritable(now: str, config_dir: Path | None) -> None:
    log.note(
        f"Note: could not write {config_path(config_dir)} -- {now}, but the next "
        "--setup will revert it.",
        to_stderr=True,
    )
