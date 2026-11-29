"""Where this installation's launcher is, and how it is written into a command
line or a desktop entry."""

from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path


def find_console_script(name: str = "snipux") -> Path | None:
    """Locate the absolute path to *this installation's* `name` launcher --
    the file `pip`/`pipx` generated at install time from `pyproject.toml`'s
    `[project.scripts]` (`snipux`) or `[project.gui-scripts]` (`snipuxw`)
    entry, not just whatever a shell happens to resolve the name to.

    `name` defaults to the console script, which is what Linux points its
    `.desktop` entry and GNOME shortcut at: there is no console stub to
    escape there, so nothing on Linux asks for anything else. Windows asks
    for `snipuxw` (#52) -- see `WindowsPlatform.install_desktop_integration`.
    """
    return _appimage() or _frozen_build() or _installed_script(name)


def _appimage() -> Path | None:
    """The `.AppImage` file the user keeps, which is what AppRun exports as
    `$APPIMAGE`.

    Checked ahead of `sys.frozen`, because an AppImage is a frozen build
    whose `sys.executable` stops being true the moment the process exits: it
    points inside the squashfs AppRun mounts for that one run
    (`/tmp/.mount_snipuxXXXXXX/usr/bin/snipux`), a path with a different
    random suffix on every launch and no existence at all in between. The
    `.desktop` entry and the GNOME shortcut both outlive the process that
    writes them.
    """
    appimage = os.environ.get("APPIMAGE")
    if appimage and Path(appimage).is_file():
        return Path(appimage).resolve()
    return None


def _frozen_build() -> Path | None:
    """A PyInstaller bundle (SNX-96) -- the Windows executable
    `packaging/windows/` builds -- *is* its own console script, with no
    separate pip-generated wrapper for `sys.executable`'s directory to hold,
    and the whole point of that bundle is to run on a machine that may have
    no other Python at all for `shutil.which` to find. `sys.frozen` is
    PyInstaller's own marker for this on every platform it targets, not a
    Windows-specific check.
    """
    return Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None


def _installed_script(name: str) -> Path | None:
    """pip (and pipx, and the venv `packaging/install.sh` builds) always
    installs a distribution's console scripts into the same `bin/` directory
    as the Python interpreter that runs them, so `sys.executable`'s own
    directory is right regardless of venv, pipx, or `--user` layout.
    `sys.argv[0]` is deliberately not used for this -- bash passes through
    whatever the user typed as `argv[0]` (e.g. the bare word "snipux"), not
    the PATH-resolved path, so it can't be trusted to already be absolute.
    `shutil.which` is the fallback for a layout that guess doesn't fit.
    """
    candidate = Path(sys.executable).resolve().parent / name
    if candidate.is_file():
        return candidate
    found = shutil.which(name)
    return Path(found).resolve() if found is not None else None


# What the Desktop Entry spec reserves in an Exec argument. The backslash is
# one too, but where it is the path separator it is this module's tests
# running, not a path on the system the entry is for.
_EXEC_RESERVED = set(" \t\n\"'><~|&;$*?#()`") | (set() if os.sep == "\\" else {"\\"})


def exec_argument(exec_path: Path) -> str:
    """`exec_path` as one argument of a desktop entry's `Exec=` line.

    Only quoted when it has to be: a plain path stays plain, which is what
    the packaged entries are checked for.
    """
    plain = str(exec_path)
    # A % is a field code anywhere, quoted or not.
    text = plain.replace("%", "%%")
    if _EXEC_RESERVED & set(text):
        for character in "\\\"`$":
            text = text.replace(character, f"\\{character}")
        # And once more for the file's own escaping, which is undone first.
        text = '"{}"'.format(text.replace("\\", "\\\\"))
    # GLib looks for the program before it has read %% back as %, does not
    # find it, and drops the whole entry. `env` it does find.
    return f"env {text}" if "%" in plain else text


def shell_argument(exec_path: Path) -> str:
    """`exec_path` as one word of a command line a shell will split."""
    plain = exec_path.as_posix()
    quoted = shlex.quote(plain)
    return str(exec_path) if quoted == plain else quoted
