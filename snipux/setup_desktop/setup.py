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
from ..config import is_shortcut_off, load_shortcut, load_tray_toggles
from . import kde, xdg
from .actions import ACTIONS, HISTORY, RECORD, TOOLS, ShortcutAction, load_action_shortcut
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
    history_shortcut: str | None = None,
    on_bound: Callable[..., None] | None = None,
) -> int:
    """Write the desktop entry, the editor's entry, the autostart entry and the
    icons, and bind the shortcuts. The paths are only overridden by tests.

    `on_bound` is told what binding each shortcut, in the order of
    `ACTIONS`, reported -- None for one that is off -- since one that could not
    be bound is not a failed setup.

    Returns 1 (and prints why, to stderr) only when the console script
    itself can't be found, or a shortcut that was given cannot be used. Every
    other failure is a step-level note: install.sh must not abort for it.
    """
    exec_path = exec_path or find_console_script()
    if exec_path is None:
        _note_no_console_script()
        return 1
    # Before anything is written: failing on one after half the setup has run
    # would leave the install in a state nobody asked for.
    if not remember_shortcuts(
        shortcut, record_shortcut, config_dir, history_shortcut=history_shortcut
    ):
        return 1

    _write_entries(exec_path, applications_dir, autostart_dir, config_dir)
    install_icons(hicolor_dir)
    # In this order, so a clash is the later one's to lose.
    reports = [_bind_shortcut(exec_path, shortcut, config_dir, hypr_config_dir)]
    asked = {RECORD: record_shortcut, HISTORY: history_shortcut}
    reports += [
        _bind_optional(action, exec_path, asked.get(action), config_dir, hypr_config_dir)
        for action in (RECORD, HISTORY, *TOOLS)
    ]
    if on_bound is not None:
        on_bound(*reports)
    return 0


def _note_no_console_script() -> None:
    log.note(
        "error: could not locate the installed snipux console script -- "
        "is snipux actually installed (pip install / pipx install), "
        "rather than just being run from a checkout?",
        to_stderr=True,
    )


def _write_entries(
    exec_path: Path,
    applications_dir: Path | None,
    autostart_dir: Path | None,
    config_dir: Path | None,
) -> None:
    applications_dir = applications_dir or xdg.applications_dir()
    autostart_dir = autostart_dir or xdg.autostart_dir()
    write_entry(applications_dir, render_desktop_entry(exec_path), exec_path, "desktop")
    write_editor_entries(applications_dir, exec_path)
    if kde.is_kde_session():
        kde.screenshot_entry.write(applications_dir)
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


def _bind_optional(
    action: ShortcutAction,
    exec_path: Path,
    asked: str | None,
    config_dir: Path | None,
    hypr_config_dir: Path | None,
) -> str | None:
    """What binding it reported, once said; None where it is off. One that is
    off is unbound, and says so when asked for or when there was one."""
    if asked is None:
        wanted = load_action_shortcut(action, config_dir)
    else:
        wanted = None if is_shortcut_off(asked) else asked
    if wanted is not None:
        return _said(
            bind_linux_shortcut(
                exec_path, wanted, hypr_config_dir=hypr_config_dir,
                action=action, config_dir=config_dir,
            )
        )
    if asked is not None or linux_shortcut_is_set(action, hypr_config_dir=hypr_config_dir):
        print(unbind_linux_shortcut(hypr_config_dir=hypr_config_dir, action=action))
    return None


def _said(report: str) -> str:
    if shortcut_problem(report) is None:
        print(report)
    else:
        log.note(report)
    return report


def catch_up_kde() -> None:
    """What an upgrade from a Snipux that knew nothing of Plasma is missing
    there: KWin's screenshot entry, and each shortcut that is on but not
    bound -- which on Plasma was all of them. One that is bound is left as
    it is; one the user turned off stays off."""
    if not kde.is_kde_session():
        return
    kde.screenshot_entry.write()
    exec_path = find_console_script()
    if exec_path is None:
        return
    for action in ACTIONS:
        wanted = load_action_shortcut(action)
        if wanted is not None and not linux_shortcut_is_set(action):
            _said(bind_linux_shortcut(exec_path, wanted, action=action))
