"""`snipux --setup`: the desktop-integration steps a wheel cannot do on its own.

A built wheel is importable code and nothing else -- no `.desktop` entry, no
autostart entry, no desktop shortcut -- so `pip install snipux` (or `pipx
install snipux`) leaves a working import and no working app (SNX-73).
`packaging/install.sh` calls `run_setup()` (via `snipux --setup`) rather than
having a second implementation of its own.

Every step is attempted and reported independently. One failing (no
`gsettings`, a read-only `~/.config`) must not stop the rest, the same "a
failure must not stop the next one" rule CLAUDE.md states for capture
backends.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

from .. import log
from ..config import (
    config_path,
    human_shortcut,
    load_shortcut,
    load_tray_toggles,
    save_shortcut,
    validate_shortcut,
)
from . import xdg
from .autostart import render_autostart_entry
from .editorentries import write_editor_entries
from .entries import render_desktop_entry, write_entry
from .icons import install_icons
from .launcher import find_console_script
from .shortcut import bind_linux_shortcut, shortcut_problem


def run_setup(
    *,
    exec_path: Path | None = None,
    applications_dir: Path | None = None,
    autostart_dir: Path | None = None,
    hicolor_dir: Path | None = None,
    config_dir: Path | None = None,
    hypr_config_dir: Path | None = None,
    shortcut: str | None = None,
    on_bound: Callable[[str], None] | None = None,
) -> int:
    """Write the desktop entry, the editor's entry, the autostart entry and the
    icons, and bind the shortcut.

    `exec_path`/`applications_dir`/`autostart_dir`/`hicolor_dir` default to
    the real console script and XDG locations, and are only ever
    overridden by tests.

    `on_bound` is told what binding the shortcut reported. A shortcut that
    could not be bound is not a failed setup, so the return value cannot
    say, and the caller that announces the shortcut has to know.

    Returns 1 (and prints why, to stderr) only when the console script
    itself can't be found, or `shortcut` is not one. Every other failure is
    a step-level note, not a nonzero exit: install.sh must not abort the
    install because of it.
    """
    exec_path = exec_path or find_console_script()
    if exec_path is None:
        _note_no_console_script()
        return 1
    # Before anything is written: it is the one argument a user types by
    # hand here, and failing on it after half the setup has run would leave
    # the install in a state neither they nor `install.sh` asked for.
    if shortcut is not None and not _remember_shortcut(shortcut, config_dir):
        return 1

    _write_entries(
        exec_path,
        applications_dir or xdg.applications_dir(),
        autostart_dir or xdg.autostart_dir(),
        config_dir,
    )
    install_icons(hicolor_dir)
    report = _bind_shortcut(exec_path, config_dir, hypr_config_dir)
    if on_bound is not None:
        on_bound(report)
    return 0


def _note_no_console_script() -> None:
    log.note(
        "error: could not locate the installed snipux console script -- "
        "is snipux actually installed (pip install / pipx install), "
        "rather than just being run from a checkout?",
        to_stderr=True,
    )


def _remember_shortcut(shortcut: str, config_dir: Path | None) -> bool:
    """Whether `shortcut` is one. A bad one fails the whole setup: the user
    asked for something specific and did not get it."""
    problem = validate_shortcut(shortcut)
    if problem is not None:
        print(f"error: {problem}", file=sys.stderr)
        return False
    if not save_shortcut(shortcut, config_dir):
        log.note(
            f"Note: could not write {config_path(config_dir)} -- "
            f"{human_shortcut(shortcut)} will be bound now, but the next --setup "
            "(which every install.sh run performs) will revert it.",
            to_stderr=True,
        )
    return True


def _write_entries(
    exec_path: Path, applications_dir: Path, autostart_dir: Path, config_dir: Path | None
) -> None:
    write_entry(applications_dir, render_desktop_entry(exec_path), exec_path, "desktop")
    write_editor_entries(applications_dir, exec_path)
    if load_tray_toggles(config_dir)["startup"]:
        write_entry(autostart_dir, render_autostart_entry(exec_path), exec_path, "autostart")
    else:
        # Turned off in Settings. This runs again on every upgrade, and the
        # launch after one, and neither is the user asking for it back.
        print("Autostart entry not written: starting with the session is off in Settings")


def _bind_shortcut(
    exec_path: Path, config_dir: Path | None, hypr_config_dir: Path | None
) -> str:
    """What binding it reported, once said."""
    report = bind_linux_shortcut(
        exec_path, load_shortcut(config_dir), hypr_config_dir=hypr_config_dir
    )
    if shortcut_problem(report) is None:
        print(report)
    else:
        log.note(report)
    return report
