"""Starting another build of Snipux from this one."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from snipux import log

# CreateProcess flags (winbase.h); `subprocess` only defines them on Windows.
_DETACHED_PROCESS = 0x00000008
_CREATE_NEW_PROCESS_GROUP = 0x00000200


def child_environment() -> dict[str, str]:
    """This process's environment, for a different PyInstaller build to
    start in: its bootloader is told not to treat itself as a child of
    this one's bundle.
    """
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def start_detached(exe: Path, *arguments: str) -> subprocess.Popen:
    """Start `exe` on its own, to run on when this process ends. In its own
    folder: Windows will not delete one that is some process's working
    directory. Raises OSError."""
    return subprocess.Popen(
        [str(exe), *arguments],
        cwd=str(exe.parent),
        env=child_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=_DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP,
    )


def start_app(target: Path) -> subprocess.Popen | None:
    """Start the tray app at `target`. None, with a note, when Windows will
    not."""
    try:
        return start_detached(target)
    except OSError as exc:
        log.note(f"Note: could not start {target}: {exc}", to_stderr=True)
        return None


def run_command(target: Path, arguments: list[str]) -> int | None:
    """Run `target` to its end and return its exit code, or None, with a
    note, when Windows will not start it."""
    try:
        return subprocess.run(
            [str(target), *arguments], env=child_environment()
        ).returncode
    except OSError as exc:
        log.note(f"Note: could not start {target}: {exc}", to_stderr=True)
        return None
