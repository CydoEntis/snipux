"""The entry that starts snipux with the session."""

from __future__ import annotations

from pathlib import Path

from .. import log
from . import xdg
from .entries import TEMPLATE_PATH, remove_entry, write_entry
from .launcher import exec_argument, find_console_script


def render_autostart_entry(exec_path: Path) -> str:
    """Render the quiet login entry, without the launcher's visible actions.

    Clicking Snipux in an application launcher should open something useful,
    so the normal desktop entry opens Settings.  Login startup must remain a
    resident background process instead, and desktop actions have no meaning
    in an autostart file.
    """
    lines = []
    for line in TEMPLATE_PATH.read_text(encoding="utf-8").splitlines():
        if line.startswith("[Desktop Action "):
            break
        if line.startswith("Actions="):
            continue
        if line.startswith("Exec="):
            line = f"Exec={exec_argument(exec_path)}"
        lines.append(line)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n"


# How a desktop's own startup settings turn an entry off without deleting it.
_AUTOSTART_OFF = ("hidden=true", "x-gnome-autostart-enabled=false")


def starts_at_login(autostart_dir: Path | None = None) -> bool:
    """Whether the autostart entry is there and nothing has switched it off."""
    path = (autostart_dir or xdg.autostart_dir()) / "snipux.desktop"
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    return not any(line.replace(" ", "").lower() in _AUTOSTART_OFF for line in lines)


def set_start_at_login(
    enabled: bool, *, exec_path: Path | None = None, autostart_dir: Path | None = None
) -> bool:
    """Write or delete the autostart entry. False when it could not be."""
    directory = autostart_dir or xdg.autostart_dir()
    if not enabled:
        return remove_entry(directory, "autostart")
    if exec_path is None:
        exec_path = find_console_script()
    if exec_path is None:
        log.note("Note: could not locate the installed snipux to start at login")
        return False
    return write_entry(directory, render_autostart_entry(exec_path), exec_path, "autostart")
