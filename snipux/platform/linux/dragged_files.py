"""Files for what is dragged out, kept in memory.

A chat window or a file manager takes files, and what was only copied is not
one and must never be on disk. The folder each user's session has in memory is
gone when they log out; these are gone when Snipux quits.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

_PREFIX = "snipux-dragged-"
# A chat reads its file when the message is sent, long after the drop, so a
# drag's own is not deleted when it ends: only when there are this many newer.
_KEPT = 8

_folders: list[Path] = []


def write(name: str, content: bytes) -> Path | None:
    """None where there is nowhere in memory to put it."""
    root = _in_memory()
    if root is None:
        return None
    try:
        if not _folders:
            _remove_leftovers(root)
            atexit.register(remove_all)
        folder = Path(tempfile.mkdtemp(prefix=_PREFIX, dir=root))
        _folders.append(folder)
        path = folder / name
        path.write_bytes(content)
    except OSError:
        return None
    for old in _folders[:-_KEPT]:
        _folders.remove(old)
        shutil.rmtree(old, ignore_errors=True)
    return path


def remove_all() -> None:
    while _folders:
        shutil.rmtree(_folders.pop(), ignore_errors=True)


def _remove_leftovers(root: Path) -> None:
    """Of a run that did not get to quit."""
    for folder in root.glob(f"{_PREFIX}*"):
        shutil.rmtree(folder, ignore_errors=True)


def _in_memory() -> Path | None:
    for name in (os.environ.get("XDG_RUNTIME_DIR"), "/dev/shm"):
        if name and os.access(name, os.W_OK) and _is_in_memory(name):
            return Path(name)
    return None


def _is_in_memory(folder: str, mounts: Path = Path("/proc/self/mounts")) -> bool:
    try:
        lines = mounts.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    best, kind = "", ""
    for line in lines:
        fields = line.split()
        if len(fields) < 3:
            continue
        at = fields[1]
        if _holds(at, folder) and len(at) >= len(best):
            best, kind = at, fields[2]
    return kind in ("tmpfs", "ramfs")


def _holds(mount: str, folder: str) -> bool:
    return mount == "/" or folder == mount or folder.startswith(mount + "/")
