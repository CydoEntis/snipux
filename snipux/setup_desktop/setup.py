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

from pathlib import Path
from typing import Callable

from .. import log
from ..config import is_record_shortcut_off, load_record_shortcut, load_shortcut, load_tray_toggles
from . import xdg
from .actions import RECORD
from .autostart import render_autostart_entry
from .editorentries import write_editor_entries
from .entries import render_desktop_entry, write_entry
from .icons import install_icons
from .launcher import find_console_script
from .remember import remember_shortcuts
from .shortcut import (
    bind_linux_shortcut,
    linux_shortcut_is_set,
    shortcut_problem,
    unbind_linux_shortcut,
)


def run_setup(
    *,
    exec_path: Path | None = None,
    applications_dir: Path | None = None,
    autostart_dir: Path | None = None,
    hicolor_dir: Path | None = None,
    config_dir: Path | None = None,
    hypr_config_dir: Path | None = None,
    shortcut: str | None = None,
    record_shortcut: str | None = None,
    on_bound: Callable[[str, str | None], None] | None = None,
) -> int:
    """Write the desktop entry, the editor's entry, the autostart entry and the
    icons, and bind the two shortcuts.

    The paths default to the real console script and XDG locations, and are
    only ever overridden by tests.

    `on_bound` is told what binding each shortcut reported -- None for a
    record shortcut that is off. One that could not be bound is not a failed
    setup, so the return value cannot say, and the caller that announces the
    shortcuts has to know.

    Returns 1 (and prints why, to stderr) only when the console script
    itself can't be found, or a shortcut that was given cannot be used. Every
    other failure is a step-level note: install.sh must not abort for it.
    """
    exec_path = exec_path or find_console_script()
    if exec_path is None:
        _note_no_console_script()
        return 1
    # Before anything is written: they are what a user types by
    # hand here, and failing on one after half the setup has run would leave
    # the install in a state neither they nor `install.sh` asked for.
    if not remember_shortcuts(shortcut, record_shortcut, config_dir):
        return 1

    _write_entries(
        exec_path,
        applications_dir or xdg.applications_dir(),
        autostart_dir or xdg.autostart_dir(),
        config_dir,
    )
    install_icons(hicolor_dir)
    report = _bind_shortcut(exec_path, shortcut, config_dir, hypr_config_dir)
    # After the snip shortcut, so a clash is the record shortcut's to lose.
    record = _bind_record_shortcut(exec_path, record_shortcut, config_dir, hypr_config_dir)
    if on_bound is not None:
        on_bound(report, record)
    return 0


def _note_no_console_script() -> None:
    log.note(
        "error: could not locate the installed snipux console script -- "
        "is snipux actually installed (pip install / pipx install), "
        "rather than just being run from a checkout?",
        to_stderr=True,
    )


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
    exec_path: Path, asked: str | None, config_dir: Path | None, hypr_config_dir: Path | None
) -> str:
    """What binding it reported, once said."""
    return _said(
        bind_linux_shortcut(
            exec_path, asked or load_shortcut(config_dir), hypr_config_dir=hypr_config_dir
        )
    )


def _bind_record_shortcut(
    exec_path: Path, asked: str | None, config_dir: Path | None, hypr_config_dir: Path | None
) -> str | None:
    """What binding it reported, once said; None where it is off. One that is
    off is unbound, and says so when asked for or when there was one."""
    if asked is None:
        wanted = load_record_shortcut(config_dir)
    else:
        wanted = None if is_record_shortcut_off(asked) else asked
    if wanted is not None:
        return _said(
            bind_linux_shortcut(
                exec_path, wanted, hypr_config_dir=hypr_config_dir,
                action=RECORD, config_dir=config_dir,
            )
        )
    if asked is not None or linux_shortcut_is_set(RECORD, hypr_config_dir=hypr_config_dir):
        print(unbind_linux_shortcut(hypr_config_dir=hypr_config_dir, action=RECORD))
    return None


def _said(report: str) -> str:
    if shortcut_problem(report) is None:
        print(report)
    else:
        log.note(report)
    return report
