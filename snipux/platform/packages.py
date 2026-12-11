"""Naming the command that installs something Snipux can use but does not
carry, on this distribution."""

from __future__ import annotations

import shutil

from snipux.i18n import tr

_UNPROBED = object()
_manager: "str | None | object" = _UNPROBED

_FFMPEG = {
    "pacman": "sudo pacman -S ffmpeg",
    "apt": "sudo apt install ffmpeg",
    "dnf": "sudo dnf install ffmpeg-free",
}


def manager() -> str | None:
    """Which of the package managers we can name a command for is here.

    Looked up once per process: a greyed switch asks for its reason every
    time the overlay opens, and a distribution does not change under a
    running snipux the way what is installed can.
    """
    global _manager
    if _manager is _UNPROBED:
        _manager = next(
            (name for name in ("pacman", "apt", "dnf") if shutil.which(name)), None
        )
    return _manager


def reset() -> None:
    """Forget which package manager was found. For tests."""
    global _manager
    _manager = _UNPROBED


def with_ffmpeg_command(reason: str) -> str:
    """`reason`, which says ffmpeg is missing, with how to get it."""
    command = _FFMPEG.get(manager())
    if command is None:
        return reason
    return f"{reason} {tr('Install it with: {command}', command=command)}"
