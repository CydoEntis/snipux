"""Desktop entry files: rendering the bundled ones, writing and deleting them."""

from __future__ import annotations

from pathlib import Path

from .. import log
from ..design import PACKAGE_DIR
from .launcher import exec_argument

# PACKAGE_DIR (snipux/design/__init__.py) rather than a second
# Path(__file__)-based guess: it already knows the difference between a
# source checkout/pip install and a PyInstaller bundle (SNX-96), and this
# template ships inside the bundle the same way the design assets do.
TEMPLATE_PATH = PACKAGE_DIR / "snipux.desktop"
_LAUNCHER_PLACEHOLDER = "__SNIPUX_LAUNCHER__"


def render_desktop_entry(exec_path: Path, template: Path = TEMPLATE_PATH) -> str:
    """Fill in the bundled `.desktop` template's `Exec=` line with
    `exec_path`'s real, absolute path.

    A bare `Exec=snipux` would depend on `snipux` being on `PATH` in
    whatever environment GNOME builds for a graphical session -- not
    reliable, per `docs/gnome-shortcut.md` -- so the template ships a
    placeholder instead and this is the one place that gets replaced with
    the console script's actual location.
    """
    text = template.read_text(encoding="utf-8")
    return text.replace(_LAUNCHER_PLACEHOLDER, exec_argument(exec_path)).rstrip() + "\n"


def write_entry(
    directory: Path,
    contents: str,
    exec_path: Path,
    label: str,
    filename: str = "snipux.desktop",
) -> bool:
    """Write `contents` as `directory/filename`, overwriting whatever was
    there.

    The filename never changes between runs, so a second `--setup` replaces
    the first entry rather than adding a duplicate -- no extra bookkeeping
    needed to satisfy "running --setup twice leaves no duplicate ... entry".
    A permission error (e.g. a read-only `~/.config`) is caught and reported
    here rather than raised, so it doesn't take down the steps after it.
    """
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / filename
        path.write_text(contents, encoding="utf-8")
    except OSError as exc:
        log.note(f"Note: could not write the {label} entry into {directory}: {exc}")
        return False
    print(f"{label.capitalize()} entry written to {path} (Exec={exec_path})")
    return True


def remove_entry(directory: Path, label: str, filename: str = "snipux.desktop") -> bool:
    """Delete `directory/filename`, the counterpart to `write_entry()`.

    Reports plainly, rather than failing, when there is nothing to remove --
    a second `--remove`, or a first one run on a machine `--setup` never ran
    on, must not be treated as an error just because the file is already
    gone. An `OSError` while deleting (e.g. a permissions problem) is caught
    and reported here rather than raised, so it doesn't take down the steps
    after it, mirroring `write_entry()`.
    """
    path = directory / filename
    if not path.exists():
        print(f"{label.capitalize()} entry not found at {path} -- nothing to remove")
        return True
    try:
        path.unlink()
    except OSError as exc:
        log.note(f"Note: could not remove the {label} entry at {path}: {exc}")
        return False
    print(f"{label.capitalize()} entry removed from {path}")
    return True
