"""A Snipux that pip or pipx installed: the command that updates it in place,
and starting it again afterwards. The same on every OS with a Python to run
it, so every platform's defaults use it."""

from __future__ import annotations

import importlib
import importlib.metadata
import subprocess
import sys
from pathlib import Path
from typing import Callable

from snipux import log
from snipux.i18n import tr

# The package name, not a URL: snipux is on PyPI, so pip resolves the newest
# release itself, and compares the published version against the installed
# one rather than downloading Qt again to land the same code.
UPDATE_TARGET = "snipux"

# Where pip and pipx put what they install. Anything else imported `snipux`
# from a folder of its own: a git clone, or an editable install.
_PACKAGE_FOLDERS = {"site-packages", "dist-packages"}


def is_source_checkout() -> bool:
    """Whether this copy runs from its source folder. pip would install a
    second copy beside it, which nothing ever runs."""
    if getattr(sys, "frozen", False):
        return False
    # snipux/platform/package.py: the folder holding `snipux` is two up.
    return Path(__file__).resolve().parents[2].name not in _PACKAGE_FOLDERS


def is_pipx() -> bool:
    """pipx keeps each application in a venv of its own, under a folder
    named after it, and upgrades it with a command of its own."""
    return "pipx" in Path(sys.prefix).parts


def upgrade_command() -> list[str] | None:
    """What updates this copy in place, or None where no package manager
    can: a standalone build, or a source folder.

    `sys.executable -m pip`, never a bare `pip`: the interpreter running
    Snipux is by definition the environment Snipux is installed into, and a
    `pip` on PATH may well belong to another one -- which would report a
    cheerful success and upgrade nothing the user is running.

    `--upgrade` and not `--force-reinstall`. Both fetch the newer code; only
    the first leaves the dependencies alone, where forcing would download
    the whole of Qt again on every update.
    """
    if getattr(sys, "frozen", False) or is_source_checkout():
        return None
    if is_pipx():
        # Found on PATH by whatever runs it, and shown to the user as is.
        return ["pipx", "upgrade", UPDATE_TARGET]
    return [sys.executable, "-m", "pip", "install", "--upgrade", UPDATE_TARGET]


def installed_version() -> str | None:
    """The version installed now, which is no longer this process's once an
    upgrade has run; None where nothing says."""
    # The installed list is cached by folder, and pip has just changed it.
    importlib.invalidate_caches()
    try:
        return importlib.metadata.version(UPDATE_TARGET)
    except importlib.metadata.PackageNotFoundError:
        return None


def source_hint() -> str:
    return tr("This copy runs from its source folder. Update it with `git pull`.")


def manual_update_hint() -> str:
    """How a copy that is not a standalone build is updated by hand."""
    if is_source_checkout():
        return source_hint()
    if is_pipx():
        return tr("Run `pipx upgrade snipux` to install it.")
    return tr("Run `snipux --update` to install it.")


def relaunch(launcher: Callable | None = None) -> bool:
    """Start the Snipux pip just upgraded as a process of its own, and say
    whether it started.

    The way a bare `snipux` starts: this interpreter, which is the one the
    upgrade wrote into, running the package. Called once this process has
    stopped listening, so the new one finds nobody answering and becomes
    the resident itself.

    A new session, so it does not go down with this process's group; and
    nothing inherited to read or write, so it holds no terminal or pipe
    that is about to close. `start_new_session` is ignored on Windows, which
    starts it through its own windowless launcher instead.

    `launcher` is `subprocess.Popen`, injected so a test starts nothing.
    """
    launch = launcher if launcher is not None else subprocess.Popen
    try:
        launch(
            [sys.executable, "-m", "snipux"],
            # Not this process's, which may be a folder the user deletes.
            cwd=str(Path.home()),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    except OSError as exc:
        log.note(f"Note: could not start the updated Snipux: {exc}")
        return False
    return True
