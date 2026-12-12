"""The replays Snipux has saved: what they come to, and deleting the old ones.

Works on the record kept in config.json (`config.load_saved_replays`), path
to the day it was saved. Only files in that record, and in the replays
folder, are ever touched: nothing the user put there themselves.
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Callable


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
    except (OSError, ValueError):
        return False
    return True


def still_there(saved: dict[str, str], folder: Path) -> dict[str, str]:
    """The record without what is gone or no longer in `folder`."""
    return {
        path: day for path, day in saved.items()
        if Path(path).is_file() and _inside(Path(path), folder)
    }


def summary(saved: dict[str, str], folder: Path) -> tuple[int, int]:
    """How many saved replays are in `folder`, and their bytes."""
    paths = [Path(path) for path in still_there(saved, folder)]
    total = 0
    for path in paths:
        try:
            total += path.stat().st_size
        except OSError:
            pass
    return len(paths), total


def too_old(day: str, today: datetime.date, days: int) -> bool:
    try:
        saved_on = datetime.date.fromisoformat(day)
    except ValueError:
        return False
    return (today - saved_on).days > days


def tidy(
    saved: dict[str, str],
    folder: Path,
    days: int,
    today: datetime.date,
    remove: Callable[[Path], None] = lambda path: path.unlink(missing_ok=True),
) -> tuple[dict[str, str], list[Path]]:
    """Delete the replays in `folder` saved more than `days` ago. The record
    that is left, and what was deleted."""
    kept: dict[str, str] = {}
    removed: list[Path] = []
    for path, day in still_there(saved, folder).items():
        if not too_old(day, today, days):
            kept[path] = day
            continue
        try:
            remove(Path(path))
        except OSError:
            kept[path] = day
            continue
        removed.append(Path(path))
    return kept, removed
