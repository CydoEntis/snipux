"""What starts Snipux: pip's windowless stub, or the frozen build.

`windowless_launcher()`/`relaunch()` (#52) are the pip-install counterpart of
the windowed build. pip turns `[project.scripts]` into a console-stub
`snipux.exe`, which runs snipux inside a console, and closing that console
closes everything attached to it -- the tray app included.
`[project.gui-scripts]` adds `snipuxw.exe` on the GUI stub, with no console at
all: the Start Menu and Startup shortcuts point at it, and a bare `snipux`
starts it detached and exits rather than becoming the tray app itself.
`snipux` stays a console script so `--update`/`--setup`/`--help` still print
where they were typed.
"""

from __future__ import annotations

import importlib.metadata
import subprocess
import sys
from pathlib import Path

import snipux
from snipux import log, setup_desktop

from . import stable_copy

# pyproject.toml's `[project.gui-scripts]` name, which pip writes as
# `snipuxw.exe` on Windows.
_WINDOWLESS_LAUNCHER = "snipuxw"

# CreateProcess flags (winbase.h). `subprocess` only defines its own copies
# when imported on Windows, and this module is imported everywhere.
_DETACHED_PROCESS = 0x00000008

_CREATE_NEW_PROCESS_GROUP = 0x00000200


def windowless_launcher() -> Path | None:
    """#52: the `snipuxw.exe` pip installed alongside *the copy of snipux
    this process is running*, or None when there is not one to be sure of.

    Read from the installed distribution's RECORD rather than searched for
    on PATH, because a launch handed to some other installation's
    `snipuxw` runs different code from the one the user started. That is
    the ordinary case on a development machine, not a corner: `python -m
    snipux` in a checkout, with a PyPI install's Scripts folder on PATH,
    would quietly start the release instead of the change being worked on.
    So the package running here has to be the one that distribution
    installed. A checkout or an editable install fails that
    check and runs in place, as it always has.

    RECORD also says where pip actually put the launcher, which no single
    guess covers: the `Scripts` folder beside a system `python.exe`, a
    venv's own, or `%APPDATA%\\Python\\Python3xx\\Scripts` for a `--user`
    install -- none of which has to be on PATH.

    None in a PyInstaller build before anything else. It is already
    windowed, and a lookup that ever resolved to `sys.executable` there
    would relaunch itself forever.
    """
    if getattr(sys, "frozen", False):
        return None
    try:
        distribution = importlib.metadata.distribution("snipux")
    except importlib.metadata.PackageNotFoundError:
        return None

    running_package = Path(snipux.__file__).resolve().parent
    if Path(distribution.locate_file("snipux")).resolve() != running_package:
        return None

    wanted = f"{_WINDOWLESS_LAUNCHER}.exe"
    for recorded in distribution.files or ():
        if recorded.name.lower() != wanted:
            continue
        launcher = Path(distribution.locate_file(recorded)).resolve()
        if launcher.is_file():
            return launcher
    return None


def launcher_for_integration() -> Path | None:
    """What every shortcut and registration should launch: pip's
    windowless stub, or the frozen build -- relocated first if it is a
    portable one (`ensure_stable_copy`). None, said on stderr, when there
    is no installed launcher at all.
    """
    exec_path = windowless_launcher() or setup_desktop.find_console_script(
        _WINDOWLESS_LAUNCHER
    )
    if exec_path is None:
        log.note(
            f"error: could not locate the installed {_WINDOWLESS_LAUNCHER} launcher -- "
            "is snipux actually installed (pip install), rather than just "
            "being run from a checkout?",
            to_stderr=True,
        )
        return None
    relocated = stable_copy.ensure_stable_copy()
    return relocated if relocated is not None else exec_path


def relaunch() -> bool:
    """Start the resident app again under `windowless_launcher()` -- see
    `WindowsPlatform.relaunch_without_console`.

    Detached, in a process group of its own, with nothing inherited on
    stdin/stdout/stderr, so no handle to this console reaches it. No
    job breakaway flag either: pip's console launcher and `py.exe`
    both put their child in a job that already lets its own children
    leave silently, and asking to break away from a job that does not
    allow it makes the whole start fail.

    Started in the launcher's own folder rather than the terminal's:
    the resident app runs until Quit, and Windows will not delete a
    folder that is some process's working directory.
    """
    launcher = windowless_launcher()
    if launcher is None:
        return False
    try:
        subprocess.Popen(
            [str(launcher)],
            cwd=str(launcher.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP,
        )
    except OSError:
        return False
    return True
