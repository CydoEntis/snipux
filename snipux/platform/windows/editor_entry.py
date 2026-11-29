"""The editor's own Start Menu shortcut, and its place under "Open with"."""

from __future__ import annotations

from pathlib import Path

from .folders import start_menu_dir
from .open_with import EDITOR_NAME, register_open_with
from .shell_link import APP_USER_MODEL_ID
from .shortcuts import remove_shortcut, write_shortcut

_EDITOR_FLAG = "--editor"

# The Start Menu shortcuts it replaced, deleted wherever they are found.
_RETIRED_EDITOR_SHORTCUTS = ("Snipux Image Editor", "Snipux Video Editor")

# The editor shortcut's own AppUserModelID. The Start Menu lists one entry
# per ID, so an editor shortcut carrying Snipux's own was folded into the
# Snipux entry and never appeared in search.
_EDITOR_APP_ID = f"{APP_USER_MODEL_ID}.Editor"


def remove_retired_editor_shortcuts() -> None:
    for name in _RETIRED_EDITOR_SHORTCUTS:
        lnk_path = start_menu_dir() / f"{name}.lnk"
        if lnk_path.exists():
            remove_shortcut(lnk_path, f"{name} Start Menu")


def write_editor_integration(exec_path: Path, icon_path: Path | None) -> None:
    write_shortcut(
        start_menu_dir() / f"{EDITOR_NAME}.lnk",
        exec_path,
        icon_path,
        f"{EDITOR_NAME} Start Menu",
        arguments=_EDITOR_FLAG,
        description=EDITOR_NAME,
        app_id=_EDITOR_APP_ID,
    )
    remove_retired_editor_shortcuts()
    register_open_with(exec_path, icon_path)


def remove_editor_shortcuts() -> None:
    remove_shortcut(
        start_menu_dir() / f"{EDITOR_NAME}.lnk", f"{EDITOR_NAME} Start Menu"
    )
    remove_retired_editor_shortcuts()
