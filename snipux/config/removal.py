"""Deleting what snipux keeps beside `config.json`."""

from __future__ import annotations

from pathlib import Path

from .interface import bar_pictures_folder
from .store import config_path
from .watermark import load_watermark_image_name, watermark_folder


def forget_shortcut(config_dir: Path | None = None) -> bool:
    """Delete the remembered shortcut. True if a file was removed."""
    path = config_path(config_dir)
    try:
        path.unlink()
    except OSError:
        return False
    return True


def remove_own_files(config_dir: Path | None = None) -> None:
    """Delete what snipux keeps beside `config.json`, and the folder when
    that leaves it empty: `--remove`'s last step, on every platform.

    By name, not the folder whole: a file somebody else put there is not
    ours to delete, and a snip or a recording never lives in it. Nor is the
    hide list: it is the one file in there the user wrote, at length, and an
    uninstall is as often a reinstall. Nor what was
    pinned in Recents, which may be the only copy of it. The two
    logs go last, since a note about anything failing before them is written
    to one.
    """
    folder = config_path(config_dir).parent
    kept = watermark_folder(config_dir)
    paths = []
    name = load_watermark_image_name(config_dir)
    if name is not None:
        paths.append(kept / name)
    if forget_shortcut(config_dir):
        print(f"Removed {config_path(config_dir)}.")
    pictures = bar_pictures_folder(config_dir)
    paths += pictures.glob("*.png")
    # Not the pins: what the user pinned is kept, as their hide list is.
    paths.append(folder / "recents.json")
    for path in [*paths, folder / "crash.log", folder / "snipux.log"]:
        try:
            path.unlink()
        except FileNotFoundError:
            continue
        except OSError as exc:
            # Printed, not noted: noting it would write snipux.log again.
            print(f"Note: could not remove {path}: {exc}")
        else:
            print(f"Removed {path}.")
    for emptied in (kept, pictures, folder):
        try:
            emptied.rmdir()
        except OSError:
            pass  # not there, or not empty and so not only ours
