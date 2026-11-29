"""The shortcuts and the icon `--setup` writes, and `--remove` deletes.

Every step reports its own outcome, and none raises.
"""

from __future__ import annotations

from pathlib import Path

from snipux import log, setup_desktop

from . import shell_link
from .shell_link import APP_USER_MODEL_ID


def write_icon(icon_path: Path) -> bool:
    """Build the `.ico` (`setup_desktop.render_ico`) and write it to
    `icon_path`, reporting either way -- the Windows analogue of
    `setup_desktop.install_icons()`. A missing/unusable vendored PNG or an
    unwritable directory is a note, not a fatal error: the shortcuts below
    still work without a custom icon, just with a generic one.
    """
    data = setup_desktop.render_ico()
    if data is None:
        log.note("Note: no vendored icon found -- shortcuts will use a generic icon.")
        return False
    try:
        icon_path.parent.mkdir(parents=True, exist_ok=True)
        icon_path.write_bytes(data)
    except OSError as exc:
        log.note(f"Note: could not write the icon to {icon_path}: {exc}")
        return False
    print(f"Icon written to {icon_path}")
    return True


def remove_icon(icon_path: Path) -> bool:
    """The counterpart to `write_icon()`. Reports plainly, rather than
    failing, when there is nothing to remove -- a second `--remove`, or a
    first one run where `--setup` never wrote an icon, must not be treated
    as an error just because the file is already gone.
    """
    if not icon_path.exists():
        print(f"Icon not found at {icon_path} -- nothing to remove")
        return True
    try:
        icon_path.unlink()
    except OSError as exc:
        log.note(f"Note: could not remove the icon at {icon_path}: {exc}")
        return False
    print(f"Icon removed from {icon_path}")
    return True


def write_shortcut(
    lnk_path: Path,
    target: Path,
    icon_path: Path | None,
    label: str,
    *,
    arguments: str = "",
    description: str = "Snipux",
    app_id: str = APP_USER_MODEL_ID,
) -> bool:
    """Write a `label` shortcut at `lnk_path` launching `target`, reporting
    either way -- the Windows analogue of `setup_desktop._write_entry()`.
    The filename never changes between runs, so a second `--setup`
    overwrites the first shortcut rather than adding a duplicate, the same
    "no extra bookkeeping needed" property `_write_entry()` has on Linux.

    `description="Snipux"` (SNX-107) is the `.lnk`'s own display-text field
    -- the COM analogue of the `.desktop` entry's `Name=` -- so the shortcut
    reads as the product name without touching `lnk_path`'s filename, which
    a second `--setup` still has to find unchanged to overwrite rather than
    duplicate.
    """
    try:
        lnk_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.note(f"Note: could not create {lnk_path.parent} for the {label} entry: {exc}")
        return False
    if not shell_link.create_shortcut(
        lnk_path,
        target,
        icon_path=icon_path,
        description=description,
        arguments=arguments,
        app_id=app_id,
    ):
        log.note(f"Note: could not write the {label} entry at {lnk_path}.")
        return False
    print(f"{label} entry written to {lnk_path} (target={target})")
    return True


def remove_shortcut(lnk_path: Path, label: str) -> bool:
    """The counterpart to `write_shortcut()`, mirroring
    `setup_desktop._remove_entry()`: reports plainly, rather than failing,
    when there is nothing to remove.
    """
    if not lnk_path.exists():
        print(f"{label} entry not found at {lnk_path} -- nothing to remove")
        return True
    try:
        lnk_path.unlink()
    except OSError as exc:
        log.note(f"Note: could not remove the {label} entry at {lnk_path}: {exc}")
        return False
    print(f"{label} entry removed from {lnk_path}")
    return True
